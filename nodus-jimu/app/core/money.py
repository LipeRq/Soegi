"""お金と数の扱い（すべての仕事で共通）。

- 金額の計算は Decimal だけで行う（float を使わない）。端数は 1円未満切り捨て。
- 数量・単価は「書式どおりの数」だけを受け付ける。少しでも曖昧なら None（推測しない）。
- 単価表の照合は、正規化した文字の完全一致だけ。似た品目は候補として出すだけで、自動では選ばない。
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

YEN = Decimal("1")
QUANTITY_MAX_DECIMALS = 3   # Excel の数式 ROUND(数量*単価,6) と1円単位で一致させるための上限
PRICE_MAX_DECIMALS = 2

_NUMBER_RE = {
    d: re.compile(r"^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,%d})?$" % d) for d in (QUANTITY_MAX_DECIMALS, PRICE_MAX_DECIMALS)
}
_UNIT_SYNONYMS = {"メートル": "m", "キログラム": "kg", "キロ": "kg", "コ": "個", "ヶ": "個", "ケ": "個"}


def round_down_yen(value: Decimal) -> Decimal:
    return value.quantize(YEN, rounding=ROUND_DOWN)


def tax_of(subtotal: Decimal, rate: Decimal) -> Decimal:
    """消費税は請求書（見積書）1枚につき1回だけ、小計に掛けて切り捨てる。"""
    if not isinstance(subtotal, Decimal) or not isinstance(rate, Decimal):
        raise TypeError("小計と税率は Decimal で渡してください")
    return round_down_yen(subtotal * rate)


def normalize_name(text: Optional[str]) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text).lower()
    s = re.sub(r"(?<=\d)\s*[x*]\s*(?=\d)", "×", s)
    s = re.sub(r"[‐‑‒–—−ｰ]", "-", s)
    return re.sub(r"[\s・]+", "", s)


def normalize_unit(unit: Optional[str]) -> str:
    if not unit:
        return ""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", unit)).lower()
    return _UNIT_SYNONYMS.get(s, s)


def _parse(raw, max_decimals: int, strip_currency: bool = False) -> Optional[Decimal]:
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
    except InvalidOperation:  # pragma: no cover
        return None


def parse_quantity(raw) -> Optional[Decimal]:
    """'20'・'1,200'・'2.5' は数に。'約30'・'30くらい'・'三十' などは None。"""
    return _parse(raw, QUANTITY_MAX_DECIMALS)


def parse_price(raw) -> Optional[Decimal]:
    """単価。先頭の ¥ と末尾の 円 だけは外してよい。"""
    return _parse(raw, PRICE_MAX_DECIMALS, strip_currency=True)


def blank(s) -> bool:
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
    def __init__(self, items: Iterable[MasterItem]):
        self._items: dict[str, MasterItem] = {}
        for item in items:
            if item.code in self._items:
                raise MasterError(f"単価表のコードが重複しています: {item.code}")
            self._items[item.code] = item
        owners: dict[str, set[str]] = {}
        for item in self._items.values():
            for key in self._keys_for(item):
                if key:
                    owners.setdefault(key, set()).add(item.code)
        # 2つ以上の品目に当たる呼び名は「決められない」ので照合に使わない
        self._lookup = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}

    @staticmethod
    def _keys_for(item: MasterItem) -> set[str]:
        keys = {normalize_name(item.code), normalize_name(item.label)}
        keys.update(normalize_name(a) for a in item.aliases)
        return keys

    @classmethod
    def from_csv(cls, path: str | Path) -> "PriceMaster":
        items: list[MasterItem] = []
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            missing = {"code", "name", "unit", "unit_price"} - set(reader.fieldnames or [])
            if missing:
                raise MasterError(f"単価表に必要な列がありません: {', '.join(sorted(missing))}")
            for lineno, row in enumerate(reader, start=2):
                code = (row.get("code") or "").strip()
                if not code:
                    continue
                price = parse_price(row.get("unit_price"))
                if price is None:
                    raise MasterError(f"単価表 {lineno} 行目の単価が数として読めません")
                unit = (row.get("unit") or "").strip()
                if not unit:
                    raise MasterError(f"単価表 {lineno} 行目の単位が空です")
                items.append(
                    MasterItem(
                        code=code,
                        name=(row.get("name") or "").strip(),
                        spec=(row.get("spec") or "").strip(),
                        unit=unit,
                        unit_price=price,
                        category=(row.get("category") or "").strip(),
                        aliases=tuple(a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()),
                    )
                )
        return cls(items)

    @property
    def items(self) -> list[MasterItem]:
        return list(self._items.values())

    def get(self, code: Optional[str]) -> Optional[MasterItem]:
        return self._items.get(code.strip()) if code else None

    def find(self, name: Optional[str]) -> Optional[MasterItem]:
        code = self._lookup.get(normalize_name(name))
        return self._items[code] if code else None

    def candidates(self, name: Optional[str], limit: int = 3, cutoff: float = 0.5) -> list[MasterItem]:
        key = normalize_name(name)
        if not key:
            return []
        scored = {}
        for item in self._items.values():
            best = max((difflib.SequenceMatcher(None, key, k).ratio() for k in self._keys_for(item) if k), default=0.0)
            if best >= cutoff:
                scored[item.code] = best
        return [self._items[c] for c, _ in sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]
