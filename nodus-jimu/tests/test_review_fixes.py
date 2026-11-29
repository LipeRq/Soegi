"""レビュー（段階1〜2・1回目）で見つかった点のテスト。"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.knowledge import Section, numbers_in, quote_in_text, unsupported_numbers
from app.core.llm import AIError, ClaudeLLM, GeminiLLM, Usage
from app.core.metering import MeteredLLM, PriceTable, cap_status
from app.core.reader import QA_SCHEMA, MockReader
from app.core.store import Store
from app.main import app

H = {"X-Requested-With": "jimu"}
NOW = datetime(2026, 11, 29, 10, 0)


@pytest.fixture()
def prices(tmp_path: Path) -> PriceTable:
    p = tmp_path / "prices.json"
    p.write_text(json.dumps({"yen_per_usd": "150", "models": {"m": {"input": "4", "output": "20"}}}), encoding="utf-8")
    return PriceTable(p)


# ---------------------------------------------------------------- 上限 0 は「AIを使わない」
class CountingLLM:
    provider, model = "anthropic", "m"

    def __init__(self):
        self.calls = 0

    def call_json(self, *a):
        self.calls += 1
        return "{}", Usage("anthropic", "m", 1, 1)


def test_cap_zero_means_no_ai(tmp_path: Path, prices: PriceTable):
    store = Store(tmp_path / "app.db")
    inner = CountingLLM()
    with pytest.raises(AIError):
        MeteredLLM(inner, store, prices, Decimal("0"), None, "qa", NOW).call_json("s", [], {}, "n")
    assert inner.calls == 0
    assert cap_status(store, Decimal("0"), NOW)["level"] == "over"
    assert cap_status(store, None, NOW)["level"] == "ok"


# ---------------------------------------------------------------- 断られても使った量は数える
class FakeAnthropic:
    def __init__(self, resp):
        self.resp = resp
        self.messages = SimpleNamespace(create=lambda **kw: self.resp)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: self.resp))


def test_usage_recorded_when_answer_is_refused(tmp_path: Path, prices: PriceTable):
    resp = SimpleNamespace(stop_reason="max_tokens", model="m", content=[],
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=16000, cache_read_input_tokens=0, cache_creation_input_tokens=0))
    store = Store(tmp_path / "app.db")
    m = MeteredLLM(ClaudeLLM("k", "m", client=FakeAnthropic(resp)), store, prices, Decimal("100000"), None, "qa", NOW)
    with pytest.raises(AIError):
        m.call_json("s", [], {}, "n")
    # (1,000×4 + 16,000×20) / 1,000,000 ドル × 150 = 48.6 円
    assert store.month_cost("2026-11") == Decimal("48.60")


# ---------------------------------------------------------------- Gemini の接続エラー
def test_gemini_connection_error_is_japanese():
    def boom(**kw):
        raise httpx.ConnectError("no route")

    fake = SimpleNamespace(models=SimpleNamespace(generate_content=boom))
    with pytest.raises(AIError, match="つながりませんでした"):
        GeminiLLM("m", client=fake).call_json("s", [], QA_SCHEMA, "n")


# ---------------------------------------------------------------- 漢数字・全角カンマ・短い引用
def test_kanji_numbers_must_come_from_source():
    cited = [Section("D1", "s1", "就業規則", "有給", "届けは3日前までに出します。")]
    assert unsupported_numbers("十日前までに出します。", cited) == {"十"}
    assert unsupported_numbers("3日前までに出します。", cited) == set()
    assert unsupported_numbers("一度、事務に聞いてください。", cited) == set()  # 単位の付かない「一」は数として見ない


def test_fullwidth_comma_number():
    assert numbers_in("運搬費は1，000円") == {"1000"}


def test_short_quotes_do_not_pass():
    assert not quote_in_text("有効期限", "見積書の有効期限は、発行日から30日です。")
    assert quote_in_text("有効期限は、発行日から30日", "見積書の有効期限は、発行日から30日です。")


# ---------------------------------------------------------------- 画面の窓口
def login(c: TestClient, company: str, login_id: str, password: str) -> None:
    r = c.post("/api/login", json={"company": company, "login_id": login_id, "password": password}, headers=H)
    assert r.status_code == 200, r.text


def test_request_text_is_masked_before_ai(monkeypatch):
    seen = []
    orig = MockReader.route
    monkeypatch.setattr(MockReader, "route", lambda self, text: (seen.append(text), orig(self, text))[1])
    c = TestClient(app)
    login(c, "sample-setsubi", "jimu", "setsubi-jimu")
    c.post("/api/request", data={"text": "090-1234-5678 の佐藤さんの今月の請求書を作って"}, headers=H)
    assert seen and "090-1234-5678" not in seen[-1]


def test_password_change():
    admin = TestClient(app)
    login(admin, "sample-setsubi", "jimu", "setsubi-jimu")
    r = admin.post("/api/admin/users", json={"login_id": "pwtest", "name": "見本 三郎", "role": "staff"}, headers=H).json()
    c = TestClient(app)
    login(c, "sample-setsubi", "pwtest", r["password"])
    assert c.post("/api/me/password", json={"current": "wrong", "new": "new-password-1"}, headers=H).status_code == 400
    assert c.post("/api/me/password", json={"current": r["password"], "new": "short"}, headers=H).status_code == 400
    assert c.post("/api/me/password", json={"current": r["password"], "new": "new-password-1"}, headers=H).status_code == 200
    login(TestClient(app), "sample-setsubi", "pwtest", "new-password-1")


def test_failed_login_does_not_keep_password_like_input():
    TestClient(app).post("/api/login", json={"company": "sample-setsubi", "login_id": "Pass word!!", "password": "x"}, headers=H)
    c = TestClient(app)
    login(c, "sample-setsubi", "jimu", "setsubi-jimu")
    row = next(r for r in c.get("/api/admin/log").json()["rows"] if r["action"] == "login_failed")
    assert row["detail"]["login_id"] == "（形の違う入力）"


def test_broken_skill_file_hides_only_that_skill():
    root = Path(os.environ["COMPANIES_DIR"])
    d = root / "sample-broken"
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(root / "sample-unyu", d)
    (d / "skills" / "bad.yaml").write_text("type: nothing\nname: 壊れた\n", encoding="utf-8")
    c = TestClient(app)
    login(c, "sample-broken", "jimu", "unyu-jimu1")
    me = c.get("/api/me").json()
    assert {s["id"] for s in me["skills"]} == {"invoices", "notices"}
    assert me["skill_errors"] and "bad.yaml" in me["skill_errors"][0]
