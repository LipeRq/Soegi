"""見本の会社2社（すべて架空）のデータと書式を作る。

    python scripts/make_demo_data.py

data/companies/<会社コード>/ に、会社の情報（ログイン用のパスワードは見本用）、単価表、取引先、納品の記録、
設置・契約の記録、案内の決まり、見積書・請求書の書式と対応表、見積の見本を置く。
わざと直してほしい行（台帳に無い取引先、単価の無い品、住所の無いお客さん、日付の無い記録など）を混ぜてある。
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app.core.knowledge import KnowledgeBase  # noqa: E402

OUT = BASE / "data" / "companies"
ASSETS = BASE / "scripts" / "assets"  # 見本の注文（メール・FAX・PDF）と、その見本の読み取り結果
FONT = "游ゴシック"
thin = Side(style="thin", color="808080")
hair = Side(style="hair", color="A6A6A6")
medium = Side(style="medium", color="000000")


def f(size=10, bold=False):
    return Font(name=FONT, size=size, bold=bold)


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(header)
        w.writerows(rows)


def _page(ws, last_row: int) -> None:
    ws.print_area = f"A1:G{last_row}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.page_margins = PageMargins(left=0.6, right=0.5, top=0.6, bottom=0.5, header=0.3, footer=0.3)
    ws.print_options.horizontalCentered = True
    ws.sheet_view.showGridLines = False


def _company_block(ws, top: int, company: dict) -> None:
    lines = [(company["name"], True), (company["address"], False), (f"TEL {company['tel']}", False), (f"登録番号 {company['registration_no']}", False)]
    for i, (text, bold) in enumerate(lines):
        r = top + i
        ws.merge_cells(f"D{r}:G{r}")
        ws[f"D{r}"] = text
        ws[f"D{r}"].font = f(11 if bold else 9, bold)


def _table(ws, first: int, rows: int, head: list[str], formats: dict[str, str], center: str = "AE") -> None:
    fill = PatternFill("solid", fgColor="EDEDED")
    for i, text in enumerate(head):
        c = ws.cell(row=first - 1, column=i + 1, value=text)
        c.font = f(9, True)
        c.fill = fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = Border(top=thin, bottom=thin)
    last = first + rows - 1
    for r in range(first, last + 1):
        ws.row_dimensions[r].height = 18
        for col in "ABCDEFG":
            c = ws[f"{col}{r}"]
            c.font = f(9)
            c.border = Border(bottom=hair if r < last else thin)
            c.alignment = Alignment(vertical="center", horizontal="center" if col in center else None, shrink_to_fit=col in "BC")
        for col, fmt in formats.items():
            ws[f"{col}{r}"].number_format = fmt


def _totals(ws, top: int) -> dict:
    rows = [(top, "小計"), (top + 1, "消費税"), (top + 2, "合計")]
    for r, label in rows:
        ws[f"E{r}"] = label
        ws[f"E{r}"].font = f(9, r == top + 2)
        ws[f"E{r}"].alignment = Alignment(horizontal="center")
        ws[f"G{r}"].number_format = "#,##0"
        ws[f"G{r}"].font = f(10, r == top + 2)
        for col in "EFG":
            ws[f"{col}{r}"].border = Border(bottom=medium if r == top + 2 else thin)
    ws.merge_cells(f"E{top}:F{top}")
    ws.merge_cells(f"E{top + 2}:F{top + 2}")
    ws[f"F{top + 1}"].number_format = "0%"
    ws[f"F{top + 1}"].alignment = Alignment(horizontal="center")
    ws[f"F{top + 1}"].font = f(9)
    return {"subtotal": f"G{top}", "tax_rate": f"F{top + 1}", "tax": f"G{top + 1}", "total": f"G{top + 2}"}


def make_estimate_template(d: Path, company: dict) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "見積書"
    for col, w in {"A": 9, "B": 27, "C": 17, "D": 8, "E": 6, "F": 11, "G": 13}.items():
        ws.column_dimensions[col].width = w
    for r in range(1, 41):
        ws.row_dimensions[r].height = 18
        for c in "ABCDEFG":
            ws[f"{c}{r}"].font = f()
    ws.merge_cells("A1:G1")
    ws["A1"] = "御見積書"
    ws["A1"].font = f(18, True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34
    for r, label in ((2, "見積番号"), (3, "発行日")):
        ws.merge_cells(f"D{r}:E{r}")
        ws[f"D{r}"] = label
        ws[f"D{r}"].font = f(9)
        ws[f"D{r}"].alignment = Alignment(horizontal="right")
        ws.merge_cells(f"F{r}:G{r}")
        ws[f"F{r}"].alignment = Alignment(horizontal="right")
    ws["F3"].number_format = "yyyy年m月d日"
    ws.merge_cells("A4:C4")
    ws["A4"].font = f(14, True)
    for c in "ABC":
        ws[f"{c}4"].border = Border(bottom=thin)
    ws.row_dimensions[4].height = 26
    ws.merge_cells("A5:C5")
    _company_block(ws, 5, company)
    ws["A7"] = "下記のとおりお見積り申し上げます。"
    ws["A7"].font = f(9)
    for r, label in [(9, "件名"), (10, "納期"), (11, "納入場所"), (12, "有効期限")]:
        ws[f"A{r}"] = label
        ws[f"A{r}"].font = f(9)
        ws.merge_cells(f"B{r}:D{r}")
        ws[f"B{r}"].alignment = Alignment(shrink_to_fit=True)
    ws["B12"] = "発行日より30日"
    ws.merge_cells("A14:B14")
    ws["A14"] = "御見積金額（税込）"
    ws["A14"].font = f(12, True)
    ws.merge_cells("C14:D14")
    ws["C14"].font = f(16, True)
    ws["C14"].number_format = '"¥"#,##0"-"'
    ws["C14"].alignment = Alignment(horizontal="right", vertical="center")
    for c in "ABCD":
        ws[f"{c}14"].border = Border(bottom=medium)
    ws.row_dimensions[14].height = 30
    _table(ws, 16, 15, ["No", "品名", "規格", "数量", "単位", "単価", "金額"],
           {"D": "#,##0.###;-#,##0.###;", "F": "#,##0.##;-#,##0.##;", "G": "#,##0;-#,##0;"})
    totals = _totals(ws, 31)
    ws["A35"] = "備考"
    ws["A35"].font = f(9, True)
    ws.merge_cells("A36:G39")
    ws["A36"].alignment = Alignment(wrap_text=True, vertical="top", indent=1)
    ws["A36"].font = f(9)
    for r in range(36, 40):
        for col in "ABCDEFG":
            ws[f"{col}{r}"].border = Border(left=thin if col == "A" else None, right=thin if col == "G" else None,
                                            top=thin if r == 36 else None, bottom=thin if r == 39 else None)
    _page(ws, 39)
    (d / "templates").mkdir(exist_ok=True)
    wb.save(d / "templates" / "estimate.xlsx")
    totals["headline_total"] = "C14"
    mapping = {
        "sheet": "見積書",
        "fields": {
            "estimate_no": {"cell": "F2"}, "issue_date": {"cell": "F3"},
            "customer_name": {"cell": "A4", "suffix": " 御中"}, "contact_person": {"cell": "A5", "prefix": "ご担当：", "suffix": " 様"},
            "subject": {"cell": "B9"}, "delivery_date": {"cell": "B10"}, "delivery_place": {"cell": "B11"}, "remarks": {"cell": "A36"},
        },
        "lines": {"first_row": 16, "rows": 15, "columns": {"no": "A", "name": "B", "spec": "C", "quantity": "D", "unit": "E", "unit_price": "F", "amount": "G"}},
        "totals": totals,
    }
    (d / "templates" / "estimate.map.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_invoice_template(d: Path, company: dict) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "請求書"
    for col, w in {"A": 10, "B": 11, "C": 33, "D": 8, "E": 6, "F": 11, "G": 13}.items():
        ws.column_dimensions[col].width = w
    for r in range(1, 46):
        ws.row_dimensions[r].height = 17
        for c in "ABCDEFG":
            ws[f"{c}{r}"].font = f()
    ws.merge_cells("A1:G1")
    ws["A1"] = "御請求書"
    ws["A1"].font = f(18, True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 34
    for r, label in ((2, "請求番号"), (3, "請求日")):
        ws.merge_cells(f"D{r}:E{r}")
        ws[f"D{r}"] = label
        ws[f"D{r}"].font = f(9)
        ws[f"D{r}"].alignment = Alignment(horizontal="right")
        ws.merge_cells(f"F{r}:G{r}")
        ws[f"F{r}"].alignment = Alignment(horizontal="right")
    ws["F3"].number_format = "yyyy年m月d日"
    ws.merge_cells("A4:C4")
    ws.merge_cells("A5:C5")
    ws.merge_cells("A6:C6")
    ws["A6"].font = f(13, True)
    for c in "ABC":
        ws[f"{c}6"].border = Border(bottom=thin)
    ws.row_dimensions[6].height = 24
    _company_block(ws, 5, company)
    for r, label in [(9, "請求期間"), (10, "支払条件"), (11, "振込先")]:
        ws[f"A{r}"] = label
        ws[f"A{r}"].font = f(9)
        ws.merge_cells(f"B{r}:G{r}")
    ws["B11"] = company["bank"]
    ws.merge_cells("A13:B13")
    ws["A13"] = "御請求金額（税込）"
    ws["A13"].font = f(12, True)
    ws["C13"].font = f(16, True)
    ws["C13"].number_format = '"¥"#,##0"-"'
    ws["C13"].alignment = Alignment(horizontal="right", vertical="center")
    for c in "ABC":
        ws[f"{c}13"].border = Border(bottom=medium)
    ws.row_dimensions[13].height = 30
    _table(ws, 16, 22, ["日付", "伝票番号", "品名", "数量", "単位", "単価", "金額"],
           {"D": "#,##0.###;-#,##0.###;", "F": "#,##0.##;-#,##0.##;", "G": "#,##0;-#,##0;"}, center="ABE")
    totals = _totals(ws, 38)
    _page(ws, 41)
    wb.save(d / "templates" / "invoice.xlsx")
    totals["headline_total"] = "C13"
    mapping = {
        "sheet": "請求書",
        "fields": {
            "invoice_no": {"cell": "F2"}, "issue_date": {"cell": "F3"},
            "postal": {"cell": "A4"}, "address": {"cell": "A5"}, "customer_name": {"cell": "A6"},
            "period": {"cell": "B9"}, "payment_terms": {"cell": "B10"},
        },
        "lines": {"first_row": 16, "rows": 22, "columns": {"date": "A", "slip_no": "B", "name": "C", "quantity": "D", "unit": "E", "unit_price": "F", "amount": "G"}},
        "totals": totals,
    }
    (d / "templates" / "invoice.map.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 会社1：設備工事
# ---------------------------------------------------------------------------
def setsubi() -> None:
    d = OUT / "sample-setsubi"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    company = {
        "name": "株式会社サンプル設備工業",
        "address": "〒990-0000 山形県山形市本町1-2-3",
        "tel": "023-000-0000",
        "registration_no": "T0000000000001（見本）",
        "bank": "見本銀行 本店 普通 0000001 カ）サンプルセツビコウギョウ",
        "own_names": ["株式会社サンプル設備工業"],
        "ai": {"provider": "anthropic", "monthly_cap_yen": "20000", "mask_personal_info": True},
    }
    (d / "company.json").write_text(json.dumps(company, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    shutil.copy(ASSETS / "price_master_setsubi.csv", d / "price_master.csv")
    write_csv(d / "customers.csv", ["code", "name", "honorific", "postal", "address", "closing_day", "payment_terms"], [
        ["C001", "山形中央建設株式会社", "御中", "990-0001", "山形県山形市南町2-1-1", "末", "翌月末日 銀行振込"],
        ["C002", "株式会社最上精工", "御中", "994-0001", "山形県天童市高擶1-1-1", "20", "翌月10日 銀行振込"],
        ["C003", "東北ロジ運輸株式会社", "御中", "994-0002", "山形県天童市高擶2-2-2", "末", "翌月末日 銀行振込"],
        ["C004", "有限会社村山電設", "御中", "999-3700", "山形県東根市神町3-3-3", "25", "翌月末日 銀行振込"],
        ["C005", "蔵王リフォーム株式会社", "御中", "", "", "末", "翌月末日 銀行振込"],
        ["C006", "寒河江工務店", "御中", "991-0001", "山形県寒河江市本町4-4-4", "末", "翌月15日 銀行振込"],
        ["K001", "佐藤 一男", "様", "990-0101", "山形県山形市城西町1-10", "", ""],
        ["K002", "鈴木 花子", "様", "990-0102", "山形県山形市城南町2-20", "", ""],
        ["K003", "高橋 次郎", "様", "990-0103", "山形県天童市老野森3-30", "", ""],
        ["K004", "田中 美和", "様", "", "", "", ""],
        ["K005", "伊藤 健", "様", "990-0105", "山形県上山市元町5-50", "", ""],
        ["K006", "渡辺 さくら", "様", "990-0106", "山形県山形市香澄町6-60", "", ""],
        ["K007", "山本 誠", "様", "990-0107", "山形県寒河江市中央7-70", "", ""],
        ["K008", "中村 和子", "様", "990-0108", "山形県天童市北目8-80", "", ""],
    ])
    dl = [
        # id, date, slip, customer, item_code, item_name, qty, unit, unit_price, note
        ["D001", "2026-11-02", "N-1101", "C001", "P-1001", "", "20", "本", "", ""],
        ["D002", "2026-11-02", "N-1101", "C001", "P-1101", "", "30", "個", "", ""],
        ["D003", "2026-11-05", "N-1105", "C001", "K-2001", "", "40", "枚", "1600", "現場単価"],
        ["D004", "2026-11-12", "N-1112", "C001", "K-2002", "", "25", "本", "", ""],
        ["D005", "2026-11-12", "N-1112", "C001", "K-2003", "", "100", "個", "", ""],
        ["D006", "2026-11-20", "N-1120", "C001", "", "排水管 切り回し工事", "1", "式", "85000", ""],
        ["D007", "2026-10-22", "N-1022", "C002", "M-4001", "", "300", "本", "", ""],
        ["D008", "2026-10-22", "N-1022", "C002", "M-4002", "", "300", "個", "", ""],
        ["D009", "2026-11-04", "N-1104", "C002", "M-4003", "", "300", "枚", "", ""],
        ["D010", "2026-11-18", "N-1118", "C002", "M-4101", "", "6", "本", "", ""],
        ["D011", "2026-11-18", "N-1118", "C002", "M-4102", "", "85.5", "kg", "", ""],
        ["D012", "2026-11-25", "N-1125", "C002", "M-4201", "", "2", "箱", "", "12月分に入る"],
        ["D013", "2026-11-06", "N-1106", "C003", "K-2002", "", "40", "本", "", ""],
        ["D014", "2026-11-06", "N-1106", "C003", "K-2101", "", "15", "枚", "", ""],
        ["D015", "2026-11-16", "N-1116", "C003", "U-5002", "", "1", "台", "", ""],
        ["D016", "2026-11-16", "N-1116", "C003", "U-5003", "", "2", "回", "", ""],
        ["D017", "2026-10-28", "N-1028", "C004", "D-3001", "", "3", "巻", "", ""],
        ["D018", "2026-11-10", "N-1110", "C004", "D-3002", "", "1", "巻", "", ""],
        ["D019", "2026-11-10", "N-1110", "C004", "D-3101", "", "2", "巻", "", ""],
        ["D020", "2026-11-10", "N-1110", "C004", "", "コンセント WN1512", "20", "個", "", "単価未定"],
        ["D021", "2026-11-14", "N-1114", "C005", "P-1003", "", "4", "本", "", ""],
        ["D022", "2026-11-14", "N-1114", "C005", "P-1201", "", "1", "缶", "", ""],
        ["D023", "2026-11-08", "N-1108", "C006", "K-2004", "", "200", "本", "", ""],
        ["D024", "2026-11-08", "N-1108", "C006", "K-2001", "", "一式", "枚", "", "数量を確認"],
        ["D025", "2026-11-21", "N-1121", "C099", "P-1002", "", "6", "本", "", "新規のお客さん"],
        ["D026", "2026-11-26", "N-1126", "C001", "P-1102", "", "12", "個", "", ""],
    ]
    write_csv(d / "deliveries.csv", ["id", "date", "slip_no", "customer_code", "item_code", "item_name", "quantity", "unit", "unit_price", "note"], dl)
    write_csv(d / "notice_rules.csv", ["category", "interval_months", "base", "title"], [
        ["給湯器", "120", "installed_on", "給湯器の交換時期のご案内"],
        ["エアコン", "24", "latest", "エアコン点検のご案内"],
        ["浄化槽", "12", "last_service_on", "浄化槽の定期点検のご案内"],
        ["換気扇", "120", "installed_on", "換気扇の交換時期のご案内"],
    ])
    write_csv(d / "installs.csv", ["id", "customer_code", "category", "item_name", "installed_on", "last_service_on", "place"], [
        ["R001", "K001", "給湯器", "ガス給湯器 24号", "2016-12-10", "", "ご自宅"],
        ["R002", "K002", "エアコン", "ルームエアコン 2.8kW", "2022-05-20", "2024-12-15", "リビング"],
        ["R003", "K003", "浄化槽", "合併処理浄化槽 5人槽", "2018-04-01", "2025-12-20", "ご自宅"],
        ["R004", "K004", "給湯器", "石油給湯器", "2017-01-25", "", "ご自宅"],
        ["R005", "K005", "換気扇", "台所換気扇", "2017-02-14", "", "台所"],
        ["R006", "K006", "給湯器", "エコキュート 370L", "", "", "ご自宅"],
        ["R007", "K007", "床暖房", "温水式床暖房", "2015-12-01", "", "リビング"],
        ["R008", "K008", "エアコン", "ルームエアコン 4.0kW", "2024-12-03", "", "寝室"],
        ["R009", "K001", "エアコン", "ルームエアコン 2.2kW", "2019-06-01", "2023-06-10", "子ども部屋"],
        ["R010", "K002", "給湯器", "ガス給湯器 20号", "2020-03-01", "", "ご自宅"],
        ["R011", "C006", "浄化槽", "合併処理浄化槽 10人槽", "2015-09-01", "2026-01-15", "事務所"],
        ["R012", "K009", "給湯器", "ガス給湯器 16号", "2017-01-10", "", "ご自宅"],
    ])
    (d / "samples").mkdir()
    for name in ["mail_01_construction.txt", "mail_02_manufacturing.txt", "fax_01_handwritten.png", "order_03_printed.pdf"]:
        shutil.copy(ASSETS / name, d / "samples" / name)
    # 見本モードの読み取り結果には、元のファイルのハッシュを付ける（同じ名前の別のファイルには使わない）
    for name in ["fax_01_handwritten.png", "order_03_printed.pdf"]:
        rec = json.loads((ASSETS / f"{name}.mock.json").read_text(encoding="utf-8"))
        rec["source_sha256"] = hashlib.sha256((ASSETS / name).read_bytes()).hexdigest()
        (d / "samples" / f"{name}.mock.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (d / "samples" / "index.json").write_text(json.dumps([
        {"file": "mail_01_construction.txt", "label": "注文メール（建設）"},
        {"file": "fax_01_handwritten.png", "label": "注文FAX（手書き）"},
        {"file": "order_03_printed.pdf", "label": "注文書PDF"},
    ], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    make_estimate_template(d, company)
    make_invoice_template(d, company)
    write_skills(d, [
        ("estimate", {"type": "estimate", "name": "見積書の下書き", "note": "メール・FAXから項目抽出", "roles": ["admin", "staff"], "order": 10, "home": True,
                      "settings": {"master": "price_master.csv", "template": "templates/estimate.xlsx", "template_map": "templates/estimate.map.json", "samples": "samples"}}),
        ("job_post", {"type": "job_post", "name": "求人原稿の作成", "note": "メモから求人の原稿", "roles": ["admin", "staff"], "order": 20,
                      "settings": {"mask_personal_info": True, "documents": ["採用と待遇"]}}),
        ("reply", {"type": "reply", "name": "問い合わせ返信", "note": "社内ルールに沿った回答作成", "roles": ["admin", "staff"], "order": 30, "home": True,
                   "settings": {"mask_personal_info": True}}),
        ("qa", {"type": "knowledge_qa", "name": "社内規程を検索", "note": "マニュアルから該当箇所を提示", "roles": ["admin", "staff"], "order": 40, "home": True,
                "settings": {"mask_personal_info": True}}),
        ("invoices", {"type": "invoice_batch", "name": "請求書チェック", "note": "台帳から作って赤枠を確認", "roles": ["admin"], "order": 50,
                      "settings": {"customers": "customers.csv", "deliveries": "deliveries.csv", "master": "price_master.csv",
                                   "template": "templates/invoice.xlsx", "template_map": "templates/invoice.map.json"}}),
        ("notices", {"type": "notice_batch", "name": "点検の案内", "note": "時期が来るお客さんへまとめて", "roles": ["admin", "staff"], "order": 60,
                     "settings": {"records": "installs.csv", "customers": "customers.csv", "rules": "notice_rules.csv"}}),
    ])
    import_knowledge(d, make_knowledge_sources(Path(tempfile.mkdtemp()) / "knowledge"))
    write_eval(d)


# ---------------------------------------------------------------------------
# 会社2：運送
# ---------------------------------------------------------------------------
def unyu() -> None:
    d = OUT / "sample-unyu"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    company = {
        "name": "見本運輸株式会社",
        "address": "〒999-3700 山形県東根市大字見本100",
        "tel": "0237-00-0000",
        "registration_no": "T0000000000002（見本）",
        "bank": "見本銀行 東根支店 普通 0000002 ミホンウンユ（カ",
        "own_names": ["見本運輸株式会社"],
        "ai": {"provider": "anthropic", "monthly_cap_yen": "10000", "mask_personal_info": True},
    }
    (d / "company.json").write_text(json.dumps(company, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_csv(d / "price_master.csv", ["code", "name", "spec", "unit", "unit_price", "category", "aliases"], [
        ["T-01", "4t車 チャーター", "県内 1日", "台", "38000", "運賃", "4t車|4トン車"],
        ["T-02", "2t車 チャーター", "県内 半日", "台", "18000", "運賃", "2t車|2トン車"],
        ["T-03", "10t車 チャーター", "県外 1日", "台", "72000", "運賃", "10t車|大型"],
        ["T-11", "待機料", "30分ごと", "回", "1500", "付帯", "待機|荷待ち"],
        ["T-12", "積み込み手伝い", "1名 1時間", "時間", "2800", "付帯", "手積み"],
        ["T-21", "倉庫保管料", "1パレット 1か月", "パレット", "2200", "保管", "保管料"],
    ])
    write_csv(d / "customers.csv", ["code", "name", "honorific", "postal", "address", "closing_day", "payment_terms"], [
        ["S01", "株式会社見本青果", "御中", "990-1000", "山形県山形市見本町1-1", "末", "翌月末日 銀行振込"],
        ["S02", "見本精密工業株式会社", "御中", "994-1000", "山形県天童市見本2-2", "20", "翌月末日 銀行振込"],
        ["S03", "有限会社見本木材", "御中", "991-1000", "山形県寒河江市見本3-3", "末", "翌月20日 銀行振込"],
    ])
    rows = []
    n = 1
    for day, cust, code, qty, price in [
        (3, "S01", "T-02", "1", ""), (5, "S01", "T-01", "1", ""), (5, "S01", "T-11", "3", ""), (12, "S01", "T-02", "2", ""),
        (19, "S01", "T-01", "1", ""), (26, "S01", "T-12", "2.5", ""), (4, "S02", "T-03", "1", "70000"), (10, "S02", "T-03", "1", "70000"),
        (17, "S02", "T-11", "4", ""), (24, "S02", "T-03", "1", "70000"), (6, "S03", "T-01", "1", ""), (13, "S03", "T-21", "12", ""),
        (20, "S03", "T-01", "1", ""), (27, "S03", "T-11", "", ""),
    ]:
        rows.append([f"U{n:03d}", f"2026-11-{day:02d}", f"R-11{day:02d}", cust, code, "", qty, "", price, ""])
        n += 1
    write_csv(d / "deliveries.csv", ["id", "date", "slip_no", "customer_code", "item_code", "item_name", "quantity", "unit", "unit_price", "note"], rows)
    write_csv(d / "notice_rules.csv", ["category", "interval_months", "base", "title"], [
        ["年間契約", "12", "installed_on", "年間運送契約の更新のご案内"],
        ["保管契約", "6", "latest", "倉庫保管契約のお見直しのご案内"],
    ])
    write_csv(d / "installs.csv", ["id", "customer_code", "category", "item_name", "installed_on", "last_service_on", "place"], [
        ["A001", "S01", "年間契約", "青果の定期便", "2025-12-15", "", "山形市〜仙台市"],
        ["A002", "S02", "年間契約", "部品の定期便", "2026-01-10", "", "天童市〜郡山市"],
        ["A003", "S03", "保管契約", "木材 20パレット", "2025-06-01", "2026-06-20", "東根倉庫"],
    ])
    make_estimate_template(d, company)
    make_invoice_template(d, company)
    write_skills(d, [
        ("invoices", {"type": "invoice_batch", "name": "請求書チェック", "note": "荷主ぜんぶの1か月分", "roles": ["admin"], "order": 20,
                      "settings": {"customers": "customers.csv", "deliveries": "deliveries.csv", "master": "price_master.csv",
                                   "template": "templates/invoice.xlsx", "template_map": "templates/invoice.map.json"}}),
        ("notices", {"type": "notice_batch", "name": "契約更新の案内を出す", "note": "更新の時期の荷主へ", "roles": ["admin"], "order": 30,
                     "settings": {"records": "installs.csv", "customers": "customers.csv", "rules": "notice_rules.csv"}}),
    ])


# ---------------------------------------------------------------------------
# スキル・社員・資料
# ---------------------------------------------------------------------------
def write_skills(d: Path, skills: list[tuple[str, dict]]) -> None:
    import yaml

    (d / "skills").mkdir(exist_ok=True)
    for sid, body in skills:
        (d / "skills" / f"{sid}.yaml").write_text(yaml.safe_dump(body, allow_unicode=True, sort_keys=False), encoding="utf-8")


def make_knowledge_sources(out: Path) -> list[Path]:
    """見本の会社の資料（架空）を、Word・PDF・Excel・Markdown・テキストで作る。"""
    from docx import Document
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files = []

    doc = Document()
    doc.add_heading("就業規則（抜粋）", level=1)
    for heading, body in [
        ("有給休暇", ["入社して6か月たつと、10日の有給休暇がつきます。その後は1年ごとに日数が増えます。",
                     "有給休暇を取るときは、3日前までに「休暇届」を事務に出してください。急な体調不良のときは、当日の朝に現場責任者へ電話してください。"]),
        ("始業・遅刻", ["始業は8時です。遅れそうなときは、7時45分までに現場責任者へ電話してください。",
                       "電車やバスの遅れは、遅延証明書を事務に出してください。"]),
        ("休憩", ["休憩は12時から13時までです。現場では、交代で休憩を取ってください。"]),
        ("通勤手当", ["片道2km以上の通勤に、通勤手当を出します。上限は月2万円です。", "住所や通勤の方法が変わったら、事務に届け出てください。"]),
    ]:
        doc.add_heading(heading, level=2)
        for line in body:
            doc.add_paragraph(line)
    p = out / "就業規則（抜粋）.docx"
    doc.save(p)
    files.append(p)

    pdfmetrics.registerFont(TTFont("IPAGothic", "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"))
    p = out / "見積の決まり.pdf"
    c = canvas.Canvas(str(p), pagesize=A4)
    c.setFont("IPAGothic", 15)
    c.drawString(60, 790, "見積の決まり")
    c.setFont("IPAGothic", 10.5)
    y = 760
    for line in [
        "1. 見積書の有効期限は、発行日から30日です。",
        "2. 値引きは、営業担当の判断で見積金額の5%までとします。",
        "   5%を超える値引きは、社長の承認を取ってから出してください。",
        "3. 運搬費は、県内の4t車1日を38,000円で見積もります。県外は事務に確認してください。",
        "4. 金額の1円未満は切り捨てます。消費税は見積書1枚ごとに計算します。",
        "5. 現場単価（お客さんごとに決めた単価）がある品は、その単価を使います。",
        "6. 見積書を出したら、控えを共有フォルダの「見積控」に入れてください。",
    ]:
        c.drawString(60, y, line)
        y -= 22
    c.save()
    files.append(p)

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "保証と点検"
    ws.append(["品目", "保証期間", "点検の目安", "備考"])
    for row in [
        ["ガス給湯器", "2年", "1年ごと", "10年をこえたら交換をすすめる"],
        ["石油給湯器", "2年", "1年ごと", "冬の前に点検をすすめる"],
        ["エコキュート", "3年", "1年ごと", "タンクの水抜きは半年ごと"],
        ["ルームエアコン", "1年", "2年ごと", "フィルター掃除はお客さんが月1回"],
        ["合併処理浄化槽", "1年", "法定点検 年3回以上", "清掃は年1回以上"],
        ["台所換気扇", "1年", "1年ごと", "10年をこえたら交換をすすめる"],
    ]:
        ws.append(row)
    p = out / "製品の保証と点検.xlsx"
    wb.save(p)
    files.append(p)

    p = out / "安全作業の手順.md"
    p.write_text("""# 安全作業の手順

