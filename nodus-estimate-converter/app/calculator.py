"""単価表との照合・金額の確定計算・要確認の判定。

金額に関わる計算はすべてここで、Decimal で行う（float を使わない）。
- 行の金額 = 数量 × 単価 を 1円未満切り捨て
- 消費税   = 小計 × 税率 を 1円未満切り捨て（請求書単位で1回だけ端数処理）
- 合計     = 小計 + 消費税

推測で埋めない:
- 単価表に無い品名は単価を入れず、要確認（赤枠）にする。似た品目は「候補」として出すだけで自動では選ばない。
- 数量・単位が無い／数として読めない場合も、要確認にする。単位を単価表から補うこともしない。
"""
from __future__ import annotations

import csv
import difflib
import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable, Optional

from .schemas import (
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

YEN = Decimal("1")
DEFAULT_TAX_RATE = Decimal("0.10")
DEFAULT_CONFIDENCE_THRESHOLD = 0.8

# 数量は小数3桁まで、単価は小数2桁まで（Excel 側の数式と1円単位で一致させるための上限）
QUANTITY_MAX_DECIMALS = 3
PRICE_MAX_DECIMALS = 2

_NUMBER_RE = {
    decimals: re.compile(r"^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.(\d{1,%d}))?$" % decimals)
    for decimals in (QUANTITY_MAX_DECIMALS, PRICE_MAX_DECIMALS)
}

MESSAGES: dict[ReviewCode, str] = {
    ReviewCode.NOT_IN_MASTER: "単価表にない品名です。一覧から品目を選ぶか、「単価表にない品」を選んで単価を入れてください。",
    ReviewCode.UNKNOWN_CODE: "選ばれた品目が単価表に見つかりません。もう一度選んでください。",
    ReviewCode.NAME_MISSING: "品名が入っていません。品目を選んでください。不要な行なら削除してください。",
    ReviewCode.QUANTITY_MISSING: "数量が書かれていません。原本を確かめて入れてください。",
    ReviewCode.QUANTITY_INVALID: "数量が数として読めません。原本を確かめて数字で入れてください。",
    ReviewCode.UNIT_MISSING: "単位が書かれていません。原本を確かめて入れてください。",
    ReviewCode.UNIT_MISMATCH: "注文の単位が単価表の単位と違います。単価表の単位に直した数量を入れてください。",
    ReviewCode.PRICE_MISSING: "単価が入っていません。単価を入れてください。",
    ReviewCode.PRICE_INVALID: "単価が数として読めません。数字で入れてください。",
    ReviewCode.LOW_CONFIDENCE: "読み取りに自信がない行です。原本と見比べて、正しければ「確認した」を押してください。",
    ReviewCode.HEADER_MISSING: "宛先（お客様名）が入っていません。",
    ReviewCode.HEADER_UNCERTAIN: "読み取りに自信がありません。原本と見比べて確かめてください。",
    ReviewCode.NO_LINES: "明細が1行もありません。",
    ReviewCode.TOO_MANY_LINES: "明細が書式の行数を超えています。",
}

_UNIT_SYNONYMS = {
    "メートル": "m",
    "キログラム": "kg",
    "キロ": "kg",
    "コ": "個",
    "ヶ": "個",
    "ケ": "個",
}


# ---------------------------------------------------------------------------
# 文字の正規化
# ---------------------------------------------------------------------------
def normalize_name(text: Optional[str]) -> str:
    """照合用に品名をそろえる（全角半角・空白・大文字小文字・掛け算記号の違いだけを吸収する）。"""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text).lower()
    s = re.sub(r"(?<=\d)\s*[x*]\s*(?=\d)", "×", s)
    s = re.sub(r"[‐‑‒–—−ｰ]", "-", s)
    s = re.sub(r"[\s・]+", "", s)
    return s


def normalize_unit(unit: Optional[str]) -> str:
    if not unit:
        return ""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", unit)).lower()
    return _UNIT_SYNONYMS.get(s, s)


def _parse_decimal(raw: Optional[str], max_decimals: int, strip_currency: bool = False) -> Optional[Decimal]:
    """書式どおりの数だけを Decimal にする。少しでも曖昧なら None（推測しない）。"""
    if raw is None:
        return None
    s = unicodedata.normalize("NFKC", str(raw)).strip()
    if strip_currency:
        s = re.sub(r"^[¥\\]\s*", "", s)
        s = re.sub(r"\s*円$", "", s)
    if not s or not _NUMBER_RE[max_decimals].match(s):
        return None
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:  # pragma: no cover - 正規表現で弾いているため通常は起きない
        return None


def parse_quantity(raw: Optional[str]) -> Optional[Decimal]:
    """数量の文字を Decimal にする。'約30'・'30くらい'・'三十' などは None。"""
    return _parse_decimal(raw, QUANTITY_MAX_DECIMALS)


