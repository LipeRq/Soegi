"""3つの仕事（見積・請求・案内）のテスト。台帳はテストの中で作る（見本データの値に依存しない）。"""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from app.core.excel import ExportError
from app.core.money import PriceMaster
from app.jobs import estimate, invoices, notices
from app.schemas import (
    DeliveryFix,
    EstimateRequest,
    ExtractedItem,
    ExtractionResult,
    HeaderInput,
    InvoiceRequest,
    LineInput,
    NoticeRequest,
)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "data" / "companies" / "sample-setsubi" / "templates"
TAX = Decimal("0.10")

MASTER = """code,name,spec,unit,unit_price,category,aliases
P-1,硬質塩ビ管 VP,50A 4m,本,2860,配管材,VP管 50A
P-2,セパレーター,200mm,本,36.25,型枠,
P-3,鉄板,t6,kg,215,鋼材,
"""

CUSTOMERS = """code,name,honorific,postal,address,closing_day,payment_terms
C1,末締め建設,御中,990-0001,山形市1-1,末,翌月末
C2,二十日締め工業,御中,990-0002,天童市2-2,20,翌月10日
C3,住所なし商店,御中,,,末,翌月末
K1,個人のお客さん,様,990-0003,山形市3-3,,
"""


def write(p: Path, text: str) -> Path:
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture()
def master(tmp_path: Path) -> PriceMaster:
    return PriceMaster.from_csv(write(tmp_path / "m.csv", MASTER))


@pytest.fixture()
def customers(tmp_path: Path):
    return invoices.load_customers(write(tmp_path / "c.csv", CUSTOMERS))


def deliveries(tmp_path: Path, rows: list[str]):
    head = "id,date,slip_no,customer_code,item_code,item_name,quantity,unit,unit_price,note\n"
    return invoices.load_deliveries(write(tmp_path / "d.csv", head + "\n".join(rows) + "\n"))


# ---------------------------------------------------------------- 見積
def test_estimate_amounts_and_flags(master: PriceMaster):
    req = EstimateRequest(
        header=HeaderInput(customer_name="テスト建設"),
        lines=[
            LineInput(line_id="a", master_code="P-1", quantity="3", unit="本"),        # 8580
            LineInput(line_id="b", master_code="P-2", quantity="3", unit="本"),        # 108.75 → 108
            LineInput(line_id="c", source_name="特注金物", quantity="2", unit="個"),   # 単価表にない
        ],
    )
    r = estimate.calculate_estimate(req, master, tax_rate=TAX)
    assert [l.amount for l in r.lines] == [Decimal("8580"), Decimal("108"), None]
    assert r.subtotal == Decimal("8688") and r.tax == Decimal("868") and r.total == Decimal("9556")
    assert not r.complete and r.lines[2].needs_review and r.lines[2].unit_price is None


def test_estimate_does_not_fill_unit_or_quantity(master: PriceMaster):
    r = estimate.calculate_estimate(
        EstimateRequest(header=HeaderInput(customer_name="x"), lines=[
            LineInput(line_id="a", master_code="P-1", quantity="約30", unit=None),
            LineInput(line_id="b", master_code="P-1", quantity="2", unit="m"),
        ]),
        master, tax_rate=TAX,
    )
    codes = [{i.code for i in l.issues} for l in r.lines]
    assert {"quantity_invalid", "unit_missing"} <= codes[0]
    assert "unit_mismatch" in codes[1]
    assert all(l.amount is None for l in r.lines)


def test_estimate_ignores_money_from_reader(master: PriceMaster):
    ext = ExtractionResult.model_validate({"items": [{"name": "VP管 50A", "quantity": "2", "unit": "本", "amount": "1", "unit_price": "1"}], "total": "9"})
    lines = estimate.lines_from_extraction(ext, master)
    r = estimate.calculate_estimate(EstimateRequest(header=estimate.header_from_extraction(ext), lines=lines), master, tax_rate=TAX)
    assert r.lines[0].amount == Decimal("5720")
    assert not {"amount", "unit_price", "total"} & set(ExtractedItem.model_fields)


