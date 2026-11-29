"""仕事②：取引先ぜんぶの請求書を、まとめて作る。

材料は会社の台帳（取引先の一覧・納品の記録・単価表）。読み取り係は使わない。
- 請求期間は取引先ごとの締め日で決める（periods.invoice_period）。
- 金額は Decimal・1円未満切り捨て。消費税は請求書1枚につき1回、小計に掛けて切り捨て。
- 単価は、納品の記録に書いてあればそれ（取引先ごとの約束の値段）、無ければ単価表。どちらにも無ければ赤枠。
- 単位は、納品の記録に無ければ品目コードの単価表の単位を使う（コードで品目が決まっているため）。
  記録と単価表で違えば赤枠（換算はしない）。
- 台帳に無い取引先への納品、日付が読めない納品、住所の無い取引先は赤枠。担当者が直すか「外す」を選ぶ。
"""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ..core.excel import ExportError, SheetWriter, TemplateMap, safe_name
from ..core.money import PriceMaster, blank, normalize_unit, parse_price, parse_quantity, round_down_yen, tax_of
from ..core.periods import invoice_period, parse_date
from ..schemas import CustomerInvoice, DeliveryFix, InvoiceBatch, InvoiceLine, InvoiceRequest, Issue

LINE_COLUMNS = ("date", "slip_no", "name", "quantity", "unit", "unit_price", "amount")
TOTAL_CELLS = ("subtotal", "tax_rate", "tax", "total")

MSG = {
    "price_missing": "単価がない",
    "price_invalid": "単価が数字でない",
    "quantity_missing": "数量がない",
    "quantity_invalid": "数量が数字でない",
    "unit_mismatch": "単位が単価表と違う",
    "unit_missing": "単位がない",
    "unknown_item": "品目コードが単価表にない",
    "name_missing": "品名がない",
    "no_customer": "取引先が台帳にない",
    "bad_date": "日付が読めない",
    "address_missing": "住所がない",
    "bad_closing": "締め日が分からない",
    "too_many": "書式の行数を超える",
}


def _issue(code: str, field: str) -> Issue:
    return Issue(code=code, field=field, message=MSG[code])


@dataclass(frozen=True)
class Customer:
    code: str
    name: str
    honorific: str
    postal: Optional[str]
    address: Optional[str]
    closing_day: str
    payment_terms: Optional[str]


class LedgerError(ValueError):
    """台帳（CSV）の書き方の誤り。画面にそのまま出す。"""


def read_csv(path: Path, label: str) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for lineno, row in enumerate(csv.DictReader(f, restkey="_extra"), start=2):
            if row.get("_extra"):
                raise LedgerError(f"{label}の {lineno} 行目の列が多すぎます。")
            rows.append({k: (v or "").strip() for k, v in row.items() if isinstance(k, str) and k != "_extra"})
    return rows


def _unique(rows: list[dict], key: str, label: str) -> list[dict]:
    seen: set[str] = set()
    for r in rows:
        if r.get(key) in seen:
            raise LedgerError(f"{label}の「{r[key]}」が重複しています。")
        seen.add(r.get(key))
    return rows


def load_customers(path: Path) -> dict[str, Customer]:
    out = {}
    for r in _unique([r for r in read_csv(path, "取引先の一覧") if r.get("code")], "code", "取引先の一覧"):
        if r.get("code"):
            out[r["code"]] = Customer(
                code=r["code"],
                name=r.get("name", ""),
                honorific=r.get("honorific") or "御中",
                postal=r.get("postal") or None,
                address=r.get("address") or None,
                closing_day=r.get("closing_day", ""),
                payment_terms=r.get("payment_terms") or None,
            )
    return out


def load_deliveries(path: Path) -> list[dict]:
    return _unique([r for r in read_csv(path, "納品の記録") if r.get("id")], "id", "納品の記録")


