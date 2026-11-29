"""入口。ログイン・画面・3つの仕事の窓口。

    uvicorn app.main:app --port 8000

会社ごとにログインし、その会社のフォルダ（data/companies/<会社コード>/）の中だけを使う。
"""
from __future__ import annotations

import logging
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
from pydantic import BaseModel, ValidationError
from starlette.middleware.sessions import SessionMiddleware

from .config import load_settings
from .core.excel import ExportError
from .core.money import MasterError, PriceMaster
from .core.periods import month_from_phrase, shift_month, window_from_phrase
from .core.reader import ExtractionError, get_reader, load_input, mock_reason
from .jobs import estimate, invoices, notices
from .schemas import EstimateRequest, InvoiceRequest, NoticeRequest
from .tenants import Tenant, TenantError, TenantStore

log = logging.getLogger("jimu")
logging.basicConfig(level=logging.INFO)

STATIC = Path(__file__).resolve().parent / "static"
settings = load_settings()
store = TenantStore(settings.companies_dir)
if settings.secret_key_is_random:
    log.warning("SECRET_KEY が未設定です。起動のたびにログインし直しになります（.env で設定してください）")

app = FastAPI(title="事務まかせ", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="jimu_session",
    max_age=8 * 60 * 60,
    same_site="lax",
    https_only=settings.cookie_secure,
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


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


# ---------------------------------------------------------------------------
# ログイン
# ---------------------------------------------------------------------------
_attempts: dict[str, deque] = defaultdict(deque)
LOGIN_LIMIT, LOGIN_WINDOW = 10, 300


class LoginBody(BaseModel):
    company: str
    password: str


@app.post("/api/login")
def login(body: LoginBody, request: Request) -> dict:
    ip = request.client.host if request.client else "?"
    q = _attempts[ip]
    now = time.monotonic()
    while q and now - q[0] > LOGIN_WINDOW:
        q.popleft()
    if len(q) >= LOGIN_LIMIT:
        raise HTTPException(429, "続けて間違えたため、5分ほど待ってからお試しください。")
    q.append(now)
    tenant = store.authenticate(body.company, body.password)
    if tenant is None:
        raise HTTPException(401, "会社コードかパスワードが違います。")
    request.session.clear()
    request.session["company"] = tenant.id
    q.clear()
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


def current(request: Request) -> Tenant:
    t = store.get(request.session.get("company"))
    if t is None:
        raise HTTPException(401, "ログインしてください。")
    return t


def tax_rate(t: Tenant) -> Decimal:
    return t.tax_rate if t.tax_rate is not None else settings.default_tax_rate


def master_of(t: Tenant) -> PriceMaster:
    try:
        return PriceMaster.from_csv(t.path("price_master.csv"))
    except (OSError, MasterError) as e:
        raise HTTPException(500, f"単価表を読めません: {e}") from e


def reader_of(t: Tenant):
    return get_reader(settings, t.path("samples"), tuple(t.info.get("own_names", [])))


@app.get("/", include_in_schema=False)
def index(request: Request) -> FileResponse:
    page = "index.html" if store.get(request.session.get("company")) else "login.html"
    return FileResponse(STATIC / page, headers={"Cache-Control": "no-store"})


@app.get("/api/me")
def me(t: Tenant = Depends(current)) -> dict:
    samples = []
    idx = t.path("samples", "index.json")
    if idx.is_file():
        import json

        samples = [s for s in json.loads(idx.read_text(encoding="utf-8")) if t.path("samples", s["file"]).is_file()]
    return {
        "company": t.name,
        "mock": mock_reason(settings) is not None,
        "tax_rate": str(tax_rate(t)),
        "confidence_threshold": settings.confidence_threshold,
        "max_upload_mb": round(settings.max_upload_bytes / 1024 / 1024),
        "samples": samples,
        "master": [{"code": i.code, "name": i.name, "spec": i.spec, "unit": i.unit, "unit_price": str(i.unit_price), "category": i.category}
                   for i in master_of(t).items],
        "today": date.today().isoformat(),
        **_month_choices(date.today()),
    }


def _month_choices(today: date) -> dict:
    """画面の月の選択肢（請求は過去12か月、案内は今月から24か月）と、案内の時期の初期値。"""
    def label(y: int, m: int) -> dict:
        return {"value": f"{y:04d}-{m:02d}", "label": f"{y}年{m}月"}
    past = [label(*shift_month(today.year, today.month, -i)) for i in range(12)]
    future = [label(*shift_month(today.year, today.month, i)) for i in range(24)]
    start, end = window_from_phrase(None, today)
    return {"months_past": past, "months_future": future, "notice_default": {"start_month": start.isoformat()[:7], "end_month": end.isoformat()[:7]}}


@app.get("/api/samples/{name}", include_in_schema=False)
def sample(name: str, t: Tenant = Depends(current)) -> FileResponse:
    if name not in {s["file"] for s in me(t)["samples"]}:
        raise HTTPException(404, "見本が見つかりません。")
    return FileResponse(t.path("samples", name), filename=name)


async def _read_upload(file: Optional[UploadFile]) -> tuple[str, Optional[bytes]]:
    if file is None:
        return "", None
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(400, f"ファイルが大きすぎます（{round(settings.max_upload_bytes / 1024 / 1024)}MBまで）。")
    return Path(file.filename or "").name, data


# ---------------------------------------------------------------------------
# 頼みごと → 仕事
# ---------------------------------------------------------------------------
@app.post("/api/request")
async def request_job(text: Optional[str] = Form(None), file: Optional[UploadFile] = File(None), t: Tenant = Depends(current)) -> dict:
    today = date.today()
    if file is not None:  # ファイルが付いていれば、注文から見積書を作る
        return {"job": "estimate", "with_file": True}
    if not text or not text.strip():
        raise HTTPException(400, "頼みたいことを書いてください。")
    if len(text) > 500:
        raise HTTPException(400, "500文字までで書いてください。")
    try:
        route = reader_of(t).route(text)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    if route.job is None:
        return {"job": None}
    out: dict = {"job": route.job}
    if route.job == "invoices":
        out["month"] = month_from_phrase(route.period_phrase, today) or f"{today.year:04d}-{today.month:02d}"
    elif route.job == "notices":
        start, end = window_from_phrase(route.period_phrase, today)
        out["start_month"], out["end_month"] = start.isoformat()[:7], end.isoformat()[:7]
    return out


# ---------------------------------------------------------------------------
# 仕事①：見積書
# ---------------------------------------------------------------------------
def _estimate_calc(req: EstimateRequest, t: Tenant):
    tmap = estimate.load_map(t.path("templates", "estimate.map.json"))
    return estimate.calculate_estimate(req, master_of(t), tax_rate=tax_rate(t), confidence_threshold=settings.confidence_threshold, max_lines=tmap.rows)


@app.post("/api/estimate/read")
async def estimate_read(file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None), t: Tenant = Depends(current)) -> dict:
    filename, data = await _read_upload(file)
    if data is None and not (text and text.strip()):
        raise HTTPException(400, "注文のファイルか文章を入れてください。")
    try:
        doc = load_input(filename, data, text)
        extraction = reader_of(t).extract_order(doc)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e
    try:
        req = EstimateRequest(header=estimate.header_from_extraction(extraction), lines=estimate.lines_from_extraction(extraction, master_of(t)))
    except ValidationError as e:
        raise HTTPException(400, "読み取り結果をうまく並べられませんでした。") from e
    return {
        "filename": doc.filename, "kind": doc.kind, "text": doc.text if doc.kind == "text" else None,
        "notes": extraction.unreadable_notes, "request": req.model_dump(mode="json"),
        "result": _estimate_calc(req, t).model_dump(mode="json"),
    }


