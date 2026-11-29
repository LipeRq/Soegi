"""仕事③：お客さんへの点検・交換・更新の案内を、まとめて作る。

材料は会社の台帳（設置・契約の記録、取引先の一覧、案内の決まり）。
- 時期はプログラムが決める：基準の日（設置日・前回点検日など）＋決まりの月数。月末は月末にそろえる。
- 読み取り係に頼むのは、案内状の本文の下書きだけ（数字・金額・約束を書かせない。入っていたら使わない）。
- 日付が無い・読めない記録、決まりの無い種類、台帳に無いお客さん、住所の無いお客さんは赤枠。
  担当者が日付・住所を入れるか、「外す」を選ぶ。
"""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ..core.excel import ExportError
from ..core.periods import add_months, month_end, parse_date
from ..schemas import Issue, LetterResult, NoticeBatch, NoticeRequest, NoticeTarget
from .invoices import Customer

BASES = {"installed_on": "設置日", "last_service_on": "前回点検日", "latest": "設置日か前回点検日の新しい方"}
MSG = {
    "date_missing": "基準の日がない",
    "no_rule": "案内の決まりがない種類",
    "no_customer": "お客さんが台帳にない",
    "address_missing": "住所がない",
    "body_missing": "本文がない",
}


def _issue(code: str, field: str) -> Issue:
    return Issue(code=code, field=field, message=MSG[code])


@dataclass(frozen=True)
class Rule:
    category: str
    interval_months: int
    base: str
    title: str


def _rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def load_rules(path: Path) -> dict[str, Rule]:
    out = {}
    for r in _rows(path):
        if not r.get("category"):
            continue
        months = r.get("interval_months", "")
        base = r.get("base") or "installed_on"
        if not months.isdigit() or int(months) < 1 or base not in BASES:
            raise ValueError(f"案内の決まりが正しくありません: {r}")
        out[r["category"]] = Rule(r["category"], int(months), base, r.get("title") or f"{r['category']}のご案内")
    return out


def load_records(path: Path) -> list[dict]:
    return [r for r in _rows(path) if r.get("id")]


def _base_date(rec: dict, rule: Rule, override: Optional[str]) -> Optional[date]:
    if override:
        return parse_date(override)
    inst, last = parse_date(rec.get("installed_on")), parse_date(rec.get("last_service_on"))
    if rule.base == "installed_on":
        return inst
    if rule.base == "last_service_on":
        return last
    return max((d for d in (inst, last) if d), default=None)


def build(
    req: NoticeRequest,
    records: list[dict],
    customers: dict[str, Customer],
    rules: dict[str, Rule],
    drafter: Callable[[str, str], tuple[Optional[str], Optional[str]]],
) -> tuple[NoticeBatch, list[str]]:
    """対象の一覧と、種類ごとの本文を作る。drafter は本文の下書き係（担当者の本文が無い種類だけ呼ぶ）。"""
    sy, sm = (int(x) for x in req.start_month.split("-"))
    ey, em = (int(x) for x in req.end_month.split("-"))
    start, end = date(sy, sm, 1), month_end(ey, em)
    if end < start:
        raise ValueError("期間の終わりがはじめより前です")
    excluded = set(req.exclude)
    targets: list[NoticeTarget] = []
    problems: list[NoticeTarget] = []
    for rec in records:
        rid = rec["id"]
        cust = customers.get(rec.get("customer_code", ""))
        rule = rules.get(rec.get("category", ""))
        address = (req.addresses.get(rec.get("customer_code", ""), "").strip() or (cust.address if cust else None)) or None
        t = NoticeTarget(
            record_id=rid,
            customer_code=rec.get("customer_code", ""),
            customer_name=cust.name if cust else None,
            honorific=cust.honorific if cust else "様",
            postal=cust.postal if cust else None,
            address=address,
            category=rec.get("category", ""),
            item_name=rec.get("item_name") or None,
            place=rec.get("place") or None,
            base_label=BASES[rule.base] if rule else None,
            title=rule.title if rule else None,
            excluded=rid in excluded,
        )
        if rule is None:
            if not t.excluded:
                t.issues.append(_issue("no_rule", "category"))
            problems.append(t)
            continue
        base = _base_date(rec, rule, req.dates.get(rid))
        if base is None:
            if not t.excluded:
                t.issues.append(_issue("date_missing", "base_date"))
            problems.append(t)
            continue
        due = add_months(base, rule.interval_months)
        t.base_date, t.due_date = base.isoformat(), due.isoformat()
        t.in_window = start <= due <= end
        if not t.in_window:
            continue
        if not t.excluded:
            if cust is None:
                t.issues.append(_issue("no_customer", "customer"))
            elif not address:
                t.issues.append(_issue("address_missing", "address"))
        targets.append(t)

    notes: list[str] = []
    letters: list[LetterResult] = []
    for cat in dict.fromkeys(t.category for t in targets if not t.excluded):
        rule = rules[cat]
        body = (req.letters.get(cat) or "").strip() or None
        if body is None and cat not in req.letters:
            body, note = drafter(cat, rule.title)
            if note:
                notes.append(f"{cat}：{note}")
        issues = [] if body else [_issue("body_missing", "body")]
        letters.append(LetterResult(category=cat, title=rule.title, body=body, count=sum(1 for t in targets if t.category == cat and not t.excluded), issues=issues))

    review = sum(len(t.issues) for t in targets + problems) + sum(len(l.issues) for l in letters)
    active = [t for t in targets if not t.excluded]
    batch = NoticeBatch(
        start=start.isoformat(), end=end.isoformat(), targets=targets, problems=problems, letters=letters,
        review_count=review, complete=review == 0 and bool(active),
    )
    return batch, notes


