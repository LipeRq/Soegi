"""仕事①：注文（メール・FAX・PDF）から見積書を作る。

金額はすべて Decimal・1円未満切り捨て（行の金額＝数量×単価、消費税は小計に1回）。
推測で埋めない：単価表に無い品名、数量・単位の抜け、あいまいな数量、自信の低い行は赤枠にする。
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional

from ..core.excel import SheetWriter, TemplateMap, safe_name, ExportError
from ..core.money import PriceMaster, MasterItem, blank as _blank, normalize_unit, parse_price, parse_quantity, round_down_yen, tax_of
from ..schemas import (
    EstimateRequest,
    EstimateResult,
    ExtractionResult,
    HeaderInput,
    LineInput,
    LineResult,
    ReviewCode,
    ReviewIssue,
    Suggestion,
)

DEFAULT_CONFIDENCE_THRESHOLD = 0.8

# 画面に出す言葉は短く
MESSAGES: dict[ReviewCode, str] = {
    ReviewCode.NOT_IN_MASTER: "単価表にない品名",
    ReviewCode.UNKNOWN_CODE: "品目が見つからない",
    ReviewCode.NAME_MISSING: "品名がない",
    ReviewCode.QUANTITY_MISSING: "数量がない",
    ReviewCode.QUANTITY_INVALID: "数量が数字でない",
    ReviewCode.UNIT_MISSING: "単位がない",
    ReviewCode.UNIT_MISMATCH: "単位が単価表と違う",
    ReviewCode.PRICE_MISSING: "単価がない",
    ReviewCode.PRICE_INVALID: "単価が数字でない",
    ReviewCode.LOW_CONFIDENCE: "読み取りに自信なし。原本と見比べて「確認した」",
    ReviewCode.HEADER_MISSING: "宛先がない",
    ReviewCode.HEADER_UNCERTAIN: "読み取りに自信なし",
    ReviewCode.NO_LINES: "明細がない",
    ReviewCode.TOO_MANY_LINES: "明細が書式の行数を超えている",
}

LINE_COLUMNS = ("no", "name", "spec", "quantity", "unit", "unit_price", "amount")
TOTAL_CELLS = ("subtotal", "tax_rate", "tax", "total")


# ---------------------------------------------------------------------------
# 抽出結果 → 画面の行
# ---------------------------------------------------------------------------
def lines_from_extraction(extraction: ExtractionResult, master: PriceMaster) -> list[LineInput]:
    """読み取り結果を画面の行にする。品目は完全一致したときだけ選んだ状態にする。"""
    lines: list[LineInput] = []
    for i, item in enumerate(extraction.items, start=1):
        found = master.find(item.name)
        lines.append(
            LineInput(
                line_id=f"L{i}",
                source_name=item.name,
                master_code=found.code if found else None,
                quantity=item.quantity,
                unit=item.unit,
                confidence=item.confidence,
                uncertain_fields=list(item.uncertain_fields),
                note=item.note,
            )
        )
    return lines


def header_from_extraction(extraction: ExtractionResult) -> HeaderInput:
    return HeaderInput(
        customer_name=extraction.customer_name,
        contact_person=extraction.contact_person,
        subject=extraction.subject,
        delivery_date=extraction.delivery_date,
        delivery_place=extraction.delivery_place,
        remarks=extraction.remarks_draft,
        uncertain_fields=list(extraction.header_uncertain_fields),
    )


# ---------------------------------------------------------------------------
# 計算
# ---------------------------------------------------------------------------
def _issue(code: ReviewCode, field: str) -> ReviewIssue:
    return ReviewIssue(code=code, field=field, message=MESSAGES[code])


def calculate_line(
    line: LineInput,
    no: int,
    master: PriceMaster,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> LineResult:
    issues: list[ReviewIssue] = []
    item: Optional[MasterItem] = None
    unit_price: Optional[Decimal] = None
    price_source = None
    name: Optional[str] = None
    spec: Optional[str] = None
    suggestions: list[Suggestion] = []

    # 1) 品目と単価
    if line.manual:
        name = (line.manual_name or "").strip() or None
        spec = (line.manual_spec or "").strip() or None
        if name is None:
            issues.append(_issue(ReviewCode.NAME_MISSING, "name"))
        if _blank(line.manual_unit_price):
            issues.append(_issue(ReviewCode.PRICE_MISSING, "unit_price"))
        else:
            unit_price = parse_price(line.manual_unit_price)
            if unit_price is None:
                issues.append(_issue(ReviewCode.PRICE_INVALID, "unit_price"))
            else:
                price_source = "manual"
    elif not _blank(line.master_code):
        item = master.get(line.master_code)
        if item is None:
            issues.append(_issue(ReviewCode.UNKNOWN_CODE, "name"))
        else:
            name, spec, unit_price, price_source = item.name, item.spec, item.unit_price, "master"
    elif _blank(line.source_name):
        issues.append(_issue(ReviewCode.NAME_MISSING, "name"))
    else:
        issues.append(_issue(ReviewCode.NOT_IN_MASTER, "name"))
        suggestions = [
            Suggestion(code=c.code, name=c.name, spec=c.spec, unit=c.unit, unit_price=c.unit_price)
            for c in master.candidates(line.source_name)
        ]

    # 2) 数量
    quantity: Optional[Decimal] = None
    if _blank(line.quantity):
        issues.append(_issue(ReviewCode.QUANTITY_MISSING, "quantity"))
    else:
        quantity = parse_quantity(line.quantity)
        if quantity is None or quantity <= 0:
            quantity = None
            issues.append(_issue(ReviewCode.QUANTITY_INVALID, "quantity"))

    # 3) 単位（単価表から補わない。違っていたら換算もしない）
    unit = None if _blank(line.unit) else line.unit.strip()
    unit_ok = False
    if unit is None:
        issues.append(_issue(ReviewCode.UNIT_MISSING, "unit"))
    elif item is not None and normalize_unit(unit) != normalize_unit(item.unit):
        issues.append(_issue(ReviewCode.UNIT_MISMATCH, "unit"))
    else:
        unit_ok = True

    # 4) 読み取りの自信
    low_confidence = line.confidence < confidence_threshold or bool(line.uncertain_fields)
    if low_confidence and not line.confirmed:
        issues.append(_issue(ReviewCode.LOW_CONFIDENCE, "row"))

    # 5) 金額（数量・単価・単位がそろったときだけ）
    amount: Optional[Decimal] = None
    if quantity is not None and unit_price is not None and unit_ok:
        amount = round_down_yen(quantity * unit_price)

    return LineResult(
        line_id=line.line_id,
        no=no,
        source_name=line.source_name,
        master_code=item.code if item else None,
        name=name,
        spec=spec,
        quantity_raw=line.quantity,
        quantity=quantity,
        unit=unit,
        master_unit=item.unit if item else None,
        unit_price=unit_price,
        amount=amount,
        price_source=price_source,
        needs_review=bool(issues),
        issues=issues,
        suggestions=suggestions,
        confirmed=line.confirmed,
        low_confidence=low_confidence,
        note=line.note,
    )


def check_header(header: HeaderInput) -> list[ReviewIssue]:
    issues: list[ReviewIssue] = []
    if _blank(header.customer_name):
        issues.append(_issue(ReviewCode.HEADER_MISSING, "customer_name"))
    confirmed = set(header.confirmed_fields)
    for field in header.uncertain_fields:
        if field not in confirmed:
            issues.append(_issue(ReviewCode.HEADER_UNCERTAIN, field))
    return issues


def calculate_estimate(
    request: EstimateRequest,
    master: PriceMaster,
    tax_rate: Decimal,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    max_lines: Optional[int] = None,
) -> EstimateResult:
    if not isinstance(tax_rate, Decimal):
        raise TypeError("税率は Decimal で渡してください")

    lines = [
        calculate_line(line, no, master, confidence_threshold)
        for no, line in enumerate(request.lines, start=1)
    ]
    header_issues = check_header(request.header)
    if not lines:
        header_issues.append(_issue(ReviewCode.NO_LINES, "lines"))
    if max_lines is not None and len(lines) > max_lines:
        header_issues.append(
            ReviewIssue(
                code=ReviewCode.TOO_MANY_LINES,
                field="lines",
                message=f"明細が {len(lines)} 行。書式は {max_lines} 行まで",
            )
        )

    subtotal = sum((l.amount for l in lines if l.amount is not None), Decimal("0"))
    tax = tax_of(subtotal, tax_rate)
    total = subtotal + tax
    # 赤枠の数 = 確かめてほしい箇所の数（1行に複数あれば、その数だけ数える）
    review_count = sum(len(l.issues) for l in lines) + len(header_issues)

    return EstimateResult(
        lines=lines,
        header_issues=header_issues,
        subtotal=subtotal,
        tax_rate=tax_rate,
        tax=tax,
        total=total,
        review_count=review_count,
        complete=review_count == 0,
    )


# ---------------------------------------------------------------------------
# Excel に出す
# ---------------------------------------------------------------------------
def load_map(path: Path) -> TemplateMap:
    return TemplateMap.load(path, LINE_COLUMNS, TOTAL_CELLS)


def export(result: EstimateResult, header: HeaderInput, company: dict, template: Path, tmap: TemplateMap,
           issue_date: date, estimate_no: str) -> tuple[str, bytes]:
    if not result.complete:
        raise ExportError(f"赤枠が {result.review_count} か所残っています。")
    if any(l.amount is None for l in result.lines):
        raise ExportError("金額が決まっていない行があります。")
    w = SheetWriter(template, tmap)
    w.fields({
        "estimate_no": estimate_no,
        "issue_date": issue_date,
        "customer_name": header.customer_name,
        "contact_person": header.contact_person,
        "subject": header.subject,
        "delivery_date": header.delivery_date,
        "delivery_place": header.delivery_place,
        "remarks": header.remarks,
        **{f"company_{k}": v for k, v in company.items() if isinstance(v, str)},
    })
    w.lines(
        [{"no": i + 1, "name": l.name, "spec": l.spec, "quantity": l.quantity, "unit": l.master_unit or l.unit, "unit_price": l.unit_price}
         for i, l in enumerate(result.lines)],
        text_cols=("name", "spec", "unit"),
    )
    w.totals(result.tax_rate)
    name = "_".join(["見積書"] + ([safe_name(header.customer_name)] if safe_name(header.customer_name) else []) + [issue_date.strftime("%Y%m%d")])
    return name + ".xlsx", w.to_bytes()