def test_estimate_export_keeps_text_as_text(master: PriceMaster):
    req = EstimateRequest(header=HeaderInput(customer_name='=HYPERLINK("x")'), lines=[LineInput(line_id="a", master_code="P-2", quantity="3", unit="本")])
    r = estimate.calculate_estimate(req, master, tax_rate=TAX)
    name, data = estimate.export(r, req.header, {}, TEMPLATES / "estimate.xlsx", estimate.load_map(TEMPLATES / "estimate.map.json"), date(2026, 11, 29), "Q1")
    ws = load_workbook(io.BytesIO(data))["見積書"]
    assert ws["A4"].data_type == "s" and ws["A4"].value.startswith("=HYPERLINK")
    assert ws["G16"].value == "=ROUNDDOWN(ROUND(D16*F16,6),0)"
    assert name.endswith("_20261129.xlsx")


# ---------------------------------------------------------------- 請求
def test_invoice_periods_and_totals(tmp_path, master, customers):
    dl = deliveries(tmp_path, [
        "1,2026-11-02,S1,C1,P-1,,3,本,,",          # 8580
        "2,2026-11-30,S2,C1,P-2,,3,本,,",          # 108
        "3,2026-12-01,S3,C1,P-1,,1,本,,",          # 12月 → 入らない
        "4,2026-10-21,S4,C2,P-1,,1,本,2500,",      # 20日締め：10/21〜11/20 に入る。記録の単価を使う
        "5,2026-11-21,S5,C2,P-1,,1,本,,",          # 11/21 → 入らない
        "6,2026-11-20,S6,C2,P-3,,12.345,kg,,",     # 2654.175 → 2654
    ])
    b = invoices.build(InvoiceRequest(month="2026-11"), {k: v for k, v in customers.items() if k != "C3"}, dl, master, TAX, 20)
    by = {i.customer_code: i for i in b.invoices}
    assert [l.row_id for l in by["C1"].lines] == ["1", "2"]
    assert by["C1"].subtotal == Decimal("8688") and by["C1"].tax == Decimal("868") and by["C1"].total == Decimal("9556")
    assert [l.row_id for l in by["C2"].lines] == ["4", "6"]
    assert by["C2"].lines[0].unit_price == Decimal("2500")
    assert by["C2"].subtotal == Decimal("5154") and by["C2"].tax == Decimal("515")
    assert (by["C2"].period_start, by["C2"].period_end) == ("2026-10-21", "2026-11-20")
    assert "K1" not in by  # 締め日の無い個人のお客さんで納品なし → 請求しない
    assert b.complete and b.review_count == 0
    assert b.grand_total == Decimal("9556") + Decimal("5669")


def test_invoice_tax_is_once_per_invoice(tmp_path, master, customers):
    dl = deliveries(tmp_path, ["1,2026-11-01,S,C1,P-2,,1,本,,", "2,2026-11-02,S,C1,P-2,,1,本,,"])  # 36 + 36
    b = invoices.build(InvoiceRequest(month="2026-11"), {"C1": customers["C1"]}, dl, master, TAX, 20)
    assert b.invoices[0].subtotal == Decimal("72") and b.invoices[0].tax == Decimal("7")


