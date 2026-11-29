"""画面の窓口のテスト：社員のログイン・役割・会社ごとの分離・他サイトからの要求の拒否・スキルの通し・管理者のページ。"""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app

H = {"X-Requested-With": "jimu"}
JIMU = ("sample-setsubi", "jimu", "setsubi-jimu")      # 管理者
EIGYO = ("sample-setsubi", "eigyo", "setsubi-eigyo")   # 一般
UNYU = ("sample-unyu", "jimu", "unyu-jimu1")


def client(who=None) -> TestClient:
    c = TestClient(app)
    if who:
        company, login_id, password = who
        r = c.post("/api/login", json={"company": company, "login_id": login_id, "password": password}, headers=H)
        assert r.status_code == 200, r.text
    return c


def test_login_required():
    c = client()
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/skills/invoices/check-invoices", json={"month": "2026-11"}, headers=H).status_code == 401
    assert "ログイン" in c.get("/").text


@pytest.mark.parametrize("company,login_id,password", [
    ("sample-setsubi", "jimu", "nope"),
    ("sample-setsubi", "nobody", "setsubi-jimu"),
    ("sample-unyu", "jimu", "setsubi-jimu"),       # 他社のパスワード
    ("../sample-setsubi", "jimu", "setsubi-jimu"),
    ("nothing", "jimu", "x"),
])
def test_wrong_login(company, login_id, password):
    r = client().post("/api/login", json={"company": company, "login_id": login_id, "password": password}, headers=H)
    assert r.status_code == 401


def test_cross_site_post_is_rejected():
    c = client()
    assert c.post("/api/login", json={"company": "sample-setsubi", "login_id": "jimu", "password": "setsubi-jimu"}).status_code == 403


def test_skills_follow_roles():
    admin_skills = {s["id"] for s in client(JIMU).get("/api/me").json()["skills"]}
    staff_skills = {s["id"] for s in client(EIGYO).get("/api/me").json()["skills"]}
    assert "invoices" in admin_skills and "invoices" not in staff_skills
    assert {"qa", "estimate"} <= staff_skills
    # 一般の社員は、使えないスキルを直接呼んでも断られる
    assert client(EIGYO).post("/api/skills/invoices/check-invoices", json={"month": "2026-11"}, headers=H).status_code == 404


def test_admin_pages_are_admin_only():
    staff = client(EIGYO)
    for path in ("/api/admin/users", "/api/admin/usage", "/api/admin/log"):
        assert staff.get(path).status_code == 403
    assert client(JIMU).get("/api/admin/users").status_code == 200


def test_companies_are_separated():
    a, b = client(JIMU), client(UNYU)
    ma, mb = a.get("/api/me").json(), b.get("/api/me").json()
    assert ma["company"] != mb["company"]
    names_a = {i["customer_name"] for i in a.post("/api/skills/invoices/check-invoices", json={"month": "2026-11"}, headers=H).json()["invoices"]}
    names_b = {i["customer_name"] for i in b.post("/api/skills/invoices/check-invoices", json={"month": "2026-11"}, headers=H).json()["invoices"]}
    assert names_a and names_b and names_a.isdisjoint(names_b)
    # 運送の会社には社内の質問・見積のスキルが無い（同じ名前でも他社のスキルは呼べない）
    assert b.post("/api/skills/qa/ask", json={"question": "有給は？"}, headers=H).status_code == 404
    assert b.get("/api/skills/estimate/info").status_code == 404
    assert a.get("/api/skills/estimate/samples/..%2F..%2Fcompany.json").status_code == 404
    # 他社の社員一覧は見えない
    assert {u["login_id"] for u in b.get("/api/admin/users").json()["users"]} == {"jimu", "unten"}


def test_logout():
    c = client(JIMU)
    assert c.post("/api/logout", headers=H).status_code == 200
    assert c.get("/api/me").status_code == 401


def test_stopped_user_is_logged_out():
    admin = client(JIMU)
    r = admin.post("/api/admin/users", json={"login_id": "temp01", "name": "見本 太郎", "role": "staff"}, headers=H).json()
    pw = r["password"]
    staff = client(("sample-setsubi", "temp01", pw))
    assert staff.get("/api/me").status_code == 200
    admin.post(f"/api/admin/users/{r['user']['id']}/active", json={"active": False}, headers=H)
    assert staff.get("/api/me").status_code == 401
    assert client().post("/api/login", json={"company": "sample-setsubi", "login_id": "temp01", "password": pw}, headers=H).status_code == 401