def _jp(d: date) -> str:
    return f"{d.year}年{d.month}月{d.day}日"


def _set_font(doc: Document, name: str = "游明朝") -> None:
    style = doc.styles["Normal"]
    style.font.name = name
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), name)


def _letters_docx(batch: NoticeBatch, company: dict, issue_date: date) -> bytes:
    doc = Document()
    _set_font(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(25)
    sec.top_margin, sec.bottom_margin = Mm(25), Mm(20)
    bodies = {l.category: l for l in batch.letters}
    active = [t for t in batch.targets if not t.excluded]
    for i, t in enumerate(active):
        p = doc.add_paragraph(_jp(issue_date))
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if t.postal:
            doc.add_paragraph(f"〒{t.postal}")
        doc.add_paragraph(t.address or "")
        name = doc.add_paragraph()
        run = name.add_run(f"{t.customer_name} {t.honorific}")
        run.font.size = Pt(13)
        sender = doc.add_paragraph()
        sender.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for k in ("name", "address", "tel"):
            if company.get(k):
                sender.add_run(("TEL " if k == "tel" else "") + company[k] + "\n")
        title = doc.add_paragraph()
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = title.add_run(t.title or "")
        r.bold = True
        r.font.size = Pt(14)
        doc.add_paragraph(bodies[t.category].body or "")
        due = date.fromisoformat(t.due_date)
        detail = doc.add_paragraph()
        detail.add_run("対象：").bold = True
        detail.add_run(" ".join(x for x in (t.item_name, f"（{t.place}）" if t.place else None) if x) + "\n")
        detail.add_run("目安の時期：").bold = True
        detail.add_run(f"{due.year}年{due.month}月ごろ（{t.base_label} {_jp(date.fromisoformat(t.base_date))} から）")
        if i < len(active) - 1:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _list_xlsx(batch: NoticeBatch) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "送付リスト"
    font = "游ゴシック"
    head = ["〒", "住所", "宛名", "種類", "対象", "目安の時期"]
    widths = [10, 40, 26, 14, 30, 12]
    thin = Side(style="thin", color="808080")
    for i, (h, w) in enumerate(zip(head, widths), start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = Font(name=font, size=10, bold=True)
        c.fill = PatternFill("solid", fgColor="EDEDED")
        c.border = Border(bottom=thin)
        ws.column_dimensions[c.column_letter].width = w
    r = 2
    for t in batch.targets:
        if t.excluded:
            continue
        due = date.fromisoformat(t.due_date)
        for i, v in enumerate([t.postal, t.address, f"{t.customer_name} {t.honorific}", t.category,
                               " ".join(x for x in (t.item_name, t.place) if x), f"{due.year}年{due.month}月"], start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.font = Font(name=font, size=10)
            c.data_type = "s"
            c.alignment = Alignment(vertical="center", shrink_to_fit=i in (2, 5))
        r += 1
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:1"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(batch: NoticeBatch, company: dict, issue_date: date) -> tuple[str, bytes, list[str]]:
    if not batch.complete:
        raise ExportError(f"赤枠が {batch.review_count} か所残っています。")
    stamp = issue_date.strftime("%Y%m%d")
    files = {f"案内状_{stamp}.docx": _letters_docx(batch, company, issue_date), f"送付リスト_{stamp}.xlsx": _list_xlsx(batch)}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return f"案内_{stamp}.zip", buf.getvalue(), list(files)