## 脚立
脚立の天板には乗らない。高さ2m以上の作業は2人で行い、1人が脚立を押さえる。

## 高所作業
高さ2m以上で足場の無い所では、必ず安全帯（フルハーネス）を使う。

## 溶接・火を使う作業
消火器を作業場所から3m以内に置く。作業のあと30分は、火の気が無いか見回る。

## けがをしたとき
すぐに現場責任者へ連絡し、必要なら病院へ行く。労災の書類は事務が用意するので、その日のうちに事務へ知らせる。
""", encoding="utf-8")
    files.append(p)

    p = out / "よくある質問.txt"
    p.write_text("""作業着の支給
作業着は、年に2着支給します。サイズが合わないときは事務に言ってください。

社用車のガソリン
社用車のガソリンは、会社のガソリンカードで入れてください。レシートは月末に事務へ出してください。

請求書の締め日
取引先ごとに締め日が違います。多くは末締めで、20日締めや25日締めの取引先もあります。締め日は取引先の一覧で確かめてください。

駐車場
本社の駐車場は、北側の白線の区画を使ってください。来客用の区画には止めないでください。
""", encoding="utf-8")
    files.append(p)

    p = out / "採用と待遇.md"
    p.write_text("""# 採用と待遇

## 給与の払い方
給与は毎月末締め、翌月15日払いです。

