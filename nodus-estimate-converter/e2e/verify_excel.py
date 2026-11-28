"""E2E で保存した見積書 Excel を確かめる。

1. LibreOffice で計算し直したコピーを作り、数式の結果を読む
   - エラー値（#VALUE! など）が無いこと
   - 小計・消費税・合計が、サーバー（calculator.py の Decimal 計算）の値と1円単位で一致すること
2. PDF にして A4 縦 1 ページに収まっていることを確かめ、画像（PNG）にする

    python e2e/verify_excel.py e2e/output/excel/expected.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from app.excel_exporter import TemplateMap  # noqa: E402

ERRORS = ("#VALUE!", "#DIV/0!", "#REF!", "#NAME?", "#NULL!", "#NUM!", "#N/A")


def soffice(args: list[str], cwd: Path) -> None:
    env = dict(os.environ, FONTCONFIG_FILE=str(HERE / "fonts.conf"))
    subprocess.run(["soffice", "--headless", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=120)


def main(expected_path: str) -> int:
    expected = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    tmap = TemplateMap.load(BASE / "data" / "template_map.json")
    ok = True
    report = []
    for item in expected:
        xlsx = Path(item["file"])
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            shutil.copy(xlsx, td / "in.xlsx")
            (td / "calc").mkdir()
            soffice(["--convert-to", "xlsx", "--outdir", "calc", "in.xlsx"], td)
            wb = load_workbook(td / "calc" / "in.xlsx", data_only=True)
            ws = wb[tmap.sheet]
            errors = [c.coordinate for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value in ERRORS]
            got = {k: ws[tmap.totals[k]].value for k in ("subtotal", "tax", "total")}
            headline = ws[tmap.headline_total].value if tmap.headline_total else None
            want = {k: Decimal(item[k]) for k in ("subtotal", "tax", "total")}
            match = all(got[k] is not None and Decimal(str(got[k])) == want[k] for k in want) and (
                headline is None or Decimal(str(headline)) == want["total"]
            )
            # 行ごとの金額もサーバーの値と比べる
            col = tmap.columns["amount"]
            line_amounts = [ws[f"{col}{tmap.first_row + i}"].value for i in range(len(item["amounts"]))]
            lines_match = all(Decimal(str(g)) == Decimal(w) for g, w in zip(line_amounts, item["amounts"]))

            soffice(["--convert-to", "pdf", "--outdir", ".", "in.xlsx"], td)
            pdf_out = xlsx.with_suffix(".pdf")
            shutil.copy(td / "in.pdf", pdf_out)
        pages = int(
            next(l.split()[-1] for l in subprocess.run(["pdfinfo", str(pdf_out)], capture_output=True, text=True).stdout.splitlines() if l.startswith("Pages:"))
        )
        size = next(l for l in subprocess.run(["pdfinfo", str(pdf_out)], capture_output=True, text=True).stdout.splitlines() if l.startswith("Page size:"))
        subprocess.run(["pdftoppm", "-r", "110", "-png", "-singlefile", str(pdf_out), str(xlsx.with_suffix(""))], check=True)
        passed = not errors and match and lines_match and pages == 1 and "(A4)" in size
        ok &= passed
        report.append(
            {
                "file": xlsx.name,
                "pass": passed,
                "formula_errors": errors,
                "excel_totals": {k: str(v) for k, v in got.items()},
                "server_totals": {k: str(v) for k, v in want.items()},
                "line_amounts_match": lines_match,
                "pages": pages,
                "page_size": size.split(":", 1)[1].strip(),
                "image": xlsx.with_suffix(".png").name,
            }
        )
    out = Path(expected_path).with_name("verify_report.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
