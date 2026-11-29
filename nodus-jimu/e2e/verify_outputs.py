"""E2E で保存したファイルを確かめ、PDF・画像にする。

- 請求書・見積書（Excel）：LibreOffice で計算し直したコピーを読み、数式エラーが無いこと、
  小計・消費税・合計がサーバーの Decimal 計算と1円単位で一致すること、A4縦1ページに収まることを見る。
- 請求一覧：合計の行が、請求書ごとの合計を足したものと一致すること。
- 案内状（Word）：送る相手の数だけページがあること。
- 求人原稿（Word）：A4・1ページに収まること。

    python e2e/verify_outputs.py e2e/output/files/expected.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from app.jobs import estimate, invoices  # noqa: E402

TEMPLATES = BASE / "data" / "companies" / "sample-setsubi" / "templates"
ERRORS = ("#VALUE!", "#DIV/0!", "#REF!", "#NAME?", "#NULL!", "#NUM!", "#N/A")


def soffice(args: list[str], cwd: Path) -> None:
    env = dict(os.environ, FONTCONFIG_FILE=str(HERE / "fonts.conf"))
    subprocess.run(["soffice", "--headless", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=180)


def pdf_info(pdf: Path) -> tuple[int, str]:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout.splitlines()
    pages = int(next(l.split()[-1] for l in out if l.startswith("Pages:")))
    size = next(l.split(":", 1)[1].strip() for l in out if l.startswith("Page size:"))
    return pages, size


def recalc(xlsx: Path, work: Path):
    shutil.copy(xlsx, work / "in.xlsx")
    (work / "calc").mkdir(exist_ok=True)
    soffice(["--convert-to", "xlsx", "--outdir", "calc", "in.xlsx"], work)
    return load_workbook(work / "calc" / "in.xlsx", data_only=True)


def to_pdf_png(src: Path, out_stem: Path, work: Path) -> tuple[int, str]:
    shutil.copy(src, work / f"doc{src.suffix}")
    soffice(["--convert-to", "pdf", "--outdir", ".", f"doc{src.suffix}"], work)
    pdf = out_stem.with_suffix(".pdf")
    shutil.copy(work / "doc.pdf", pdf)
    subprocess.run(["pdftoppm", "-r", "90", "-png", "-f", "1", "-l", "1", "-singlefile", str(pdf), str(out_stem)], check=True)
    return pdf_info(pdf)


def errors_in(ws) -> list[str]:
    return [c.coordinate for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value in ERRORS]


def check_sheet(xlsx: Path, tmap, want: dict, out_stem: Path, report: list) -> bool:
    with tempfile.TemporaryDirectory() as td:
        ws = recalc(xlsx, Path(td))[tmap.sheet]
        got = {k: ws[tmap.totals[k]].value for k in ("subtotal", "tax", "total")}
        errs = errors_in(ws)
        amounts = [ws[f"{tmap.columns['amount']}{tmap.first_row + i}"].value for i in range(len(want["amounts"]))]
    with tempfile.TemporaryDirectory() as td:
        pages, size = to_pdf_png(xlsx, out_stem, Path(td))
    match = all(got[k] is not None and Decimal(str(got[k])) == Decimal(str(want[k])) for k in ("subtotal", "tax", "total"))
    lines_ok = all(a is not None and Decimal(str(a)) == Decimal(str(w)) for a, w in zip(amounts, want["amounts"]))
    ok = not errs and match and lines_ok and pages == 1 and "A4" in size
    report.append({"file": xlsx.name, "pass": ok, "errors": errs, "excel": {k: str(v) for k, v in got.items()},
                   "server": {k: str(want[k]) for k in ("subtotal", "tax", "total")}, "line_amounts_match": lines_ok, "pages": pages, "size": size,
                   "image": out_stem.with_suffix(".png").name})
    return ok


def main(expected_path: str) -> int:
    items = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    out = Path(expected_path).parent
    report: list = []
    ok = True
    for it in items:
        f = Path(it["file"])
        if it["job"] == "estimate":
            r = it["check"]
            ok &= check_sheet(f, estimate.load_map(TEMPLATES / "estimate.map.json"),
                              {"subtotal": r["subtotal"], "tax": r["tax"], "total": r["total"], "amounts": [l["amount"] for l in r["lines"]]},
                              f.with_suffix(""), report)
        elif it["job"] == "invoices":
            b = it["check"]
            folder = f.with_suffix("")
            folder.mkdir(exist_ok=True)
            zipfile.ZipFile(f).extractall(folder)
            tmap = invoices.load_map(TEMPLATES / "invoice.map.json")
            billable = [i for i in b["invoices"] if any(not l["excluded"] for l in i["lines"])]
            for inv in billable:
                xlsx = next(p for p in folder.glob("請求書_*.xlsx") if inv["customer_name"] in p.name)
                lines = [l for l in inv["lines"] if not l["excluded"]]
                ok &= check_sheet(xlsx, tmap, {"subtotal": inv["subtotal"], "tax": inv["tax"], "total": inv["total"], "amounts": [l["amount"] for l in lines]},
                                  xlsx.with_suffix(""), report)
            lst = next(folder.glob("請求一覧_*.xlsx"))
            with tempfile.TemporaryDirectory() as td:
                ws = recalc(lst, Path(td))["請求一覧"]
                last = ws.max_row
                total = ws[f"G{last}"].value
                errs = errors_in(ws)
            with tempfile.TemporaryDirectory() as td:
                pages, size = to_pdf_png(lst, lst.with_suffix(""), Path(td))
            good = not errs and Decimal(str(total)) == Decimal(b["grand_total"]) and pages == 1
            ok &= good
            report.append({"file": lst.name, "pass": good, "errors": errs, "excel_total": str(total), "server_total": b["grand_total"], "pages": pages, "size": size})
        elif it["job"] == "notices":
            b = it["check"]
            folder = f.with_suffix("")
            folder.mkdir(exist_ok=True)
            zipfile.ZipFile(f).extractall(folder)
            docx = next(folder.glob("案内状_*.docx"))
            n = sum(1 for t in b["targets"] if not t["excluded"])
            with tempfile.TemporaryDirectory() as td:
                pages, size = to_pdf_png(docx, docx.with_suffix(""), Path(td))
            lst = next(folder.glob("送付リスト_*.xlsx"))
            rows = load_workbook(lst)["送付リスト"].max_row - 1
            with tempfile.TemporaryDirectory() as td:
                to_pdf_png(lst, lst.with_suffix(""), Path(td))
            good = pages == n and rows == n and "A4" in size
            ok &= good
            report.append({"file": docx.name, "pass": good, "letters": n, "pages": pages, "list_rows": rows, "size": size})
        elif it["job"] == "job-post":
            with tempfile.TemporaryDirectory() as td:
                pages, size = to_pdf_png(f, f.with_suffix(""), Path(td))
            good = pages == 1 and "A4" in size
            ok &= good
            report.append({"file": f.name, "pass": good, "pages": pages, "size": size})
    (out / "verify_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{k: r[k] for k in ("file", "pass")} for r in report], ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
