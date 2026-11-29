"""試用版（claude.ai のページ）を組み立てる。

    python trial/build.py

- trial/data.json：見本の会社（data/companies/sample-setsubi）の台帳・資料・書式を1つにまとめる。
- trial/dist/index.html：画面（web/）に、試用版のつなぎ（api-trial.js）と計算の決まり（logic.js・export.js）をつなぐ。
公開するときは dist/index.html を画面にし、web/app.js・trial/*.js・trial/data.json・見本のFAX画像を並べる（README）。
"""
from __future__ import annotations

import base64
import csv
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app.core.knowledge import KnowledgeBase  # noqa: E402

CO = BASE / "data" / "companies" / "sample-setsubi"
HERE = BASE / "trial"
DEMO_TODAY = "2026-11-29"  # 見本の台帳に合わせた日付（納品の記録が 2026年11月 のため）
PRODUCT = "Nodus AI"


def rows(name: str) -> list[dict]:
    with (CO / name).open(encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "") for k, v in r.items()} for r in csv.DictReader(f)]


def data() -> dict:
    company = json.loads((CO / "company.json").read_text(encoding="utf-8"))
    sections = KnowledgeBase(CO / "knowledge").sections()
    return {
        "demo_today": DEMO_TODAY,
        "company": {k: company[k] for k in ("name", "address", "tel", "registration_no", "bank") if k in company},
        "own_names": company.get("own_names", []),
        "tax_rate": "0.10",
        "confidence_threshold": 0.8,
        "master": rows("price_master.csv"),
        "customers": rows("customers.csv"),
        "deliveries": rows("deliveries.csv"),
        "installs": rows("installs.csv"),
        "rules": rows("notice_rules.csv"),
        "knowledge": [{"doc_id": s.doc_id, "section_id": s.section_id, "title": s.title, "heading": s.heading, "text": s.text} for s in sections],
        "samples": {
            "mail_01": (CO / "samples" / "mail_01_construction.txt").read_text(encoding="utf-8"),
            "mail_02": (CO / "samples" / "mail_02_manufacturing.txt").read_text(encoding="utf-8"),
        },
        "maps": {k: json.loads((CO / "templates" / f"{k}.map.json").read_text(encoding="utf-8")) for k in ("estimate", "invoice")},
        "templates": {k: base64.b64encode((CO / "templates" / f"{k}.xlsx").read_bytes()).decode() for k in ("estimate", "invoice")},
    }


SCRIPTS = """<script src="https://cdnjs.cloudflare.com/ajax/libs/exceljs/4.4.0/exceljs.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/jszip/3.10.1/jszip.min.js"></script>
<script src="logic.js"></script>
<script src="export.js"></script>
<script src="api-trial.js"></script>
<script src="app.js"></script>"""
HEAD = """<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=BIZ+UDPGothic:wght@400;700&display=swap" rel="stylesheet">"""


def page() -> str:
    html = (BASE / "web" / "index.html").read_text(encoding="utf-8")
    css = (BASE / "web" / "app.css").read_text(encoding="utf-8")
    return (html.replace("<!--HEAD-->", HEAD).replace("<!--CSS-->", f"<style>\n{css}</style>")
            .replace("<!--SCRIPTS-->", SCRIPTS).replace("{{PRODUCT}}", PRODUCT))


if __name__ == "__main__":
    (HERE / "data.json").write_text(json.dumps(data(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (HERE / "dist").mkdir(exist_ok=True)
    (HERE / "dist" / "index.html").write_text(page(), encoding="utf-8")
    print("wrote trial/data.json, trial/dist/index.html")