def _line(row: dict, fix: Optional[DeliveryFix], master: PriceMaster) -> InvoiceLine:
    issues: list[Issue] = []
    item = master.get(row.get("item_code")) if row.get("item_code") else None
    if row.get("item_code") and item is None:
        issues.append(_issue("unknown_item", "name"))
    name = row.get("item_name") or (item.name if item else None)
    if not name:
        issues.append(_issue("name_missing", "name"))

    qty_raw = fix.quantity if fix and fix.quantity is not None else row.get("quantity")
    quantity = parse_quantity(qty_raw)
    if blank(qty_raw):
        issues.append(_issue("quantity_missing", "quantity"))
    elif quantity is None or quantity <= 0:
        quantity = None
        issues.append(_issue("quantity_invalid", "quantity"))

    edited = fix is not None and fix.unit_price is not None
    price_raw = fix.unit_price if edited else row.get("unit_price")
    if not blank(price_raw):
        unit_price = parse_price(price_raw)
        if unit_price is None:
            issues.append(_issue("price_invalid", "unit_price"))
    elif item is not None and not edited:  # 担当者が単価を空にしたときは、単価表の値に戻さない
        unit_price = item.unit_price
    else:
        unit_price = None
        issues.append(_issue("price_missing", "unit_price"))

    unit = row.get("unit") or (item.unit if item else None)
    unit_ok = True
    if not unit:
        unit_ok = False
        issues.append(_issue("unit_missing", "unit"))
    elif item is not None and row.get("unit") and normalize_unit(row["unit"]) != normalize_unit(item.unit):
        unit_ok = False
        issues.append(_issue("unit_mismatch", "unit"))

    amount = round_down_yen(quantity * unit_price) if quantity is not None and unit_price is not None and unit_ok else None
    d = parse_date(row.get("date"))
    return InvoiceLine(
        row_id=row["id"],
        customer_code=row.get("customer_code") or None,
        date=d.isoformat() if d else row.get("date"),
        slip_no=row.get("slip_no") or None,
        item_code=row.get("item_code") or None,
        name=name,
        spec=item.spec if item else None,
        quantity_raw=qty_raw,
        quantity=quantity,
        unit=unit,
        unit_price_raw=price_raw or None,
        unit_price=unit_price,
        amount=amount,
        excluded=bool(fix and fix.exclude),
        issues=[] if (fix and fix.exclude) else issues,
    )


def build(
    req: InvoiceRequest,
    customers: dict[str, Customer],
    deliveries: list[dict],
    master: PriceMaster,
    tax_rate: Decimal,
    max_rows: int,
) -> InvoiceBatch:
    if not isinstance(tax_rate, Decimal):
        raise TypeError("税率は Decimal で渡してください")
    fixes = {f.row_id: f for f in req.fixes}
    y, m = (int(x) for x in req.month.split("-"))

    invoices: list[CustomerInvoice] = []
    used: set[str] = set()
    no_delivery = 0
    for c in customers.values():
        cust_issues: list[Issue] = []
        try:
            start, end, label = invoice_period(req.month, c.closing_day)
        except ValueError:
            # 締め日の無いお客さん（個人のお客さんなど）は、その月に納品が無ければ請求しない相手として飛ばす
            if not any(r.get("customer_code") == c.code and (d := parse_date(r.get("date"))) and (d.year, d.month) == (y, m) for r in deliveries):
                continue
            invoices.append(
                CustomerInvoice(
                    customer_code=c.code, customer_name=c.name, honorific=c.honorific, postal=c.postal, address=c.address,
                    closing_label="締め日不明", period_start="", period_end="", payment_terms=c.payment_terms, lines=[],
                    subtotal=Decimal("0"), tax=Decimal("0"), total=Decimal("0"), issues=[_issue("bad_closing", "closing_day")], review_count=1,
                )
            )
            continue
        rows = [r for r in deliveries if r.get("customer_code") == c.code and (d := parse_date(r.get("date"))) and start <= d <= end]
        rows.sort(key=lambda r: (parse_date(r["date"]), r.get("slip_no", ""), r["id"]))
        used.update(r["id"] for r in rows)
        if not rows:
            no_delivery += 1
            continue
        lines = [_line(r, fixes.get(r["id"]), master) for r in rows]
        active = [l for l in lines if not l.excluded]
        address = req.addresses.get(c.code, "").strip() or c.address
        if active and not address:
            cust_issues.append(_issue("address_missing", "address"))
        if len(active) > max_rows:
            cust_issues.append(Issue(code="too_many", field="lines", message=f"明細 {len(active)} 行。書式は {max_rows} 行まで"))
        subtotal = sum((l.amount for l in active if l.amount is not None), Decimal("0"))
        tax = tax_of(subtotal, tax_rate)
        invoices.append(
            CustomerInvoice(
                customer_code=c.code, customer_name=c.name, honorific=c.honorific, postal=c.postal, address=address,
                closing_label=label, period_start=start.isoformat(), period_end=end.isoformat(), payment_terms=c.payment_terms,
                lines=lines, subtotal=subtotal, tax=tax, total=subtotal + tax, issues=cust_issues,
                review_count=sum(len(l.issues) for l in active) + len(cust_issues),
            )
        )

    # 台帳に無い取引先へのその月の納品と、日付が読めない納品。どの請求に入るか決められないので、どれにも入れない
    month_start, month_end_ = date(y, m, 1), invoice_period(req.month, "末")[1]
    orphans: list[InvoiceLine] = []
    for r in deliveries:
        if r["id"] in used:
            continue
        d = parse_date(r.get("date"))
        known = r.get("customer_code") in customers
        if d is None:
            code = "bad_date"
        elif not known and month_start <= d <= month_end_:
            code = "no_customer"
        else:
            continue
        fix = fixes.get(r["id"])
        line = _line(r, fix, master)
        if not line.excluded:
            line.issues.insert(0, _issue(code, "row"))
        line.amount = None  # どの請求にも入らない
        orphans.append(line)

    review = sum(i.review_count for i in invoices) + sum(len(o.issues) for o in orphans)
    billable = [i for i in invoices if any(not l.excluded for l in i.lines)]
    return InvoiceBatch(
        month=req.month,
        tax_rate=tax_rate,
        invoices=invoices,
        orphans=orphans,
        no_delivery_customers=no_delivery,
        grand_total=sum((i.total for i in billable), Decimal("0")),
        review_count=review,
        complete=review == 0 and bool(billable),
    )