@app.post("/api/estimate/check")
def estimate_check(req: EstimateRequest, t: Tenant = Depends(current)) -> dict:
    return _estimate_calc(req, t).model_dump(mode="json")


def _download(name: str, content: bytes, media: str, total: Optional[Decimal] = None) -> Response:
    headers = {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}
    if total is not None:
        headers["X-Total"] = str(total)
    return Response(content, media_type=media, headers=headers)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@app.post("/api/estimate/finish")
def estimate_finish(req: EstimateRequest, t: Tenant = Depends(current)) -> Response:
    result = _estimate_calc(req, t)
    now = datetime.now()
    try:
        name, content = estimate.export(result, req.header, t.public_info(), t.path("templates", "estimate.xlsx"),
                                        estimate.load_map(t.path("templates", "estimate.map.json")), now.date(), now.strftime("Q%Y%m%d-%H%M%S"))
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    return _download(name, content, XLSX, result.total)


# ---------------------------------------------------------------------------
# 仕事②：請求書をまとめて
# ---------------------------------------------------------------------------
def _invoice_batch(req: InvoiceRequest, t: Tenant):
    try:
        tmap = invoices.load_map(t.path("templates", "invoice.map.json"))
    except ExportError as e:
        raise HTTPException(500, str(e)) from e
    return invoices.build(req, invoices.load_customers(t.path("customers.csv")), invoices.load_deliveries(t.path("deliveries.csv")),
                          master_of(t), tax_rate(t), tmap.rows), tmap


@app.post("/api/invoices/check")
def invoices_check(req: InvoiceRequest, t: Tenant = Depends(current)) -> dict:
    return _invoice_batch(req, t)[0].model_dump(mode="json")


@app.post("/api/invoices/finish")
def invoices_finish(req: InvoiceRequest, t: Tenant = Depends(current)) -> Response:
    batch, tmap = _invoice_batch(req, t)
    try:
        name, content, _ = invoices.export(batch, t.path("templates", "invoice.xlsx"), tmap)
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    return _download(name, content, "application/zip", batch.grand_total)


# ---------------------------------------------------------------------------
# 仕事③：お客さんへの案内をまとめて
# ---------------------------------------------------------------------------
def _notice_batch(req: NoticeRequest, t: Tenant):
    reader = reader_of(t)

    def drafter(category: str, title: str):
        try:
            return reader.draft_letter(category, title)
        except ExtractionError as e:
            return None, str(e)

    try:
        rules = notices.load_rules(t.path("notice_rules.csv"))
        return notices.build(req, notices.load_records(t.path("installs.csv")), invoices.load_customers(t.path("customers.csv")), rules, drafter)
    except ValidationError:
        raise
    except ValueError as e:  # 案内の決まりの書き方・期間の指定の誤り
        raise HTTPException(400, str(e)) from e


@app.post("/api/notices/check")
def notices_check(req: NoticeRequest, t: Tenant = Depends(current)) -> dict:
    batch, notes = _notice_batch(req, t)
    return {**batch.model_dump(mode="json"), "notes": notes}


@app.post("/api/notices/finish")
def notices_finish(req: NoticeRequest, t: Tenant = Depends(current)) -> Response:
    batch, _ = _notice_batch(req, t)
    try:
        name, content, _ = notices.export(batch, t.public_info(), date.today())
    except ExportError as e:
        return JSONResponse({"detail": str(e)}, status_code=422)
    return _download(name, content, "application/zip")


@app.exception_handler(TenantError)
def tenant_error(_: Request, e: TenantError):
    return JSONResponse({"detail": str(e)}, status_code=400)
