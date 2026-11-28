"""入口。画面（static/index.html）と、読み取り・計算・Excel出力の窓口。

    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .ai_extractor import ExtractionError, get_extractor, load_input, mock_reason
from .calculator import MasterError, PriceMaster, calculate_estimate, header_from_extraction, lines_from_extraction
from .config import load_settings
from .excel_exporter import ExportError, TemplateMap, export_estimate, safe_filename
from .schemas import EstimateRequest

log = logging.getLogger("estimate")
logging.basicConfig(level=logging.INFO)

STATIC_DIR = Path(__file__).resolve().parent / "static"

settings = load_settings()
app = FastAPI(title="見積書づくり", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class _MasterCache:
    """単価表は、ファイルが変わったら読み直す（サーバーを止めずに単価を更新できる）。"""

    def __init__(self, path: Path):
        self.path = path
        self._mtime: Optional[float] = None
        self._master: Optional[PriceMaster] = None

    def get(self) -> PriceMaster:
        try:
            mtime = self.path.stat().st_mtime
        except OSError as e:
            raise HTTPException(500, "単価表（price_master.csv）が見つかりません。") from e
        if self._master is None or mtime != self._mtime:
            try:
                self._master = PriceMaster.from_csv(self.path)
            except MasterError as e:
                raise HTTPException(500, f"単価表を読めません: {e}") from e
            self._mtime = mtime
        return self._master


masters = _MasterCache(settings.master_path)


def _template_map() -> TemplateMap:
    try:
        return TemplateMap.load(settings.template_map_path)
    except ExportError as e:
        raise HTTPException(500, str(e)) from e


def _calculate(req: EstimateRequest):
    return calculate_estimate(
        req,
        masters.get(),
        tax_rate=settings.tax_rate,
        confidence_threshold=settings.confidence_threshold,
        max_lines=_template_map().rows,
    )


def _samples() -> list[dict]:
    index = settings.samples_dir / "index.json"
    if not index.is_file():
        return []
    items = json.loads(index.read_text(encoding="utf-8"))
    return [s for s in items if (settings.samples_dir / s["file"]).is_file()]


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/config")
def config() -> dict:
    reason = mock_reason(settings)
    master = masters.get()
    return {
        "mock": reason is not None,
        "mock_reason": reason,
        "confidence_threshold": settings.confidence_threshold,
        "tax_rate": str(settings.tax_rate),
        "max_lines": _template_map().rows,
        "max_upload_mb": round(settings.max_upload_bytes / 1024 / 1024),
        "samples": _samples(),
        "master": [
            {"code": i.code, "name": i.name, "spec": i.spec, "unit": i.unit, "unit_price": str(i.unit_price), "category": i.category}
            for i in master.items
        ],
    }


@app.get("/api/samples/{name}", include_in_schema=False)
def sample(name: str) -> FileResponse:
    files = {s["file"] for s in _samples()}
    if name not in files:
        raise HTTPException(404, "見本が見つかりません。")
    return FileResponse(settings.samples_dir / name, filename=name)


@app.post("/api/extract")
async def extract(file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None)) -> dict:
    data: Optional[bytes] = None
    filename = ""
    if file is not None:
        filename = Path(file.filename or "").name
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(400, f"ファイルが大きすぎます（{round(settings.max_upload_bytes / 1024 / 1024)}MBまで）。")
    elif not text:
        raise HTTPException(400, "ファイルか、メールの文章を入れてください。")

    try:
        doc = load_input(filename, data, text)
        extractor, mock_reason = get_extractor(settings)
        extraction = extractor.extract(doc)
    except ExtractionError as e:
        raise HTTPException(400, str(e)) from e

    master = masters.get()
    try:
        req = EstimateRequest(header=header_from_extraction(extraction), lines=lines_from_extraction(extraction, master))
    except ValidationError as e:  # finalize で長さなどは整えているが、念のため 500 にしない
        log.warning("extraction did not fit the form: %s", e)
        raise HTTPException(400, "読み取り結果をうまく画面に並べられませんでした。手で入力するか、もう一度お試しください。") from e
    result = _calculate(req)
    return {
        "mock": mock_reason is not None,
        "mock_reason": mock_reason,
        "filename": doc.filename,
        "kind": doc.kind,
        "text": doc.text if doc.kind == "text" else None,
        "unreadable_notes": extraction.unreadable_notes,
        "request": req.model_dump(mode="json"),
        "result": result.model_dump(mode="json"),
    }


@app.post("/api/calculate")
def calculate(req: EstimateRequest) -> dict:
    return _calculate(req).model_dump(mode="json")


@app.post("/api/export")
def export(req: EstimateRequest) -> Response:
    result = _calculate(req)
    now = datetime.now()
    try:
        content = export_estimate(
            result,
            req.header,
            settings.template_path,
            _template_map(),
            issue_date=now.date(),
            estimate_no=now.strftime("Q%Y%m%d-%H%M%S"),
        )
    except ExportError as e:
        return JSONResponse({"detail": str(e), "result": result.model_dump(mode="json")}, status_code=422)
    name = safe_filename(req.header.customer_name, now.date())
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=\"estimate.xlsx\"; filename*=UTF-8''{quote(name)}",
            "X-Total": str(result.total),
        },
    )