def load_map(path: Path) -> TemplateMap:
    return TemplateMap.load(path, LINE_COLUMNS, TOTAL_CELLS)


def _jp_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.year}年{d.month}月{d.day}日"


def _summary_xlsx(batch: InvoiceBatch, invoices: list[CustomerInvoice]) -> bytes:
    """請求の一覧（社内用）。合計の行は数式。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "請求一覧"
    font = "游ゴシック"
    y, m = batch.month.split("-")
    ws["A1"] = f"請求一覧　{int(y)}年{int(m)}月分"
    ws["A1"].font = Font(name=font, size=14, bold=True)
    head = ["取引先", "締め", "請求期間", "件数", "小計", "消費税", "合計"]
    widths = [30, 10, 34, 7, 13, 12, 13]
    thin = Side(style="thin", color="808080")
    for i, (h, w) in enumerate(zip(head, widths), start=1):
        c = ws.cell(row=3, column=i, value=h)
        c.font = Font(name=font, size=10, bold=True)
        c.fill = PatternFill("solid", fgColor="EDEDED")
        c.border = Border(bottom=thin)
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[c.column_letter].width = w
    r = 4
    for inv in invoices:
        vals = [inv.customer_name, inv.closing_label, f"{_jp_date(inv.period_start)}〜{_jp_date(inv.period_end)}",
                sum(1 for l in inv.lines if not l.excluded), inv.subtotal, inv.tax, None]
        for i, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.font = Font(name=font, size=10)
            if isinstance(v, str):
                c.data_type = "s"
        ws.cell(row=r, column=7, value=f"=E{r}+F{r}").font = Font(name=font, size=10)
        for col in "EFG":
            ws[f"{col}{r}"].number_format = "#,##0"
        r += 1
    ws.cell(row=r, column=1, value="合計").font = Font(name=font, size=10, bold=True)
    for col in "DEFG":
        ws[f"{col}{r}"] = f"=SUM({col}4:{col}{r - 1})"
        ws[f"{col}{r}"].font = Font(name=font, size=10, bold=True)
        ws[f"{col}{r}"].number_format = "#,##0"
        ws[f"{col}{r}"].border = Border(top=thin)
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(batch: InvoiceBatch, template: Path, tmap: TemplateMap) -> tuple[str, bytes, list[str]]:
    """取引先ごとの請求書（Excel）と請求一覧をまとめた zip を返す。"""
    if not batch.complete:
        raise ExportError(f"赤枠が {batch.review_count} か所残っています。")
    billable = [i for i in batch.invoices if any(not l.excluded for l in i.lines)]
    names: list[str] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for inv in billable:
            lines = [l for l in inv.lines if not l.excluded]
            if any(l.amount is None for l in lines):
                raise ExportError(f"{inv.customer_name}：金額が決まっていない行があります。")
            w = SheetWriter(template, tmap)
            w.fields({
                "invoice_no": f"{batch.month.replace('-', '')}-{inv.customer_code}",
                "issue_date": date.fromisoformat(inv.period_end),
                "customer_name": f"{inv.customer_name} {inv.honorific}",
                "postal": f"〒{inv.postal}" if inv.postal else None,
                "address": inv.address,
                "period": f"{_jp_date(inv.period_start)}〜{_jp_date(inv.period_end)}（{inv.closing_label}）",
                "payment_terms": inv.payment_terms,
            })
            w.lines(
                [{"date": f"{int(l.date[5:7])}/{int(l.date[8:10])}", "slip_no": l.slip_no,
                  "name": " ".join(x for x in (l.name, l.spec) if x), "quantity": l.quantity, "unit": l.unit, "unit_price": l.unit_price}
                 for l in lines],
                text_cols=("date", "slip_no", "name", "unit"),
            )
            w.totals(batch.tax_rate)
            fname = f"請求書_{safe_name(inv.customer_name)}_{safe_name(inv.customer_code)}_{batch.month.replace('-', '')}.xlsx"
            z.writestr(fname, w.to_bytes())
            names.append(fname)
        listname = f"請求一覧_{batch.month.replace('-', '')}.xlsx"
        z.writestr(listname, _summary_xlsx(batch, billable))
        names.append(listname)
    return f"請求書_{batch.month.replace('-', '')}.zip", buf.getvalue(), names
