"""見積書の書式（data/template_estimate.xlsx）と、値を入れるセルの対応表（data/template_map.json）を作る。

この書式は「会社が今使っている見積書」の見本（架空の会社）。実際に使うときは、自社の見積書の .xlsx を
data/template_estimate.xlsx に置き、data/template_map.json のセル番地をその書式に合わせて書き換える。
ツールは書式の体裁（罫線・列幅・印刷設定・会社名など）には触らず、対応表にあるセルだけに値と数式を入れる。

    python scripts/make_template.py
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins

BASE = Path(__file__).resolve().parents[1]
OUT_XLSX = BASE / "data" / "template_estimate.xlsx"
OUT_MAP = BASE / "data" / "template_map.json"

FONT = "游ゴシック"
FIRST_ROW = 16
ROWS = 15
LAST_ROW = FIRST_ROW + ROWS - 1  # 30

thin = Side(style="thin", color="808080")
hair = Side(style="hair", color="A6A6A6")
medium = Side(style="medium", color="000000")


def f(size=10, bold=False):
    return Font(name=FONT, size=size, bold=bold)


def build() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "見積書"

    widths = {"A": 9, "B": 27, "C": 17, "D": 8, "E": 6, "F": 11, "G": 13}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w

    for r in range(1, 41):
        ws.row_dimensions[r].height = 18
        for c in "ABCDEFG":
            ws[f"{c}{r}"].font = f()

    # 表題
    ws.merge_cells("A1:G1")
    ws["A1"] = "御見積書"
    ws["A1"].font = f(18, True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34

    # 右上：番号・日付
    for r, label in ((2, "見積番号"), (3, "発行日")):
        ws.merge_cells(f"D{r}:E{r}")
        ws[f"D{r}"] = label
        ws[f"D{r}"].font = f(9)
        ws[f"D{r}"].alignment = Alignment(horizontal="right")
        ws.merge_cells(f"F{r}:G{r}")
        ws[f"F{r}"].alignment = Alignment(horizontal="right")
    ws["F3"].number_format = "yyyy年m月d日"

    # 宛先
    ws.merge_cells("A4:C4")
    ws["A4"].font = f(14, True)
    ws["A4"].border = Border(bottom=thin)
    for c in "BC":
        ws[f"{c}4"].border = Border(bottom=thin)
    ws.row_dimensions[4].height = 26
    ws.merge_cells("A5:C5")

    # 自社（架空）
    company = [
        ("D5", "株式会社サンプル設備工業", True),
        ("D6", "〒990-0000 山形県山形市本町1-2-3", False),
        ("D7", "TEL 023-000-0000", False),
        ("D8", "FAX 023-000-0001", False),
    ]
    for cell, text, bold in company:
        ws.merge_cells(f"{cell}:G{cell[1:]}")
        ws[cell] = text
        ws[cell].font = f(11 if bold else 9, bold)

    ws["A7"] = "下記のとおりお見積り申し上げます。"
    ws["A7"].font = f(9)

    labels = [(9, "件名"), (10, "納期"), (11, "納入場所"), (12, "有効期限")]
    for r, label in labels:
        ws[f"A{r}"] = label
        ws[f"A{r}"].font = f(9)
        ws.merge_cells(f"B{r}:D{r}")
        ws[f"B{r}"].alignment = Alignment(shrink_to_fit=True)
    ws["B12"] = "発行日より30日"

    # 見積金額
    ws.merge_cells("A14:B14")
    ws["A14"] = "御見積金額（税込）"
    ws["A14"].font = f(12, True)
    ws["A14"].alignment = Alignment(vertical="center")
    ws.merge_cells("C14:D14")
    ws["C14"].font = f(16, True)
    ws["C14"].number_format = '"¥"#,##0"-"'
    ws["C14"].alignment = Alignment(horizontal="right", vertical="center")
    for c in "ABCD":
        ws[f"{c}14"].border = Border(bottom=medium)
    ws.row_dimensions[14].height = 30

    # 明細の見出し
    head = ["No", "品名", "規格", "数量", "単位", "単価", "金額"]
    fill = PatternFill("solid", fgColor="EDEDED")
    for i, text in enumerate(head):
        c = ws.cell(row=FIRST_ROW - 1, column=i + 1, value=text)
        c.font = f(9, True)
        c.fill = fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = Border(top=thin, bottom=thin)
    ws.row_dimensions[FIRST_ROW - 1].height = 20

    # 明細の行（行の下に細い線だけ）
    for r in range(FIRST_ROW, LAST_ROW + 1):
        ws.row_dimensions[r].height = 20
        for col in "ABCDEFG":
            cell = ws[f"{col}{r}"]
            cell.border = Border(bottom=hair if r < LAST_ROW else thin)
            cell.alignment = Alignment(vertical="center", shrink_to_fit=col in "BC")
        ws[f"A{r}"].alignment = Alignment(horizontal="center", vertical="center")
        ws[f"D{r}"].number_format = "#,##0.###;-#,##0.###;"
        ws[f"E{r}"].alignment = Alignment(horizontal="center", vertical="center")
        ws[f"F{r}"].number_format = "#,##0.##;-#,##0.##;"
        ws[f"G{r}"].number_format = "#,##0;-#,##0;"

    # 合計欄
    tot = LAST_ROW + 1  # 31
    rows = [(tot, "小計"), (tot + 1, "消費税"), (tot + 2, "合計")]
    for r, label in rows:
        ws[f"E{r}"] = label
        ws[f"E{r}"].alignment = Alignment(horizontal="center", vertical="center")
        ws[f"G{r}"].number_format = "#,##0"
        ws[f"G{r}"].alignment = Alignment(horizontal="right", vertical="center")
        for col in "EFG":
            ws[f"{col}{r}"].border = Border(bottom=thin)
        ws.row_dimensions[r].height = 20
    ws.merge_cells(f"E{tot}:F{tot}")
    ws.merge_cells(f"E{tot + 2}:F{tot + 2}")
    ws[f"F{tot + 1}"].number_format = "0%"
    ws[f"F{tot + 1}"].alignment = Alignment(horizontal="center", vertical="center")
    ws[f"E{tot + 2}"].font = f(10, True)
    ws[f"G{tot + 2}"].font = f(11, True)
    for col in "EFG":
        ws[f"{col}{tot + 2}"].border = Border(bottom=medium)

    # 備考
    rem = tot + 4  # 35
    ws[f"A{rem}"] = "備考"
    ws[f"A{rem}"].font = f(9, True)
    ws.merge_cells(f"A{rem + 1}:G{rem + 4}")
    ws[f"A{rem + 1}"].alignment = Alignment(wrap_text=True, vertical="top", indent=1)
    ws[f"A{rem + 1}"].font = f(9)
    for r in range(rem + 1, rem + 5):
        for col in "ABCDEFG":
            left = thin if col == "A" else None
            right = thin if col == "G" else None
            top = thin if r == rem + 1 else None
            bottom = thin if r == rem + 4 else None
            ws[f"{col}{r}"].border = Border(left=left, right=right, top=top, bottom=bottom)

    # 印刷：A4縦・1ページに収める
    ws.print_area = f"A1:G{rem + 4}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.6, right=0.5, top=0.6, bottom=0.5, header=0.3, footer=0.3)
    ws.print_options.horizontalCentered = True
    ws.sheet_view.showGridLines = False

    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)

    mapping = {
        "sheet": "見積書",
        "fields": {
            "estimate_no": {"cell": "F2"},
            "issue_date": {"cell": "F3"},
            "customer_name": {"cell": "A4", "suffix": " 御中"},
            "contact_person": {"cell": "A5", "prefix": "ご担当：", "suffix": " 様"},
            "subject": {"cell": "B9"},
            "delivery_date": {"cell": "B10"},
            "delivery_place": {"cell": "B11"},
            "remarks": {"cell": f"A{rem + 1}"},
        },
        "lines": {
            "first_row": FIRST_ROW,
            "rows": ROWS,
            "columns": {"no": "A", "name": "B", "spec": "C", "quantity": "D", "unit": "E", "unit_price": "F", "amount": "G"},
        },
        "totals": {
            "subtotal": f"G{tot}",
            "tax_rate": f"F{tot + 1}",
            "tax": f"G{tot + 1}",
            "total": f"G{tot + 2}",
            "headline_total": "C14",
        },
    }
    OUT_MAP.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT_XLSX.relative_to(BASE)} and {OUT_MAP.relative_to(BASE)}")


if __name__ == "__main__":
    build()
