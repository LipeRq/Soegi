"""画面の窓口のテスト：ログイン・会社ごとの分離・他サイトからの要求の拒否・3つの仕事の通し。"""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app

H = {"X-Requested-With": "jimu"}


def client(company: str | None = None, password: str | None = None) -> TestClient:
    c = TestClient(app)
    if company:
        r = c.post("/api/login", json={"company": company, "password": password}, headers=H)
        assert r.status_code == 200, r.text
    return c


def test_login_required():
    c = client()
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/invoices/check", json={"month": "2026-11"}, headers=H).status_code == 401
    assert "ログイン" in c.get("/").text


def test_wrong_password_and_unknown_company():
    c = client()
    assert c.post("/api/login", json={"company": "sample-setsubi", "password": "nope"}, headers=H).status_code == 401
    assert c.post("/api/login", json={"company": "../sample-setsubi", "password": "setsubi-demo"}, headers=H).status_code == 401
    assert c.post("/api/login", json={"company": "nothing", "password": "x"}, headers=H).status_code == 401


def test_cross_site_post_is_rejected():
    c = client()
    assert c.post("/api/login", json={"company": "sample-setsubi", "password": "setsubi-demo"}).status_code == 403


def test_companies_are_separated():
    a = client("sample-setsubi", "setsubi-demo")
    b = client("sample-unyu", "unyu-demo")
    ma, mb = a.get("/api/me").json(), b.get("/api/me").json()
    assert ma["company"] != mb["company"]
    assert {m["code"] for m in ma["master"]}.isdisjoint({m["code"] for m in mb["master"]})
    names_a = {i["customer_name"] for i in a.post("/api/invoices/check", json={"month": "2026-11"}, headers=H).json()["invoices"]}
    names_b = {i["customer_name"] for i in b.post("/api/invoices/check", json={"month": "2026-11"}, headers=H).json()["invoices"]}
    assert names_a and names_b and names_a.isdisjoint(names_b)
    # 他社の見本や、フォルダの外のファイルは読めない
    assert b.get("/api/samples/mail_01_construction.txt").status_code == 404
    assert a.get("/api/samples/..%2Fcompany.json").status_code in (404, 400)


def test_logout():
    c = client("sample-setsubi", "setsubi-demo")
    assert c.post("/api/logout", headers=H).status_code == 200
    assert c.get("/api/me").status_code == 401


@pytest.mark.parametrize("text,job", [("今月の請求書をぜんぶ作って", "invoices"), ("来月から3か月の点検の案内を出して", "notices"), ("見積を作りたい", "estimate"), ("こんにちは", None)])
def test_request_routing(text, job):
    c = client("sample-setsubi", "setsubi-demo")
    r = c.post("/api/request", data={"text": text}, headers=H).json()
    assert r["job"] == job
    if job == "invoices":
        assert len(r["month"]) == 7
    if job == "notices":
        assert r["start_month"] <= r["end_month"]


def test_invoice_flow_blocks_until_fixed_then_zip():
    c = client("sample-unyu", "unyu-demo")
    b = c.post("/api/invoices/check", json={"month": "2026-11"}, headers=H).json()
    assert b["review_count"] > 0
    assert c.post("/api/invoices/finish", json={"month": "2026-11"}, headers=H).status_code == 422
    bad = [l["row_id"] for i in b["invoices"] for l in i["lines"] if l["issues"]]
    req = {"month": "2026-11", "fixes": [{"row_id": r, "exclude": True} for r in bad]}
    b2 = c.post("/api/invoices/check", json=req, headers=H).json()
    assert b2["complete"]
    r = c.post("/api/invoices/finish", json=req, headers=H)
    assert r.status_code == 200 and r.headers["x-total"] == b2["grand_total"]
    assert any(n.startswith("請求一覧_") for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())


def test_estimate_flow_from_sample():
    c = client("sample-setsubi", "setsubi-demo")
    data = c.get("/api/samples/order_03_printed.pdf").content
    r = c.post("/api/estimate/read", files={"file": ("order_03_printed.pdf", data)}, headers=H).json()
    assert r["result"]["complete"]
    f = c.post("/api/estimate/finish", json=r["request"], headers=H)
    assert f.status_code == 200 and f.headers["x-total"] == r["result"]["total"]