def test_invoice_flags_and_fixes(tmp_path, master, customers):
    dl = deliveries(tmp_path, [
        "1,2026-11-02,S,C1,,特注品,2,個,,",       # 単価がない
        "2,2026-11-03,S,C1,P-1,,一式,本,,",       # 数量が数字でない
        "3,2026-11-04,S,C1,P-1,,2,m,,",           # 単位が違う
        "4,2026-11-05,S,C9,P-1,,1,本,,",          # 台帳に無い取引先
        "5,令和8年11月,S,C1,P-1,,1,本,,",         # 日付が読めない
        "6,2026-11-06,S,C3,P-1,,1,本,,",          # 住所がない
    ])
    req = InvoiceRequest(month="2026-11")
    b = invoices.build(req, customers, dl, master, TAX, 20)
    c1 = next(i for i in b.invoices if i.customer_code == "C1")
    codes = {l.row_id: {x.code for x in l.issues} for l in c1.lines}
    assert codes == {"1": {"price_missing"}, "2": {"quantity_invalid"}, "3": {"unit_mismatch"}}
    assert all(l.amount is None for l in c1.lines)
    assert {(o.row_id, o.issues[0].code) for o in b.orphans} == {("4", "no_customer"), ("5", "bad_date")}
    c3 = next(i for i in b.invoices if i.customer_code == "C3")
    assert [x.code for x in c3.issues] == ["address_missing"]
    assert not b.complete and b.review_count == 3 + 2 + 1

    fixed = InvoiceRequest(
        month="2026-11",
        fixes=[DeliveryFix(row_id="1", unit_price="1,250"), DeliveryFix(row_id="2", quantity="4"), DeliveryFix(row_id="3", exclude=True),
               DeliveryFix(row_id="4", exclude=True), DeliveryFix(row_id="5", exclude=True)],
        addresses={"C3": "上山市4-4"},
    )
    b2 = invoices.build(fixed, customers, dl, master, TAX, 20)
    c1 = next(i for i in b2.invoices if i.customer_code == "C1")
    assert c1.subtotal == Decimal("2500") + Decimal("11440")
    assert b2.complete


def test_invoice_too_many_rows(tmp_path, master, customers):
    dl = deliveries(tmp_path, [f"{i},2026-11-0{i},S,C1,P-1,,1,本,," for i in range(1, 4)])
    b = invoices.build(InvoiceRequest(month="2026-11"), {"C1": customers["C1"]}, dl, master, TAX, 2)
    assert not b.complete and b.invoices[0].issues[0].code == "too_many"


def test_invoice_export_zip(tmp_path, master, customers):
    dl = deliveries(tmp_path, ["1,2026-11-02,S,C1,P-2,,3,本,,", "2,2026-11-10,S,C2,P-1,,1,本,,"])
    b = invoices.build(InvoiceRequest(month="2026-11"), {k: customers[k] for k in ("C1", "C2")}, dl, master, TAX, 20)
    name, data, files = invoices.export(b, TEMPLATES / "invoice.xlsx", invoices.load_map(TEMPLATES / "invoice.map.json"))
    z = zipfile.ZipFile(io.BytesIO(data))
    assert sorted(z.namelist()) == sorted(files) and len(files) == 3
    ws = load_workbook(io.BytesIO(z.read(next(f for f in files if "末締め建設" in f))))["請求書"]
    assert ws["G16"].value.startswith("=ROUNDDOWN(")
    assert name == "請求書_202611.zip"


def test_invoice_export_refuses_incomplete(tmp_path, master, customers):
    dl = deliveries(tmp_path, ["1,2026-11-02,S,C1,,特注品,2,個,,"])
    b = invoices.build(InvoiceRequest(month="2026-11"), {"C1": customers["C1"]}, dl, master, TAX, 20)
    with pytest.raises(ExportError):
        invoices.export(b, TEMPLATES / "invoice.xlsx", invoices.load_map(TEMPLATES / "invoice.map.json"))


# ---------------------------------------------------------------- 案内
RULES = """category,interval_months,base,title
給湯器,120,installed_on,給湯器の交換時期のご案内
エアコン,24,latest,エアコン点検のご案内
"""


@pytest.fixture()
def rules(tmp_path):
    return notices.load_rules(write(tmp_path / "r.csv", RULES))


def records(tmp_path, rows: list[str]):
    head = "id,customer_code,category,item_name,installed_on,last_service_on,place\n"
    return notices.load_records(write(tmp_path / "i.csv", head + "\n".join(rows) + "\n"))


def drafter_calls():
    calls = []

    def drafter(cat, title):
        calls.append(cat)
        return "点検の時期が近づきました。お問い合わせください。", None

    return calls, drafter


