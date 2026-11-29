"""入口。ログイン・画面・スキル・管理者のページの窓口。

    uvicorn app.main:app --port 8000

- 社員は「会社コード＋ログインID＋パスワード」でログインし、その会社のフォルダの中だけを使う。
- 使えるスキルは、会社の skills/*.yaml の roles（admin・staff）で決まる。
- AIを使う操作は、会社ごとの月の上限を確かめてから呼び、使った量と記録を残す。
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.sessions import SessionMiddleware

from .config import Settings, load_settings, parse_yen
from .core.excel import ExportError
from .core.knowledge import KnowledgeBase, mask_personal_info, retrieve
from .core.llm import ClaudeLLM, GeminiLLM
from .core.metering import MeteredLLM, PriceTable, cap_status, month_of
from .core.money import MasterError, PriceMaster
from .core.periods import default_window, month_from_phrase, shift_month, window_from_phrase
from .core.reader import ExtractionError, LiveReader, MockReader, load_input
from .core.store import ROLES, Store, StoreError, User
from .jobs import drafts, estimate, invoices, notices, qa
from .jobs.invoices import LedgerError
from .schemas import EstimateRequest, InvoiceRequest, JobPostRequest, JobSave, NoticeRequest, ReplyRequest
from .skills import JOB_TO_TYPE, Skill, load_skills_safe, skill_for
from .tenants import Tenant, TenantError, TenantStore, hash_password, verify_password

log = logging.getLogger("bantou")
logging.basicConfig(level=logging.INFO)

STATIC = Path(__file__).resolve().parent / "static"
WEB = Path(__file__).resolve().parents[1] / "web"  # 画面（試用版と同じもの）
settings: Settings = load_settings()
tenants = TenantStore(settings.companies_dir)
prices = PriceTable(settings.prices_path)
if settings.secret_key_is_random:
    log.warning("SECRET_KEY が未設定です。起動のたびにログインし直しになります（.env で設定してください）")
if not settings.cookie_secure:
    log.warning("COOKIE_SECURE=false です。インターネットに公開するときは https にして true にしてください")

app = FastAPI(title=settings.product_name, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="bantou_session",
                   max_age=8 * 60 * 60, same_site="lax", https_only=settings.cookie_secure)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/web", StaticFiles(directory=WEB), name="web")


@app.middleware("http")
async def guard(request: Request, call_next):
    # 他のサイトから送られた要求を受けない（画面の JavaScript は必ずこの印を付けて送る）
    if request.method == "POST" and request.url.path.startswith("/api/") and request.headers.get("x-requested-with") != "jimu":
        return JSONResponse({"detail": "受け付けられない要求です。"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def now() -> datetime:
    """「今月」などは会社の時間（既定は日本時間）で決める。"""
    return datetime.now(settings.timezone).replace(tzinfo=None)


def today() -> date:
    return now().date()


# ---------------------------------------------------------------------------
# ログイン
# ---------------------------------------------------------------------------
# 回数の制限はこのプロセスの中だけで数える。uvicorn は1プロセス（--workers 1）で動かすこと
_fails: dict[str, deque] = defaultdict(deque)
FAIL_LIMIT, FAIL_WINDOW, FAIL_KEYS = 10, 300, 10_000
_DUMMY_HASH = hash_password("dummy-password")
_LOGIN_ID_RE = re.compile(r"^[a-z0-9._-]{1,40}$")


def _too_many(key: str, t0: float) -> bool:
    q = _fails[key]
    while q and t0 - q[0] > FAIL_WINDOW:
        q.popleft()
    return len(q) >= FAIL_LIMIT


class LoginBody(BaseModel):
    company: str = Field(..., max_length=40)
    login_id: str = Field(..., max_length=40)
    password: str = Field(..., max_length=200)


@app.post("/api/login")
def login(body: LoginBody, request: Request) -> dict:
    # 失敗の回数は、接続元ごとと、アカウントごとに数える（プロキシの後ろに置くときは、プロキシ側でも制限する）
    t0 = time.monotonic()
    for key in [k for k, v in _fails.items() if not v or t0 - v[-1] > FAIL_WINDOW]:
        del _fails[key]
    if len(_fails) > FAIL_KEYS:  # でたらめな会社コードやIDで表を膨らませられないように
        for key in sorted(_fails, key=lambda k: _fails[k][-1])[: len(_fails) - FAIL_KEYS // 2]:
            del _fails[key]
    ip = request.client.host if request.client else "?"
    account = f"{body.company.strip().lower()}/{body.login_id.strip().lower()}"
    if _too_many(ip, t0) or _too_many(account, t0):
        raise HTTPException(429, "続けて間違えたため、5分ほど待ってからお試しください。")
    tenant = tenants.get(body.company)
    if tenant is None:
        verify_password(body.password, _DUMMY_HASH)  # 会社コードの有無を、かかる時間で当てられないように
        user = None
    else:
        user = tenant.store.authenticate(body.login_id, body.password)
    if tenant is None or user is None:
        _fails[ip].append(t0)
        _fails[account].append(t0)
        if tenant is not None:
            lid = body.login_id.strip().lower()
            # ID の欄にパスワードを打った場合などに、そのまま残さない
            tenant.store.log("login_failed", None, detail={"login_id": lid if _LOGIN_ID_RE.match(lid) else "（形の違う入力）"}, now=now())
        raise HTTPException(401, "会社コード・ログインID・パスワードのどれかが違います。")
    request.session.clear()
    request.session.update({"company": tenant.id, "uid": user.id})
    tenant.store.log("login", user, now=now())
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request) -> dict:
    t = tenants.get(request.session.get("company"))
    if t:
        t.store.log("logout", t.store.get_user(request.session.get("uid")), now=now())
    request.session.clear()
    return {"ok": True}


class Ctx:
    def __init__(self, tenant: Tenant, user: User):
        self.tenant, self.user = tenant, user
        self.store: Store = tenant.store

    def skills(self) -> list[Skill]:
        return load_skills_safe(self.tenant)[0]  # 書き方の誤ったスキルだけを外す（誤りは管理者の画面に出す）

    def skill(self, skill_id: str, stype: str) -> Skill:
        s = skill_for(self.skills(), self.user.role, skill_id=skill_id, stype=stype)
        if s is None:
            raise HTTPException(404, "このスキルは使えません。")
        return s

    def log(self, action: str, skill: Optional[Skill] = None, **detail) -> None:
        self.store.log(action, self.user, skill.id if skill else None, detail, now=now())


def current(request: Request) -> Ctx:
    t = tenants.get(request.session.get("company"))
    user = t.store.get_user(request.session.get("uid")) if t else None
    if t is None or user is None or not user.active:
        request.session.clear()
        raise HTTPException(401, "ログインしてください。")
    return Ctx(t, user)


def admin(ctx: Ctx = Depends(current)) -> Ctx:
    if not ctx.user.is_admin:
        raise HTTPException(403, "管理者だけが使えます。")
    return ctx


# ---------------------------------------------------------------------------
# AI（会社ごとの設定・月の上限・見本モード）
# ---------------------------------------------------------------------------
def provider_of(t: Tenant) -> str:
    return (t.ai.get("provider") or settings.default_provider).lower()


def mock_reason(t: Tenant) -> Optional[str]:
    if settings.mock_mode:
        return "設定で見本モードになっています。"
    p = provider_of(t)
    if p == "anthropic":
        return None if settings.anthropic_api_key else "鍵が無いため見本モードです。"
    if p == "gemini":
        return None if (settings.google_cloud_project or settings.gemini_api_key) else "鍵が無いため見本モードです。"
    return f"AIの指定 {p} が分からないため見本モードです。"


def cap_of(t: Tenant) -> Optional[Decimal]:
    """月の上限。会社の設定が優先。上限 0 は「AIを使わない」。"""
    raw = t.ai.get("monthly_cap_yen")
    try:
        return parse_yen(raw) if raw is not None else settings.default_monthly_cap_yen
    except ValueError as e:
        raise HTTPException(500, "会社の設定（monthly_cap_yen）が正しくありません。") from e


def masks(t: Tenant, skill: Optional[Skill] = None) -> bool:
    """AIに送る前に個人情報らしい文字を伏せるか（スキルの設定 → 会社の設定 → 伏せる）。"""
    if skill is not None and "mask_personal_info" in skill.settings:
        return bool(skill.settings["mask_personal_info"])
    return bool(t.ai.get("mask_personal_info", True))


def reader_of(ctx: Ctx, skill: Optional[Skill]):
    t = ctx.tenant
    own = tuple(t.info.get("own_names", []))
    if mock_reason(t) is not None:
        samples = skill.file(t, "samples") if skill and skill.settings.get("samples") else t.path("samples")
        return MockReader(samples, own)
    p = provider_of(t)
    if p == "anthropic":
        base = ClaudeLLM(settings.anthropic_api_key, t.ai.get("model") or settings.anthropic_model, settings.anthropic_effort, settings.anthropic_fallbacks)
    else:
        base = GeminiLLM(t.ai.get("model") or settings.gemini_model, api_key=settings.gemini_api_key,
                         project=settings.google_cloud_project, location=settings.google_cloud_location)
    return LiveReader(MeteredLLM(base, ctx.store, prices, cap_of(t), ctx.user, skill.id if skill else None, now()))


def tax_rate(t: Tenant) -> Decimal:
    return t.tax_rate if t.tax_rate is not None else settings.default_tax_rate


# ---------------------------------------------------------------------------
# 画面と「自分」の情報
# ---------------------------------------------------------------------------
SERVER_SCRIPTS = """<script src="/web/api-server.js"></script>
<script src="/web/app.js"></script>"""


def _page(name: str) -> str:
    """画面の HTML。試用版と同じ web/ の部品を使い、サーバー用の部品をつなぐ。"""
    html = (WEB / name).read_text(encoding="utf-8")
    return (html.replace("<!--CSS-->", '<link rel="stylesheet" href="/web/app.css">')
            .replace("<!--HEAD-->", "").replace("<!--SCRIPTS-->", SERVER_SCRIPTS).replace("{{PRODUCT}}", settings.product_name))


@app.get("/", include_in_schema=False)
def index(request: Request) -> Response:
    t = tenants.get(request.session.get("company"))
    u = t.store.get_user(request.session.get("uid")) if t else None
    page = "index.html" if u and u.active else "login.html"
    return Response(_page(page), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.get("/api/product")
def product() -> dict:
    return {"name": settings.product_name}


def _month_choices(d: date) -> dict:
    def label(y: int, m: int) -> dict:
        return {"value": f"{y:04d}-{m:02d}", "label": f"{y}年{m}月"}
    start, end = default_window(d)
    return {
        "months_past": [label(*shift_month(d.year, d.month, -i)) for i in range(12)],
        "months_future": [label(*shift_month(d.year, d.month, i)) for i in range(24)],
        "notice_default": {"start_month": start.isoformat()[:7], "end_month": end.isoformat()[:7]},
    }


@app.get("/api/me")
def me(ctx: Ctx = Depends(current)) -> dict:
    t = ctx.tenant
    out = {
        "product": settings.product_name,
        "company": t.name,
        "user": ctx.user.public(),
        "mock": mock_reason(t) is not None,
        "skills": [s.public() for s in ctx.skills() if s.allows(ctx.user.role)],
        "confidence_threshold": settings.confidence_threshold,
        "max_upload_mb": round(settings.max_upload_bytes / 1024 / 1024),
        "today": today().isoformat(),
        **_month_choices(today()),
    }
    if ctx.user.is_admin:
        out["usage"] = cap_status(ctx.store, cap_of(t), now())
        out["skill_errors"] = load_skills_safe(t)[1]
    return out


class PasswordBody(BaseModel):
    current: str = Field(..., max_length=200)
    new: str = Field(..., max_length=200)


@app.post("/api/me/password")
def change_password(body: PasswordBody, ctx: Ctx = Depends(current)) -> dict:
    try:
        ctx.store.change_password(ctx.user.id, body.current, body.new)
    except StoreError as e:
        raise HTTPException(400, str(e)) from e
    ctx.log("password_change")
    return {"ok": True}


async def _read_upload(file: Optional[UploadFile]) -> tuple[str, Optional[bytes]]:
    if file is None:
        return "", None
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(400, f"ファイルが大きすぎます（{round(settings.max_upload_bytes / 1024 / 1024)}MBまで）。")
    return Path(file.filename or "").name, data


def _download(name: str, content: bytes, media: str, total: Optional[Decimal] = None) -> Response:
    headers = {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}
    if total is not None:
        headers["X-Total"] = str(total)
    return Response(content, media_type=media, headers=headers)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# ---------------------------------------------------------------------------
# 頼みごと → スキル（振り分けには、頼みごとの頭の部分だけをAIに送る）
ROUTE_CHARS = 1500
# ---------------------------------------------------------------------------
@app.post("/api/request")
async def request_job(text: Optional[str] = Form(None), file: Optional[UploadFile] = File(None), ctx: Ctx = Depends(current)) -> dict:
    skills = ctx.skills()
    if file is not None:
        s = skill_for(skills, ctx.user.role, stype="estimate")
        return {"skill_id": s.id, "type": s.type} if s else {"skill_id": None}
    if not text or not text.strip():
        raise HTTPException(400, "頼みたいことを書いてください。")
    if len(text) > drafts.MAX_INQUIRY:
        raise HTTPException(400, f"{drafts.MAX_INQUIRY}文字までにしてください。")
    sent = mask_personal_info(text)[0] if masks(ctx.tenant) else text  # 頼みごとの文も、伏せてからAIに送る
    sent = sent[:ROUTE_CHARS]
    try:
        route = reader_of(ctx, None).route(sent)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    s = skill_for(skills, ctx.user.role, stype=JOB_TO_TYPE.get(route.job or "", ""))
    if s is None:
        return {"skill_id": None}
    out: dict = {"skill_id": s.id, "type": s.type}
    day = today()
    # 期間の言葉が無ければ初期値（請求は今月、案内は来月から3か月）。言葉があるのに分からなければ、選んでもらう
    if s.type == "invoice_batch":
        month = month_from_phrase(route.period_phrase, day) if route.period_phrase else f"{day.year:04d}-{day.month:02d}"
        out["month"], out["period_unknown"] = month, month is None
    elif s.type == "notice_batch":
        window = window_from_phrase(route.period_phrase, day)
        out["period_unknown"] = window is None
        if window:
            out["start_month"], out["end_month"] = window[0].isoformat()[:7], window[1].isoformat()[:7]
    elif s.type == "knowledge_qa":
        out["question"] = text.strip()
    elif s.type == "job_post":
        out["memo"] = text.strip()
    elif s.type == "reply":
        out["inquiry"] = text.strip()
    elif s.type == "estimate":
        out["text"] = text.strip()
    return out


# ---------------------------------------------------------------------------
# 型①：見積書
# ---------------------------------------------------------------------------
def _est_map(ctx: Ctx, s: Skill):
    try:
        return estimate.load_map(s.file(ctx.tenant, "template_map"))
    except ExportError as e:
        raise HTTPException(500, str(e)) from e


def _est_master(ctx: Ctx, s: Skill) -> PriceMaster:
    try:
        return PriceMaster.from_csv(s.file(ctx.tenant, "master"))
    except (OSError, MasterError) as e:
        raise HTTPException(500, f"単価表を読めません: {e}") from e


def _est_calc(ctx: Ctx, s: Skill, req: EstimateRequest):
    return estimate.calculate_estimate(req, _est_master(ctx, s), tax_rate=tax_rate(ctx.tenant),
                                       confidence_threshold=settings.confidence_threshold, max_lines=_est_map(ctx, s).rows)


def _samples(ctx: Ctx, s: Skill) -> list[dict]:
    if not s.settings.get("samples"):
        return []
    idx = s.file(ctx.tenant, "samples") / "index.json"
    if not idx.is_file():
        return []
    return [x for x in json.loads(idx.read_text(encoding="utf-8")) if (idx.parent / x["file"]).is_file()]


@app.get("/api/skills/{sid}/info")
def estimate_info(sid: str, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "estimate")
    return {
        "samples": _samples(ctx, s),
        "master": [{"code": i.code, "name": i.name, "spec": i.spec, "unit": i.unit, "unit_price": str(i.unit_price), "category": i.category}
                   for i in _est_master(ctx, s).items],
    }


@app.get("/api/skills/{sid}/samples/{name}", include_in_schema=False)
def estimate_sample(sid: str, name: str, ctx: Ctx = Depends(current)) -> FileResponse:
    s = ctx.skill(sid, "estimate")
    if name not in {x["file"] for x in _samples(ctx, s)}:
        raise HTTPException(404, "見本が見つかりません。")
    return FileResponse(s.file(ctx.tenant, "samples") / name, filename=name)


@app.post("/api/skills/{sid}/read")
async def estimate_read(sid: str, file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None), ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "estimate")
    filename, data = await _read_upload(file)
    if data is None and not (text and text.strip()):
        raise HTTPException(400, "注文のファイルか文章を入れてください。")
    try:
        doc = load_input(filename, data, text)
        extraction = reader_of(ctx, s).extract_order(doc)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    try:
        req = EstimateRequest(header=estimate.header_from_extraction(extraction), lines=estimate.lines_from_extraction(extraction, _est_master(ctx, s)))
    except ValidationError as e:
        raise HTTPException(400, "読み取り結果をうまく並べられませんでした。") from e
    result = _est_calc(ctx, s, req)
    ctx.log("estimate.read", s, file=doc.filename, kind=doc.kind, lines=len(req.lines), review=result.review_count)
    return {"filename": doc.filename, "kind": doc.kind, "text": doc.text if doc.kind == "text" else None,
            "notes": extraction.unreadable_notes, "request": req.model_dump(mode="json"), "result": result.model_dump(mode="json")}


@app.post("/api/skills/{sid}/check-estimate")
def estimate_check(sid: str, req: EstimateRequest, ctx: Ctx = Depends(current)) -> dict:
    return _est_calc(ctx, ctx.skill(sid, "estimate"), req).model_dump(mode="json")


@app.post("/api/skills/{sid}/finish-estimate")
def estimate_finish(sid: str, req: EstimateRequest, ctx: Ctx = Depends(current)) -> Response:
    s = ctx.skill(sid, "estimate")
    result = _est_calc(ctx, s, req)
    stamp = now()
    try:
        name, content = estimate.export(result, req.header, ctx.tenant.public_info(), s.file(ctx.tenant, "template"),
                                        _est_map(ctx, s), stamp.date(), stamp.strftime("Q%Y%m%d-%H%M%S"))
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    ctx.log("estimate.finish", s, file=name, total=str(result.total), lines=len(result.lines))
    return _download(name, content, XLSX, result.total)


# ---------------------------------------------------------------------------
# 型②：請求書をまとめて
# ---------------------------------------------------------------------------
def _invoice_batch(ctx: Ctx, s: Skill, req: InvoiceRequest):
    t = ctx.tenant
    try:
        tmap = invoices.load_map(s.file(t, "template_map"))
        master = PriceMaster.from_csv(s.file(t, "master"))
        batch = invoices.build(req, invoices.load_customers(s.file(t, "customers")), invoices.load_deliveries(s.file(t, "deliveries")),
                               master, tax_rate(t), tmap.rows)
    except ExportError as e:
        raise HTTPException(500, str(e)) from e
    except (LedgerError, MasterError) as e:
        raise HTTPException(400, str(e)) from e
    return batch, tmap


@app.post("/api/skills/{sid}/check-invoices")
def invoices_check(sid: str, req: InvoiceRequest, ctx: Ctx = Depends(current)) -> dict:
    return _invoice_batch(ctx, ctx.skill(sid, "invoice_batch"), req)[0].model_dump(mode="json")


@app.post("/api/skills/{sid}/finish-invoices")
def invoices_finish(sid: str, req: InvoiceRequest, ctx: Ctx = Depends(current)) -> Response:
    s = ctx.skill(sid, "invoice_batch")
    batch, tmap = _invoice_batch(ctx, s, req)
    try:
        name, content, files = invoices.export(batch, s.file(ctx.tenant, "template"), tmap)
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    ctx.log("invoices.finish", s, month=req.month, files=len(files), total=str(batch.grand_total))
    return _download(name, content, "application/zip", batch.grand_total)


# ---------------------------------------------------------------------------
# 型③：お客さんへの案内をまとめて
# ---------------------------------------------------------------------------
def _notice_batch(ctx: Ctx, s: Skill, req: NoticeRequest, allow_draft: bool):
    t = ctx.tenant
    reader = reader_of(ctx, s) if allow_draft else None

    def drafter(category: str, title: str):
        if reader is None:
            return None, None
        try:
            return reader.draft_letter(category, title)
        except ExtractionError as e:
            return None, str(e)

    try:
        rules = notices.load_rules(s.file(t, "rules"))
        return notices.build(req, notices.load_records(s.file(t, "records")), invoices.load_customers(s.file(t, "customers")), rules, drafter,
                             allow_draft=allow_draft)
    except ValidationError:
        raise
    except ValueError as e:  # 台帳・案内の決まりの書き方、期間の指定の誤り
        raise HTTPException(400, str(e)) from e


@app.post("/api/skills/{sid}/check-notices")
def notices_check(sid: str, req: NoticeRequest, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "notice_batch")
    batch, notes = _notice_batch(ctx, s, req, allow_draft=True)
    drafted = [l.category for l in batch.letters if l.category not in req.letters]
    if drafted:
        ctx.log("notices.draft", s, categories=drafted)
    return {**batch.model_dump(mode="json"), "notes": notes}


@app.post("/api/skills/{sid}/finish-notices")
def notices_finish(sid: str, req: NoticeRequest, ctx: Ctx = Depends(current)) -> Response:
    s = ctx.skill(sid, "notice_batch")
    batch, _ = _notice_batch(ctx, s, req, allow_draft=False)  # 仕上げでは下書きし直さない（画面で確かめた本文だけ）
    try:
        name, content, _ = notices.export(batch, ctx.tenant.public_info(), today())
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    ctx.log("notices.finish", s, letters=sum(1 for x in batch.targets if not x.excluded))
    return _download(name, content, "application/zip")


# ---------------------------------------------------------------------------
# 型④：社内の質問
# ---------------------------------------------------------------------------
class AskBody(BaseModel):
    question: str = Field(..., max_length=qa.MAX_QUESTION)


def _kb_sections(ctx: Ctx, s: Skill):
    return KnowledgeBase(ctx.tenant.path("knowledge")).sections(s.settings.get("documents") or None)


@app.post("/api/skills/{sid}/ask")
def ask(sid: str, body: AskBody, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "knowledge_qa")
    try:
        result = qa.ask(body.question, _kb_sections(ctx, s), reader_of(ctx, s), mask=masks(ctx.tenant, s))
    except qa.QAError as e:
        raise HTTPException(400, str(e)) from e
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    ctx.log("qa.ask", s, question=mask_personal_info(body.question)[0], found=result.found,
            citations=[f"{c['doc_id']}#{c['section_id']}" for c in result.citations],
            sources=list(dict.fromkeys(c["title"] for c in result.citations)), invalid_citations=result.invalid_citations)
    return result.public()


@app.get("/api/skills/{sid}/source/{doc_id}/{section_id}")
def source(sid: str, doc_id: str, section_id: str, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "knowledge_qa")
    for sec in _kb_sections(ctx, s):
        if sec.doc_id == doc_id and sec.section_id == section_id:
            return {"title": sec.title, "heading": sec.heading, "text": sec.text}
    raise HTTPException(404, "その箇所は見つかりません。")


# ---------------------------------------------------------------------------
# 型⑤：求人原稿　型⑥：問い合わせへの返信（AIは文を書くだけ。数字・約束・言い方はプログラムが確かめる）
# ---------------------------------------------------------------------------
class MemoBody(BaseModel):
    memo: str = Field(..., max_length=drafts.MAX_MEMO)


class ReplyBody(BaseModel):
    inquiry: str = Field("", max_length=drafts.MAX_INQUIRY)
    memo: str = Field("", max_length=drafts.MAX_MEMO)


def _all_sections(ctx: Ctx, s: Skill):
    return KnowledgeBase(ctx.tenant.path("knowledge")).sections(s.settings.get("documents") or None)


def _job_texts(ctx: Ctx, s: Skill, memo: str) -> list[str]:
    """求人原稿の数字・待遇を確かめる元の資料（見出しも含む）。"""
    secs = _all_sections(ctx, s)
    return [f"{x.heading}\n{x.text}" for x in (retrieve(memo, secs) if secs else [])]


@app.post("/api/skills/{sid}/draft-job-post")
def job_post_draft(sid: str, body: MemoBody, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "job_post")
    memo = body.memo.strip()
    if not memo:
        raise HTTPException(400, "求人のメモを書いてください。")
    secs = _all_sections(ctx, s)
    found = retrieve(memo, secs) if secs else []
    try:
        raw = reader_of(ctx, s).draft_job_post(drafts.mask(memo, masks(ctx.tenant, s)), found)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    req = JobPostRequest(memo=memo, draft=drafts.finalize_job_post(raw))
    result = drafts.check_job_post(req, _job_texts(ctx, s, memo))
    ctx.log("job_post.draft", s, review=result.review_count)
    return {"request": req.model_dump(mode="json"), "result": result.model_dump(mode="json")}


@app.post("/api/skills/{sid}/check-job-post")
def job_post_check(sid: str, req: JobPostRequest, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "job_post")
    return drafts.check_job_post(req, _job_texts(ctx, s, req.memo)).model_dump(mode="json")


@app.post("/api/skills/{sid}/finish-job-post")
def job_post_finish(sid: str, req: JobPostRequest, ctx: Ctx = Depends(current)) -> Response:
    s = ctx.skill(sid, "job_post")
    result = drafts.check_job_post(req, _job_texts(ctx, s, req.memo))
    try:
        name, content = drafts.export_job_post(req, result, ctx.tenant.public_info())
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    ctx.log("job_post.finish", s, file=name)
    return _download(name, content, DOCX)


@app.post("/api/skills/{sid}/draft-reply")
def reply_draft(sid: str, body: ReplyBody, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "reply")
    inquiry, memo = body.inquiry.strip(), body.memo.strip()
    if not inquiry and not memo:
        raise HTTPException(400, "問い合わせの文か、伝えたいことを入れてください。")
    secs = _all_sections(ctx, s)
    found = retrieve(f"{inquiry}\n{memo}", secs) if secs else []
    on = masks(ctx.tenant, s)
    try:
        raw = reader_of(ctx, s).draft_reply(drafts.mask(inquiry, on), drafts.mask(memo, on), found)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    raw.subject, raw.body = drafts.clean(raw.subject, 200), drafts.clean(raw.body, 4000)
    req = ReplyRequest(inquiry=inquiry, memo=memo, draft=raw)
    result = drafts.check_reply(req, secs)
    ctx.log("reply.draft", s, review=result.review_count, sources=list(dict.fromkeys(c["title"] for c in result.citations)))
    return {"request": req.model_dump(mode="json"), "result": result.model_dump(mode="json")}


@app.post("/api/skills/{sid}/check-reply")
def reply_check(sid: str, req: ReplyRequest, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "reply")
    return drafts.check_reply(req, _all_sections(ctx, s)).model_dump(mode="json")


@app.post("/api/skills/{sid}/finish-reply")
def reply_finish(sid: str, req: ReplyRequest, ctx: Ctx = Depends(current)) -> dict:
    s = ctx.skill(sid, "reply")
    result = drafts.check_reply(req, _all_sections(ctx, s))
    try:
        out = drafts.reply_text(req, result, ctx.tenant.public_info())
    except ExportError as e:
        raise HTTPException(422, str(e)) from e
    ctx.log("reply.finish", s, subject=mask_personal_info(out["subject"])[0][:60])
    return out


# ---------------------------------------------------------------------------
# 最近の履歴（社員ごと。本人にしか見えない）
# ---------------------------------------------------------------------------
@app.get("/api/jobs")
def jobs_list(ctx: Ctx = Depends(current)) -> dict:
    usable = {s.id for s in ctx.skills() if s.allows(ctx.user.role)}
    return {"jobs": [j for j in ctx.store.jobs(ctx.user) if j["skill_id"] in usable]}


@app.get("/api/jobs/{job_id}")
def jobs_get(job_id: int, ctx: Ctx = Depends(current)) -> dict:
    j = ctx.store.job(ctx.user, job_id)
    if j is None or skill_for(ctx.skills(), ctx.user.role, skill_id=j["skill_id"]) is None:
        raise HTTPException(404, "その履歴は見つかりません。")
    return j


@app.post("/api/jobs")
def jobs_save(body: JobSave, ctx: Ctx = Depends(current)) -> dict:
    if skill_for(ctx.skills(), ctx.user.role, skill_id=body.skill_id) is None:
        raise HTTPException(404, "このスキルは使えません。")
    try:
        return {"id": ctx.store.save_job(ctx.user, body.skill_id, body.title, body.state, body.id, now=now())}
    except StoreError as e:
        raise HTTPException(400, str(e)) from e


# ---------------------------------------------------------------------------
# 管理者のページ
# ---------------------------------------------------------------------------
class NewUser(BaseModel):
    login_id: str = Field(..., max_length=40)
    name: str = Field(..., max_length=40)
    role: str = Field(..., pattern="^(admin|staff)$")


class ActiveBody(BaseModel):
    active: bool


@app.get("/api/admin/users")
def admin_users(ctx: Ctx = Depends(admin)) -> dict:
    return {"users": [u.public() for u in ctx.store.users()], "roles": list(ROLES)}


@app.post("/api/admin/users")
def admin_add_user(body: NewUser, ctx: Ctx = Depends(admin)) -> dict:
    try:
        user, password = ctx.store.add_user(body.login_id, body.name, body.role, now=now())
    except StoreError as e:
        raise HTTPException(400, str(e)) from e
    ctx.log("admin.user_add", login_id=user.login_id, role=user.role)
    return {"user": user.public(), "password": password}


@app.post("/api/admin/users/{user_id}/active")
def admin_set_active(user_id: int, body: ActiveBody, ctx: Ctx = Depends(admin)) -> dict:
    try:
        user = ctx.store.set_active(user_id, body.active)
    except StoreError as e:
        raise HTTPException(400, str(e)) from e
    ctx.log("admin.user_active", login_id=user.login_id, active=user.active)
    return {"user": user.public()}


@app.post("/api/admin/users/{user_id}/reset")
def admin_reset(user_id: int, ctx: Ctx = Depends(admin)) -> dict:
    try:
        password = ctx.store.reset_password(user_id)
    except StoreError as e:
        raise HTTPException(400, str(e)) from e
    target = ctx.store.get_user(user_id)
    ctx.log("admin.user_reset", login_id=target.login_id if target else None)
    return {"password": password}


@app.get("/api/admin/usage")
def admin_usage(ctx: Ctx = Depends(admin)) -> dict:
    n = now()
    names = {s.id: s.name for s in ctx.skills()}
    summary = ctx.store.month_summary(month_of(n))
    for row in summary["skills"]:
        row["name"] = names.get(row["skill_id"], "頼みごとの振り分け" if row["skill_id"] is None else row["skill_id"])
    return {**summary, **cap_status(ctx.store, cap_of(ctx.tenant), n), "provider": provider_of(ctx.tenant), "mock": mock_reason(ctx.tenant) is not None}


ACTION_LABELS = {
    "login": "ログイン", "login_failed": "ログイン失敗", "logout": "ログアウト",
    "estimate.read": "見積：注文を読み取り", "estimate.finish": "見積：Excelを作成",
    "invoices.finish": "請求：まとめて作成", "notices.draft": "案内：本文の下書き", "notices.finish": "案内：まとめて作成",
    "qa.ask": "質問", "job_post.draft": "求人：下書き", "job_post.finish": "求人：Wordを作成", "reply.draft": "返信：下書き", "reply.finish": "返信：仕上げ", "password_change": "パスワードを変更", "admin.user_add": "社員を追加", "admin.user_active": "社員の利用を変更", "admin.user_reset": "パスワードを再発行",
}


def _yen(v) -> str:
    try:
        return f"{Decimal(str(v)):,.0f}円"
    except Exception:  # 記録が壊れていても一覧は出す
        return str(v)


def describe(action: str, d: dict) -> str:
    """記録の中身を、管理者が読める日本語の一文にする。記録が壊れていても一覧は出す。"""
    try:
        return _describe(action, d)
    except (TypeError, ValueError, AttributeError):
        return ""


def _describe(action: str, d: dict) -> str:
    role = {"admin": "管理者", "staff": "一般"}
    if action in ("admin.user_add",):
        return f"ログインID {d.get('login_id')}（{role.get(d.get('role'), d.get('role'))}）"
    if action == "admin.user_active":
        return f"ログインID {d.get('login_id')} を{'使えるように' if d.get('active') else '止めた'}"
    if action in ("admin.user_reset", "login_failed"):
        return f"ログインID {d.get('login_id')}"
    if action == "qa.ask":
        found = "答えた（出典 " + "、".join(d.get("sources") or d.get("citations") or []) + "）" if d.get("found") else "資料に見当たらない"
        return f"「{d.get('question', '')}」→ {found}"
    if action == "estimate.read":
        return f"{d.get('file')} を読み取り（{d.get('lines')}行、赤枠 {d.get('review')}）"
    if action == "estimate.finish":
        return f"{d.get('file')}（合計 {_yen(d.get('total'))}）"
    if action == "invoices.finish":
        y, m = str(d.get("month", "-")).split("-")[:2] if "-" in str(d.get("month", "")) else ("", "")
        return f"{int(y)}年{int(m)}月分 {d.get('files')}ファイル（合計 {_yen(d.get('total'))}）" if y else ""
    if action == "notices.draft":
        return "、".join(d.get("categories") or [])
    if action == "notices.finish":
        return f"{d.get('letters')}通"
    if action in ("job_post.draft", "reply.draft"):
        src = "、".join(d.get("sources") or [])
        return f"赤枠 {d.get('review')}" + (f"（出典 {src}）" if src else "")
    if action == "job_post.finish":
        return str(d.get("file") or "")
    if action == "reply.finish":
        return f"件名「{d.get('subject', '')}」"
    return ""


@app.get("/api/admin/log")
def admin_log(limit: int = 200, user_id: Optional[int] = None, skill_id: Optional[str] = None, ctx: Ctx = Depends(admin)) -> dict:
    rows = ctx.store.audit(limit=limit, user_id=user_id, skill_id=skill_id)
    for r in rows:
        r["label"] = ACTION_LABELS.get(r["action"], r["action"])
        r["text"] = describe(r["action"], r["detail"])
    return {"rows": rows}


@app.exception_handler(TenantError)
def tenant_error(_: Request, e: TenantError):
    return JSONResponse({"detail": str(e)}, status_code=400)