def test_last_admin_cannot_be_stopped():
    admin = client(UNYU)
    me = admin.get("/api/me").json()["user"]
    assert admin.post(f"/api/admin/users/{me['id']}/active", json={"active": False}, headers=H).status_code == 400


@pytest.mark.parametrize("text,skill", [
    ("今月の請求書をぜんぶ作って", "invoices"),
    ("来月から3か月の点検の案内を出して", "notices"),
    ("見積を作りたい", "estimate"),
    ("見積書の有効期限は何日ですか", "qa"),
    ("こんにちは", None),
])
def test_request_routing(text, skill):
    r = client(JIMU).post("/api/request", data={"text": text}, headers=H).json()
    assert r["skill_id"] == skill


def test_request_routing_respects_roles():
    r = client(EIGYO).post("/api/request", data={"text": "今月の請求書をぜんぶ作って"}, headers=H).json()
    assert r["skill_id"] is None


def test_invoice_flow_blocks_until_fixed_then_zip_and_log():
    c = client(UNYU)
    b = c.post("/api/skills/invoices/check-invoices", json={"month": "2026-11"}, headers=H).json()
    assert b["review_count"] > 0
    assert c.post("/api/skills/invoices/finish-invoices", json={"month": "2026-11"}, headers=H).status_code == 422
    bad = [l["row_id"] for i in b["invoices"] for l in i["lines"] if l["issues"]]
    req = {"month": "2026-11", "fixes": [{"row_id": r, "exclude": True} for r in bad]}
    b2 = c.post("/api/skills/invoices/check-invoices", json=req, headers=H).json()
    assert b2["complete"]
    r = c.post("/api/skills/invoices/finish-invoices", json=req, headers=H)
    assert r.status_code == 200 and r.headers["x-total"] == b2["grand_total"]
    assert any(n.startswith("請求一覧_") for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    log = c.get("/api/admin/log").json()["rows"]
    assert log[0]["action"] == "invoices.finish" and log[0]["user_name"] == "加藤 美穂"


def test_estimate_flow_from_sample():
    c = client(EIGYO)
    data = c.get("/api/skills/estimate/samples/order_03_printed.pdf").content
    r = c.post("/api/skills/estimate/read", files={"file": ("order_03_printed.pdf", data)}, headers=H).json()
    assert r["result"]["complete"]
    f = c.post("/api/skills/estimate/finish-estimate", json=r["request"], headers=H)
    assert f.status_code == 200 and f.headers["x-total"] == r["result"]["total"]


def test_question_with_verified_citation_and_log():
    c = client(EIGYO)
    r = c.post("/api/skills/qa/ask", json={"question": "見積書の有効期限は何日ですか"}, headers=H).json()
    assert r["found"] and r["citations"]
    cite = r["citations"][0]
    assert cite["title"] == "見積の決まり"
    src = c.get(f"/api/skills/qa/source/{cite['doc_id']}/{cite['section_id']}").json()
    assert cite["quote"].replace(" ", "") in src["text"].replace(" ", "")
    log = client(JIMU).get("/api/admin/log?skill_id=qa").json()["rows"]
    assert log and log[0]["action"] == "qa.ask" and log[0]["user_name"] == "高橋 健"


def test_question_not_in_documents():
    r = client(EIGYO).post("/api/skills/qa/ask", json={"question": "会社の創業は何年ですか"}, headers=H).json()
    assert not r["found"] and r["answer"] is None and r["citations"] == []


def test_question_masks_personal_info_in_log():
    c = client(EIGYO)
    c.post("/api/skills/qa/ask", json={"question": "090-1234-5678 の佐藤さんの有給は何日前までに届けますか"}, headers=H)
    row = client(JIMU).get("/api/admin/log?skill_id=qa").json()["rows"][0]
    assert "090-1234-5678" not in row["detail"]["question"]


def test_usage_page():
    u = client(JIMU).get("/api/admin/usage").json()
    assert u["mock"] is True and u["cap_yen"] == "20000" and u["level"] == "ok"
