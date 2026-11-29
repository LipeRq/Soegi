"""AIの使った量と、会社ごとの月の上限。

- 1回呼ぶごとに、トークン数と「料金の目安（円）」を会社のデータベースに残す。
- 料金の目安は data/prices.json（ドル／100万トークン）と為替の目安から計算する。実際の請求額とは違うことがある。
- 月の上限を超えたら、AIを使う操作だけを止める（台帳から作る仕事など、AIを使わない操作は止めない）。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

from .llm import AIError, LLM, Part, Usage
from .store import Store, User

log = logging.getLogger(__name__)
MILLION = Decimal(1_000_000)
CENT = Decimal("0.01")


class PriceTable:
    def __init__(self, path: Path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        self.yen_per_usd = Decimal(str(raw["yen_per_usd"]))
        self.models: dict[str, dict[str, Decimal]] = {
            name: {k: Decimal(str(v)) for k, v in p.items()} for name, p in raw["models"].items()
        }
        if not self.models:
            raise ValueError("prices.json にモデルがありません")
        # 知らないモデルは、いちばん高い値段で数える（上限を甘くしないため）
        self.fallback = max(self.models.values(), key=lambda p: (p["input"], p["output"]))

    def price(self, model: str) -> dict[str, Decimal]:
        p = self.models.get(model)
        if p is None:
            log.warning("prices.json に無いモデル %s。いちばん高い値段で数えます", model)
            return self.fallback
        return p

    def cost_yen(self, usage: Usage) -> Decimal:
        p = self.price(usage.model)
        usd = (
            Decimal(usage.input_tokens) * p["input"]
            + Decimal(usage.output_tokens) * p["output"]
            + Decimal(usage.cache_read_tokens) * p.get("cache_read", p["input"])
            + Decimal(usage.cache_write_tokens) * p.get("cache_write", p["input"])
        ) / MILLION
        return (usd * self.yen_per_usd).quantize(CENT, rounding=ROUND_HALF_UP)


def month_of(now: datetime) -> str:
    return now.strftime("%Y-%m")


class MeteredLLM:
    """会社・社員・スキルにひもづけて呼び、使った量を残す。上限を超えていたら呼ばない。"""

    def __init__(self, inner: LLM, store: Store, prices: PriceTable, cap_yen: Optional[Decimal], user: Optional[User],
                 skill_id: Optional[str], now: datetime):
        self.inner, self.store, self.prices, self.cap_yen = inner, store, prices, cap_yen
        self.user, self.skill_id, self.now = user, skill_id, now
        self.provider, self.model = inner.provider, inner.model

    def check_cap(self) -> None:
        if self.cap_yen is not None and self.store.month_cost(month_of(self.now)) >= self.cap_yen:
            raise AIError("今月の使用量の上限に達しました。管理者に連絡してください。")

    def call_json(self, system: str, parts: list[Part], schema: dict, name: str) -> tuple[str, Usage]:
        self.check_cap()
        text, usage = self.inner.call_json(system, parts, schema, name)
        self.store.add_usage(month_of(self.now), self.user, self.skill_id, usage.provider, usage.model, usage.input_tokens,
                             usage.output_tokens, usage.cache_read_tokens, usage.cache_write_tokens, self.prices.cost_yen(usage), now=self.now)
        return text, usage


def cap_status(store: Store, cap_yen: Optional[Decimal], now: datetime) -> dict:
    used = store.month_cost(month_of(now))
    if cap_yen is None or cap_yen <= 0:
        return {"used_yen": str(used), "cap_yen": None, "level": "ok"}
    level = "over" if used >= cap_yen else "near" if used * 10 >= cap_yen * 8 else "ok"
    return {"used_yen": str(used), "cap_yen": str(cap_yen), "level": level}
