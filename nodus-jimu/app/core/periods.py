"""日付の計算（すべての仕事で共通）。読み取り係には日付を計算させない。

- 「今月」「先月」「11月分」「来月から3か月」などの言葉を、決まった手順で日付にする。
- 締め日ごとの請求期間、点検・交換の時期（設置日＋何か月）もここで決める。
- 月末の扱い：1月31日の1か月後は2月28日（29日）。月の日数を超えるときは月末にそろえる。
"""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta
from typing import Optional

_KANJI = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}


def _relative_month(s: str, today: date) -> Optional[tuple[int, int]]:
    for words, delta in ((("先々月", "前々月"), -2), (("先月", "前月"), -1), (("今月",), 0), (("再来月",), 2), (("来月",), 1)):
        if any(w in s for w in words):
            return shift_month(today.year, today.month, delta)
    return None


def _num(s: str) -> Optional[int]:
    s = unicodedata.normalize("NFKC", s)
    if s.isdigit():
        return int(s)
    return _KANJI.get(s)


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    d = add_months(date(year, month, 1), delta)
    return d.year, d.month


def parse_date(raw: Optional[str]) -> Optional[date]:
    """'2026-11-28'・'2026/11/28'・'2026年11月28日' だけを日付にする。それ以外は None（推測しない）。"""
    if not raw:
        return None
    s = unicodedata.normalize("NFKC", str(raw)).strip()
    m = re.fullmatch(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def month_from_phrase(phrase: Optional[str], today: date) -> Optional[str]:
    """請求の対象月（'YYYY-MM'）。言葉が無い・分からないときは None。

    「N月」だけのときは、今月以前ならことし、今月より後なら去年とみなす（請求は過ぎた月に対して作るため）。
    """
    if not phrase:
        return None
    s = unicodedata.normalize("NFKC", phrase)
    if rel := _relative_month(s, today):
        y, m = rel
    elif mm := re.search(r"(\d{4})年(\d{1,2})月", s):
        y, m = int(mm.group(1)), int(mm.group(2))
    elif mm := re.search(r"(\d{1,2})月", s):
        m = int(mm.group(1))
        y = today.year if m <= today.month else today.year - 1
    else:
        return None
    if not 1 <= m <= 12:
        return None
    return f"{y:04d}-{m:02d}"


def default_window(today: date) -> tuple[date, date]:
    """案内の時期の初期値：来月から3か月。"""
    y, m = shift_month(today.year, today.month, 1)
    ey, em = shift_month(y, m, 2)
    return date(y, m, 1), month_end(ey, em)


def window_from_phrase(phrase: Optional[str], today: date) -> Optional[tuple[date, date]]:
    """案内を出す対象の期間（はじめの日, 終わりの日）。

    言葉が無ければ「来月から3か月」。言葉があるのに分からないときは None（勝手に別の期間にしない）。
    """
    if not phrase:
        return default_window(today)
    s = unicodedata.normalize("NFKC", phrase)
    length = 1
    if mm := re.search(r"から(\d+|[一二三四五六七八九十]+)(?:か月|ヶ月|カ月)", s):
        n = _num(mm.group(1))
        if n is None or not 1 <= n <= 12:
            return None
        length = n
    if rel := _relative_month(s, today):
        y, m = rel
    elif mm := re.search(r"(\d{4})年(\d{1,2})月", s):
        y, m = int(mm.group(1)), int(mm.group(2))
    elif mm := re.search(r"(\d{1,2})月", s):
        m = int(mm.group(1))
        y = today.year if m >= today.month else today.year + 1  # 案内はこれからの月に対して出す
    else:
        return None
    if not 1 <= m <= 12:
        return None
    ey, em = shift_month(y, m, length - 1)
    return date(y, m, 1), month_end(ey, em)


def invoice_period(month: str, closing_day: str) -> tuple[date, date, str]:
    """締め日ごとの請求期間。closing_day は '末' か 1〜28 の数。

    例：2026-11 で 20日締め → 2026-10-21〜2026-11-20。末締め → 2026-11-01〜2026-11-30。
    """
    y, m = (int(x) for x in month.split("-"))
    c = unicodedata.normalize("NFKC", str(closing_day or "")).strip()
    if c in {"末", "月末", "31"}:
        return date(y, m, 1), month_end(y, m), "月末締め"
    if not c.isdigit() or not 1 <= int(c) <= 28:
        raise ValueError(f"締め日が分かりません: {closing_day!r}")
    d = int(c)
    py, pm = shift_month(y, m, -1)
    return date(py, pm, d) + timedelta(days=1), date(y, m, d), f"{d}日締め"
