"""文書の下書き（求人原稿・問い合わせへの返信）、最近の履歴、新しい画面のテスト。

AIは文を書くだけ。数字・待遇・約束・年齢や性別の言い方は、プログラムが確かめて赤枠にする。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.reader import MockReader
from app.jobs import drafts
from app.main import app
from app.schemas import JobPostDraft, JobPostRequest, ReplyDraft, ReplyRequest

H = {"X-Requested-With": "jimu"}
MEMO = "現場スタッフ募集\n雇用形態：正社員\n給与：日給12,000円〜15,000円\n勤務時間：8:00〜17:00\n休日：日曜・祝日、月2回土曜\n勤務地：山形市内の現場\n配管工事の補助作業。未経験でも大丈夫"
INQ = "件名：給湯器の故障について\n株式会社サンプル設備工業 御中\n昨日から給湯器のお湯が出ません。3年前に取り付けてもらったものです。\n佐藤（090-1234-5678）"


def client(login_id="jimu", password="setsubi-jimu", company="sample-setsubi") -> TestClient:
    c = TestClient(app)
    r = c.post("/api/login", json={"company": company, "login_id": login_id, "password": password}, headers=H)
    assert r.status_code == 200, r.text
    return c


def codes(result: dict, field: str) -> set[str]:
    return {i["code"] for i in result["issues"] if i["field"] == field}


# ---------------------------------------------------------------- 求人原稿
def test_job_post_draft_check_and_word():
    c = client()
    r = c.post("/api/skills/job_post/draft-job-post", json={"memo": MEMO}, headers=H).json()
    req, res = r["request"], r["result"]
    assert req["draft"]["wage"] == "日給12,000円〜15,000円"   # メモのまま
    assert res["complete"] and res["title"] == "求人：現場スタッフ"
    f = c.post("/api/skills/job_post/finish-job-post", json=req, headers=H)
    assert f.status_code == 200 and f.content[:2] == b"PK" and "docx" in f.headers["content-disposition"]


def test_job_post_flags_numbers_perks_and_limiting_words():
    c = client()
    req = c.post("/api/skills/job_post/draft-job-post", json={"memo": MEMO}, headers=H).json()["request"]
    req["draft"]["wage"] = "月給30万円"                          # メモに無い給与（AIが作った数字）
    req["draft"]["appeal"] = "20代が活躍中の若い職場です。賞与あり。"   # 年齢・書かれていない待遇
    res = c.post("/api/skills/job_post/check-job-post", json=req, headers=H).json()
    assert codes(res, "wage") == {"number"}
    assert codes(res, "appeal") == {"limiting", "perk", "number"}
    assert not res["complete"]
    assert c.post("/api/skills/job_post/finish-job-post", json=req, headers=H).status_code == 422
    # 「確認した」で数字・待遇の赤枠は消える。年齢・性別の言い方は、言い換えるまで消えない
    req["confirmed"] = ["wage", "appeal"]
    res = c.post("/api/skills/job_post/check-job-post", json=req, headers=H).json()
    assert codes(res, "wage") == set() and codes(res, "appeal") == {"limiting"}
    req["draft"]["appeal"] = "未経験から始めた先輩が多い職場です。"
    assert c.post("/api/skills/job_post/check-job-post", json=req, headers=H).json()["complete"]


def test_job_post_does_not_fill_missing_fields():
    c = client()
    r = c.post("/api/skills/job_post/draft-job-post", json={"memo": "倉庫の仕分けスタッフ募集\n給与：時給1,000円"}, headers=H).json()
    assert r["request"]["draft"]["hours"] is None
    assert {"hours", "holidays", "location"} <= {i["field"] for i in r["result"]["issues"] if i["code"] == "missing"}


def test_job_post_numbers_may_come_from_company_documents():
    # 「採用と待遇」に書いてある数字（翌月15日払い）は使ってよい。資料の見出し（社会保険）も待遇として使ってよい
    texts = ["給与の払い方\n給与は毎月末締め、翌月15日払いです。", "社会保険\n正社員は、健康保険・厚生年金・雇用保険・労災保険に入ります。"]
    req = JobPostRequest(memo=MEMO, draft=JobPostDraft(job_title="現場スタッフ", employment="正社員", wage="日給12,000円（翌月15日払い）", hours="8:00〜17:00",
                                                       holidays="日曜", location="山形市", benefits="社会保険完備", description="配管工事の補助作業です。"))
    assert drafts.check_job_post(req, texts).complete
    assert not drafts.check_job_post(req, []).complete


def test_limiting_words():
    assert drafts.limiting_words("男性のみ・35歳まで・主婦歓迎") == ["男性のみ", "35歳まで", "主婦"]
    assert drafts.limiting_words("2代目の社長と、18歳以上の方") == []


# ---------------------------------------------------------------- 問い合わせへの返信
def test_reply_draft_masks_inquiry_and_adds_signature(monkeypatch):
    seen = []
    orig = MockReader.draft_reply
    monkeypatch.setattr(MockReader, "draft_reply", lambda self, i, m, s: (seen.append(i), orig(self, i, m, s))[1])
    c = client()
    r = c.post("/api/skills/reply/draft-reply", json={"inquiry": INQ, "memo": "明日の午前中に伺えます"}, headers=H).json()
    assert seen and "090-1234-5678" not in seen[-1]
    req, res = r["request"], r["result"]
    assert "明日の午前中に伺えます" in req["draft"]["body"] and res["complete"]
    out = c.post("/api/skills/reply/finish-reply", json=req, headers=H).json()
    assert out["subject"] == "Re: 給湯器の故障について"
    assert out["body"].endswith("TEL 023-000-0000") and "株式会社サンプル設備工業" in out["body"]


def test_reply_flags_promises_and_numbers_not_in_sources():
    c = client()
    req = c.post("/api/skills/reply/draft-reply", json={"inquiry": INQ, "memo": ""}, headers=H).json()["request"]
    req["draft"]["body"] = "佐藤様\n修理は無料で、5日以内に必ず直します。3年前の製品ですね。"
    res = c.post("/api/skills/reply/check-reply", json=req, headers=H).json()
    body = {i["code"]: i["words"] for i in res["issues"] if i["field"] == "body"}
    assert body["number"] == ["5"]                  # 3 は問い合わせにある
    assert set(body["promise"]) == {"無料", "必ず"}
    assert c.post("/api/skills/reply/finish-reply", json=req, headers=H).status_code == 422
    req["confirmed"] = ["body"]
    assert c.post("/api/skills/reply/check-reply", json=req, headers=H).json()["complete"]


def test_reply_promise_allowed_when_in_memo_or_cited_rule():
    sections = __import__("app.core.knowledge", fromlist=["KnowledgeBase"]).KnowledgeBase(
        __import__("pathlib").Path(__import__("os").environ["COMPANIES_DIR"]) / "sample-setsubi" / "knowledge").sections()
    rule = next(s for s in sections if s.title == "お客様対応の決まり" and "値引き" in s.heading)
    draft = ReplyDraft(subject="Re: 値引きの件", body="値引きや無料の対応は、社長の承認を取ってからお伝えします。",
                       citations=[{"doc_id": rule.doc_id, "section_id": rule.section_id, "quote": "値引きや無料の対応は、営業担当だけでは決めません。"},
                                  {"doc_id": "D999", "section_id": "s01", "quote": "存在しない資料から引いた文です"}])
    res = drafts.check_reply(ReplyRequest(inquiry="値引きできますか", draft=draft), sections)
    assert res.complete and len(res.citations) == 1 and res.invalid_citations == 1
    assert drafts.CITATION_NOTE in res.notes


def test_reply_staff_note_for_accidents():
    res = drafts.check_reply(ReplyRequest(inquiry="作業の人がぶつかって、壁が壊れて子どもがけがをしました", draft=ReplyDraft(body="申し訳ございません。")), [])
    assert drafts.STAFF_NOTE in res.notes


# ---------------------------------------------------------------- 振り分け
def test_pasted_mail_and_new_jobs_are_routed():
    c = client()
    r = c.post("/api/request", data={"text": INQ}, headers=H).json()
    assert r["skill_id"] == "reply" and r["inquiry"] == INQ
    r = c.post("/api/request", data={"text": "現場スタッフの求人を作って"}, headers=H).json()
    assert r["skill_id"] == "job_post" and r["memo"]
    r = c.post("/api/request", data={"text": "納期変更のお詫び文を書いて"}, headers=H).json()
    assert r["skill_id"] == "reply"
    assert c.post("/api/request", data={"text": "あ" * 6001}, headers=H).status_code == 400


# ---------------------------------------------------------------- 最近の履歴
def test_history_is_per_user_and_per_skill():
    a, b = client(), client("eigyo", "setsubi-eigyo")
    jid = a.post("/api/jobs", json={"skill_id": "reply", "title": "返信：テスト", "state": {"x": 1}}, headers=H).json()["id"]
    assert a.post("/api/jobs", json={"id": jid, "skill_id": "reply", "title": "返信：テスト2", "state": {"x": 2}}, headers=H).json()["id"] == jid
    got = a.get(f"/api/jobs/{jid}").json()
    assert got["title"] == "返信：テスト2" and got["state"] == {"x": 2}
    assert any(j["id"] == jid for j in a.get("/api/jobs").json()["jobs"])
    # 他の社員には見えない・書き換えられない（同じ id を送っても、自分の新しい履歴になる）
    assert b.get(f"/api/jobs/{jid}").status_code == 404
    assert all(j["id"] != jid for j in b.get("/api/jobs").json()["jobs"])
    other = b.post("/api/jobs", json={"id": jid, "skill_id": "reply", "title": "乗っ取り", "state": {}}, headers=H).json()["id"]
    assert other != jid and a.get(f"/api/jobs/{jid}").json()["title"] == "返信：テスト2"
    # 使えないスキルの履歴は残せない（一般の社員と請求書チェック）
    assert b.post("/api/jobs", json={"skill_id": "invoices", "title": "請求", "state": {}}, headers=H).status_code == 404


def test_history_keeps_latest_only():
    c = client()
    for i in range(55):
        c.post("/api/jobs", json={"skill_id": "qa", "title": f"質問{i}", "state": {}}, headers=H)
    jobs = c.get("/api/jobs").json()["jobs"]
    assert len(jobs) == 20 and jobs[0]["title"] == "質問54"


# ---------------------------------------------------------------- 画面
def test_new_screen_is_served():
    c = client()
    html = c.get("/").text
    assert "/web/app.js" in html and "/web/api-server.js" in html and "Nodus AI" in html
    me = c.get("/api/me").json()
    assert me["product"] == "Nodus AI"
    names = [s["name"] for s in me["skills"]]
    assert names[:5] == ["見積書の下書き", "求人原稿の作成", "問い合わせ返信", "社内規程を検索", "請求書チェック"]
    assert [s["id"] for s in me["skills"] if s["home"]] == ["estimate", "reply", "qa"]
    assert TestClient(app).get("/web/app.js").status_code == 200