## 社会保険
正社員は、健康保険・厚生年金・雇用保険・労災保険に入ります。

## 作業着と道具
作業着は年に2着支給します。安全靴とヘルメットは会社が貸与します。

## 休日
日曜・祝日は休みです。土曜は月2回休みです。年末年始とお盆も休みです。

## 求人を出すとき
求人原稿は、事務が確認してから出します。年齢や性別で応募をしぼる書き方はしません。
""", encoding="utf-8")
    files.append(p)

    p = out / "お客様対応の決まり.md"
    p.write_text("""# お客様対応の決まり

## 納期が遅れるとき
納期に遅れが出そうなときは、分かった時点ですぐにお客様へ連絡し、お詫びをします。新しい納期は、現場責任者が決めてから伝えます。

## 値引き・無料の対応
値引きや無料の対応は、営業担当だけでは決めません。社長の承認を取ってから伝えます。

## 故障・交換の受付
製品の故障の連絡を受けたら、症状・型番・設置場所を聞き、保証期間内かを確かめます。保証期間は「製品の保証と点検」を見てください。

## 返信の目安
お問い合わせには、1営業日以内に返信します。答えがすぐに出ないときも、受け取ったことをまず伝えます。
""", encoding="utf-8")
    files.append(p)
    return files


def import_knowledge(d: Path, files: list[Path]) -> None:
    kb = KnowledgeBase(d / "knowledge")
    for f in files:
        kb.import_file(f)
    shutil.rmtree(files[0].parent, ignore_errors=True)


def write_eval(d: Path) -> None:
    """社内の質問の試験（想定質問と、答えの根拠になるべき資料・言葉）。"""
    import yaml

    items = [
        ("有給休暇は入社してどれくらいでもらえますか", "就業規則（抜粋）", "6か月"),
        ("有給を取るときは何日前までに出せばいいですか", "就業規則（抜粋）", "3日前"),
        ("有給休暇の届けはどこに出しますか", "就業規則（抜粋）", "事務"),
        ("体調が悪くて休むときはどうすればいいですか", "就業規則（抜粋）", "現場責任者へ電話"),
        ("始業は何時ですか", "就業規則（抜粋）", "8時"),
        ("遅刻しそうなときの連絡は何時までですか", "就業規則（抜粋）", "7時45分"),
        ("電車が遅れたときは何を出しますか", "就業規則（抜粋）", "遅延証明書"),
        ("お昼休みは何時からですか", "就業規則（抜粋）", "12時"),
        ("通勤手当の上限はいくらですか", "就業規則（抜粋）", "2万円"),
        ("引っ越したら何をすればいいですか", "就業規則（抜粋）", "届け出"),
        ("見積書の有効期限は何日ですか", "見積の決まり", "30日"),
        ("値引きは何パーセントまでできますか", "見積の決まり", "5%"),
        ("大きな値引きをするには誰の承認がいりますか", "見積の決まり", "社長"),
        ("県内の4t車の運搬費はいくらで見積もりますか", "見積の決まり", "38,000円"),
        ("見積の1円未満の端数はどうしますか", "見積の決まり", "切り捨て"),
        ("見積書の控えはどこに入れますか", "見積の決まり", "見積控"),
        ("ガス給湯器の保証期間は", "製品の保証と点検", "ガス給湯器"),
        ("エコキュートのタンクの水抜きはどれくらいごとですか", "製品の保証と点検", "半年"),
        ("浄化槽の法定点検は年に何回ですか", "製品の保証と点検", "年3回"),
        ("エアコンのフィルター掃除は誰がしますか", "製品の保証と点検", "お客さん"),
        ("脚立の天板に乗ってもいいですか", "安全作業の手順", "天板"),
        ("高い所の作業で安全帯は何メートルから必要ですか", "安全作業の手順", "安全帯"),
        ("溶接のとき消火器はどこに置きますか", "安全作業の手順", "3m"),
        ("けがをしたらまず誰に連絡しますか", "安全作業の手順", "現場責任者"),
        ("労災の書類は誰が用意しますか", "安全作業の手順", "事務"),
        ("作業着は年に何着もらえますか", "よくある質問", "2着"),
        ("社用車のガソリンはどうやって入れますか", "よくある質問", "ガソリンカード"),
        ("本社の駐車場はどこに止めればいいですか", "よくある質問", "北側"),
        ("賞与は年に何回出ますか", None, None),
        ("会社の創業は何年ですか", None, None),
    ]
    (d / "eval").mkdir(exist_ok=True)
    (d / "eval" / "qa.yaml").write_text(
        yaml.safe_dump([{"q": q, "doc": doc, "expect": exp} for q, doc, exp in items], allow_unicode=True, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    from seed_demo_users import seed

    setsubi()
    unyu()
    seed(OUT)
    print("wrote", ", ".join(p.name for p in OUT.iterdir()))
