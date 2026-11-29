"""土台のテスト：社員・記録・使った量と上限・スキルの設定・AIの呼び出し口（Claude と Gemini を同じ形で）。"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.llm import AIError, ClaudeLLM, GeminiLLM, Part, Usage, gemini_schema
from app.core.metering import MeteredLLM, PriceTable, cap_status
from app.core.reader import EXTRACTION_SCHEMA, QA_SCHEMA
from app.core.store import Store, StoreError
from app.skills import SkillError, load_skills, skill_for
from app.tenants import Tenant, TenantError

NOW = datetime(2026, 11, 29, 10, 0)


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "app.db")


# ---------------------------------------------------------------- 社員
def test_users_and_login(store: Store):
    u, pw = store.add_user("Jimu", "佐藤 花子", "admin", "long-password")
    assert u.login_id == "jimu" and pw == "long-password"
    assert store.authenticate("JIMU", "long-password").id == u.id
    assert store.authenticate("jimu", "wrong") is None
    staff, temp = store.add_user("eigyo", "高橋 健", "staff")
    assert len(temp) >= 8 and store.authenticate("eigyo", temp) is not None
    with pytest.raises(StoreError):
        store.add_user("jimu", "別の人", "staff", "long-password")
    with pytest.raises(StoreError):
        store.add_user("bad id!", "x", "staff", "long-password")
    with pytest.raises(StoreError):
        store.add_user("ok", "x", "owner", "long-password")


def test_stop_and_reset(store: Store):
    admin, _ = store.add_user("jimu", "佐藤", "admin", "long-password")
    staff, _ = store.add_user("eigyo", "高橋", "staff", "long-password")
    with pytest.raises(StoreError):
        store.set_active(admin.id, False)  # 最後の管理者
    store.set_active(staff.id, False)
    assert store.authenticate("eigyo", "long-password") is None
    store.set_active(staff.id, True)
    new = store.reset_password(staff.id)
    assert store.authenticate("eigyo", "long-password") is None and store.authenticate("eigyo", new) is not None


def test_audit_log(store: Store):
    u, _ = store.add_user("jimu", "佐藤", "admin", "long-password")
    store.log("qa.ask", u, "qa", {"question": "有給は？"}, now=NOW)
    store.log("login", u, now=NOW)
    rows = store.audit()
    assert [r["action"] for r in rows] == ["login", "qa.ask"]
    assert store.audit(skill_id="qa")[0]["detail"] == {"question": "有給は？"}


# ---------------------------------------------------------------- 使った量と上限
PRICES = {"yen_per_usd": "150", "models": {"m-big": {"input": "4", "output": "20", "cache_read": "0.2", "cache_write": "5"}, "m-small": {"input": "0.1", "output": "0.5"}}}


@pytest.fixture()
def prices(tmp_path: Path) -> PriceTable:
    p = tmp_path / "prices.json"
    p.write_text(json.dumps(PRICES), encoding="utf-8")
    return PriceTable(p)


def test_cost_estimate_is_decimal(prices: PriceTable):
    # (10,000×4 + 2,000×20 + 100,000×0.2 + 1,000×5) / 1,000,000 ドル × 150 = 15.75 円
    c = prices.cost_yen(Usage("anthropic", "m-big", 10_000, 2_000, 100_000, 1_000))
    assert c == Decimal("15.75") and isinstance(c, Decimal)
    # 知らないモデルは、いちばん高い値段で数える
    assert prices.cost_yen(Usage("x", "unknown", 1_000_000, 0)) == Decimal("600.00")


class FakeLLM:
    provider, model = "anthropic", "m-big"

    def __init__(self):
        self.calls = 0

    def call_json(self, system, parts, schema, name):
        self.calls += 1
        return "{}", Usage(self.provider, self.model, 1_000_000, 0)  # 1回 600円


def test_cap_stops_ai_calls(store: Store, prices: PriceTable):
    u, _ = store.add_user("jimu", "佐藤", "admin", "long-password")
    inner = FakeLLM()
    m = MeteredLLM(inner, store, prices, Decimal("1000"), u, "qa", NOW)
    m.call_json("s", [], {}, "n")
    assert cap_status(store, Decimal("1000"), NOW)["level"] == "ok"
    m.call_json("s", [], {}, "n")
    assert cap_status(store, Decimal("1000"), NOW)["level"] == "over"
    with pytest.raises(AIError):
        m.call_json("s", [], {}, "n")
    assert inner.calls == 2
    assert store.month_cost("2026-11") == Decimal("1200.00")
    assert store.month_summary("2026-11")["skills"][0]["calls"] == 2
    # 翌月は数え直す
    assert store.month_cost("2026-12") == Decimal("0")


def test_cap_near(store: Store):
    store.add_usage("2026-11", None, None, "anthropic", "m", 1, 1, 0, 0, Decimal("800"))
    assert cap_status(store, Decimal("1000"), NOW)["level"] == "near"
    assert cap_status(store, None, NOW)["level"] == "ok"


# ---------------------------------------------------------------- スキルの設定
def _tenant(tmp_path: Path, files: dict[str, str]) -> Tenant:
    d = tmp_path / "co"
    (d / "skills").mkdir(parents=True)
    for name, body in files.items():
        (d / "skills" / name).write_text(body, encoding="utf-8")
    return Tenant(id="co", dir=d, info={"name": "見本"})


def test_skills_load_and_roles(tmp_path: Path):
    t = _tenant(tmp_path, {
        "qa.yaml": "type: knowledge_qa\nname: 社内のことを聞く\nroles: [admin, staff]\norder: 5\n",
        "invoices.yaml": "type: invoice_batch\nname: 請求\nroles: [admin]\nsettings: {customers: c.csv, deliveries: d.csv, master: m.csv, template: t.xlsx, template_map: t.json}\n",
    })
    skills = load_skills(t)
    assert [s.id for s in skills] == ["qa", "invoices"]
    assert skill_for(skills, "staff", stype="invoice_batch") is None
    assert skill_for(skills, "admin", skill_id="invoices").type == "invoice_batch"


@pytest.mark.parametrize("body", [
    "type: unknown\nname: x\n",
    "type: knowledge_qa\n",
    "type: knowledge_qa\nname: x\nroles: [owner]\n",
    "type: invoice_batch\nname: x\nsettings: {customers: c.csv}\n",
    "type: invoice_batch\nname: x\nsettings: {customers: ../../etc/passwd, deliveries: d, master: m, template: t, template_map: j}\n",
    ": : :\n",
])
def test_bad_skill_files_are_refused(tmp_path: Path, body: str):
    t = _tenant(tmp_path, {"x.yaml": body})
    with pytest.raises((SkillError, TenantError)):
        load_skills(t)


# ---------------------------------------------------------------- AIの呼び出し口
def test_gemini_schema_conversion():
    g = gemini_schema(QA_SCHEMA)
    assert "additionalProperties" not in json.dumps(g)
    assert g["properties"]["answer"] == {"type": "string", "nullable": True}
    assert g["properties"]["citations"]["items"]["required"] == ["doc_id", "section_id", "quote"]
    e = gemini_schema(EXTRACTION_SCHEMA)
    assert e["properties"]["items"]["items"]["properties"]["quantity"]["nullable"] is True


class FakeAnthropic:
    def __init__(self, resp):
        self.resp, self.sent = resp, None
        self.messages = SimpleNamespace(create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.sent = kw
        return self.resp


def _claude_resp(text='{"found": false}', stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, model="claude-opus-5-5", content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=100, cache_creation_input_tokens=0))


def test_claude_request_and_usage():
    fake = FakeAnthropic(_claude_resp())
    llm = ClaudeLLM("k", "claude-opus-5-5", client=fake)
    text, usage = llm.call_json("sys", [Part("text", text="資料", cache=True), Part("pdf", data=b"%PDF", mime="application/pdf")], {"type": "object"}, "n")
    assert text == '{"found": false}'
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (10, 5, 100)
    sent = fake.sent
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert sent["messages"][0]["content"][1]["type"] == "document"
    assert sent["fallbacks"] == "default"


def test_claude_refusal_is_an_error():
    with pytest.raises(AIError):
        ClaudeLLM("k", "m", client=FakeAnthropic(_claude_resp(stop="refusal"))).call_json("s", [], {}, "n")


class FakeGemini:
    def __init__(self, resp):
        self.resp, self.sent = resp, None
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, **kw):
        self.sent = kw
        return self.resp


def _gemini_resp(text='{"found": true}', reason="STOP", block=None):
    return SimpleNamespace(text=text, prompt_feedback=SimpleNamespace(block_reason=block) if block else None,
                           candidates=[SimpleNamespace(finish_reason=reason)],
                           usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=30, thoughts_token_count=7, cached_content_token_count=100))


def test_gemini_request_and_usage():
    fake = FakeGemini(_gemini_resp())
    llm = GeminiLLM("gemini-3.5-flash", client=fake)
    text, usage = llm.call_json("sys", [Part("text", text="資料"), Part("image", data=b"\x89PNG", mime="image/png")], QA_SCHEMA, "qa")
    assert text == '{"found": true}'
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (20, 37, 100)
    cfg = fake.sent["config"]
    assert cfg.response_mime_type == "application/json" and cfg.system_instruction == "sys"
    assert len(fake.sent["contents"]) == 2


@pytest.mark.parametrize("kw", [{"reason": "MAX_TOKENS"}, {"reason": "SAFETY"}, {"block": "SAFETY"}, {"text": ""}])
def test_gemini_errors(kw):
    with pytest.raises(AIError):
        GeminiLLM("m", client=FakeGemini(_gemini_resp(**kw))).call_json("s", [], QA_SCHEMA, "n")