def parse_price(raw: Optional[str]) -> Optional[Decimal]:
    """手入力の単価を Decimal にする。先頭の ¥ と末尾の 円 だけは外してよい。"""
    return _parse_decimal(raw, PRICE_MAX_DECIMALS, strip_currency=True)


def _blank(s: Optional[str]) -> bool:
    return s is None or not str(s).strip()


# ---------------------------------------------------------------------------
# 単価表
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MasterItem:
    code: str
    name: str
    spec: str
    unit: str
    unit_price: Decimal
    category: str
    aliases: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return f"{self.name} {self.spec}".strip()


class MasterError(ValueError):
    pass


class PriceMaster:
    """単価表。照合は「正規化した文字の完全一致」だけ。あいまい一致で単価を入れることはしない。"""

    def __init__(self, items: Iterable[MasterItem]):
        self._items: dict[str, MasterItem] = {}
        for item in items:
            if item.code in self._items:
                raise MasterError(f"単価表のコードが重複しています: {item.code}")
            self._items[item.code] = item

        # 照合キー → コード。2つ以上の品目に当たるキーは「決められない」ので使わない。
        owners: dict[str, set[str]] = {}
        for item in self._items.values():
            for key in self._keys_for(item):
                if key:
                    owners.setdefault(key, set()).add(item.code)
        self._lookup = {key: next(iter(codes)) for key, codes in owners.items() if len(codes) == 1}

    @staticmethod
    def _keys_for(item: MasterItem) -> set[str]:
        keys = {normalize_name(item.code), normalize_name(item.label)}
        keys.update(normalize_name(a) for a in item.aliases)
        return keys

    @classmethod
    def from_csv(cls, path: str | Path) -> "PriceMaster":
        path = Path(path)
        items: list[MasterItem] = []
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            required = {"code", "name", "unit", "unit_price"}
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise MasterError(f"単価表に必要な列がありません: {', '.join(sorted(missing))}")
            for lineno, row in enumerate(reader, start=2):
                code = (row.get("code") or "").strip()
                if not code:
                    continue
                price = parse_price(row.get("unit_price"))
                if price is None:
                    raise MasterError(f"単価表 {lineno} 行目の単価が数として読めません: {row.get('unit_price')!r}")
                unit = (row.get("unit") or "").strip()
                if not unit:
                    raise MasterError(f"単価表 {lineno} 行目の単位が空です")
                aliases = tuple(a.strip() for a in (row.get("aliases") or "").split("|") if a.strip())
                items.append(
                    MasterItem(
                        code=code,
                        name=(row.get("name") or "").strip(),
                        spec=(row.get("spec") or "").strip(),
                        unit=unit,
                        unit_price=price,
                        category=(row.get("category") or "").strip(),
                        aliases=aliases,
                    )
                )
        return cls(items)

    @property
    def items(self) -> list[MasterItem]:
        return list(self._items.values())

    def get(self, code: Optional[str]) -> Optional[MasterItem]:
        if not code:
            return None
        return self._items.get(code.strip())

    def find(self, name: Optional[str]) -> Optional[MasterItem]:
        """品名（原文）から品目を探す。完全一致（正規化後）だけ。見つからなければ None。"""
        key = normalize_name(name)
        if not key:
            return None
        code = self._lookup.get(key)
        return self._items[code] if code else None

    def candidates(self, name: Optional[str], limit: int = 3, cutoff: float = 0.5) -> list[MasterItem]:
        """似た品目の候補（画面で選んでもらうためだけに使う。自動では選ばない）。"""
        key = normalize_name(name)
        if not key:
            return []
        scored: dict[str, float] = {}
        for item in self._items.values():
            best = max(
                (difflib.SequenceMatcher(None, key, k).ratio() for k in self._keys_for(item) if k),
                default=0.0,
            )
            if best >= cutoff:
                scored[item.code] = best
        ranked = sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
        return [self._items[code] for code, _ in ranked]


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


def round_down_yen(value: Decimal) -> Decimal:
    return value.quantize(YEN, rounding=ROUND_DOWN)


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
    tax_rate: Decimal = DEFAULT_TAX_RATE,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    max_lines: Optional[int] = None,
) -> EstimateResult:
    if not isinstance(tax_rate, Decimal):
        raise TypeError("税率は Decimal で渡してください")
    if tax_rate < 0 or tax_rate >= 1:
        raise ValueError("税率は 0 以上 1 未満で指定してください")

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
                message=f"明細が {len(lines)} 行あります。書式に入るのは {max_lines} 行までです。行をまとめるか削除してください。",
            )
        )

    subtotal = sum((l.amount for l in lines if l.amount is not None), Decimal("0"))
    tax = round_down_yen(subtotal * tax_rate)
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