def test_notice_due_dates_and_window(tmp_path, customers, rules):
    recs = records(tmp_path, [
        "R1,K1,給湯器,給湯器A,2016-12-10,,",           # 2026-12-10 → 対象
        "R2,K1,エアコン,エアコンA,2022-05-20,2024-12-31,",  # 新しい方 2024-12-31 + 24 → 2026-12-31 → 対象
        "R3,K1,給湯器,給湯器B,2017-03-01,,",           # 2027-03-01 → 期間外
        "R4,K1,給湯器,給湯器C,2016-11-30,,",           # 2026-11-30 → 期間外（前）
    ])
    calls, drafter = drafter_calls()
    b, _ = notices.build(NoticeRequest(start_month="2026-12", end_month="2027-02"), recs, customers, rules, drafter)
    assert [(t.record_id, t.due_date) for t in b.targets] == [("R1", "2026-12-10"), ("R2", "2026-12-31")]
    assert b.complete and sorted(calls) == ["エアコン", "給湯器"]


def test_notice_problems_and_fixes(tmp_path, customers, rules):
    recs = records(tmp_path, [
        "R1,K1,給湯器,給湯器A,,,",            # 日付がない
        "R2,K1,床暖房,床暖房,2016-12-01,,",   # 決まりがない
        "R3,K9,給湯器,給湯器B,2016-12-10,,",  # 台帳に無いお客さん
        "R4,C3,給湯器,給湯器C,2016-12-10,,",  # 住所がない
    ])
    _, drafter = drafter_calls()
    b, _ = notices.build(NoticeRequest(start_month="2026-12", end_month="2027-02"), recs, customers, rules, drafter)
    assert {p.record_id: p.issues[0].code for p in b.problems} == {"R1": "date_missing", "R2": "no_rule"}
    assert {t.record_id: t.issues[0].code for t in b.targets} == {"R3": "no_customer", "R4": "address_missing"}
    assert not b.complete and b.review_count == 4

    req = NoticeRequest(start_month="2026-12", end_month="2027-02", exclude=["R2", "R3"], dates={"R1": "2017/1/20"}, addresses={"C3": "上山市4-4"},
                        letters={"給湯器": "点検の時期です。お問い合わせください。"})
    b2, _ = notices.build(req, recs, customers, rules, drafter)
    assert b2.complete
    assert {t.record_id: t.due_date for t in b2.targets if not t.excluded} == {"R1": "2027-01-20", "R4": "2026-12-10"}


def test_notice_letter_not_redrafted_and_empty_body_flagged(tmp_path, customers, rules):
    recs = records(tmp_path, ["R1,K1,給湯器,給湯器A,2016-12-10,,"])
    calls, drafter = drafter_calls()
    b, _ = notices.build(NoticeRequest(start_month="2026-12", end_month="2026-12", letters={"給湯器": ""}), recs, customers, rules, drafter)
    assert calls == []  # 担当者が空にした本文は、下書きし直さない
    assert b.letters[0].issues[0].code == "body_missing" and not b.complete


def test_notice_export(tmp_path, customers, rules):
    recs = records(tmp_path, ["R1,K1,給湯器,給湯器A,2016-12-10,,ご自宅"])
    _, drafter = drafter_calls()
    b, _ = notices.build(NoticeRequest(start_month="2026-12", end_month="2026-12"), recs, customers, rules, drafter)
    name, data, files = notices.export(b, {"name": "見本の会社", "address": "山形市", "tel": "000"}, date(2026, 11, 29))
    z = zipfile.ZipFile(io.BytesIO(data))
    assert sorted(z.namelist()) == sorted(files) and name == "案内_20261129.zip"
    from docx import Document

    text = "\n".join(p.text for p in Document(io.BytesIO(z.read(next(f for f in files if f.endswith(".docx"))))).paragraphs)
    assert "個人のお客さん 様" in text and "2026年12月ごろ" in text and "給湯器の交換時期のご案内" in text
