"""お金・単価表・日付の共通部品のテスト。期待値は Decimal と日付の手計算。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.config import parse_tax_rate
from app.core.money import MasterError, PriceMaster, normalize_name, parse_price, parse_quantity, round_down_yen, tax_of
from app.core.periods import add_months, invoice_period, month_from_phrase, parse_date, window_from_phrase
from app.core.reader import LetterDraft, MockReader, check_letter

MASTER = """code,name,spec,unit,unit_price,category,aliases
A-1,硬質塩ビ管 VP,50A 4m,本,2860,配管材,VP管 50A
A-2,ボルト,M12,本,48.5,締結,共通
A-3,ナット,M12,個,14,締結,共通
"""


@pytest.fixture()
def master(tmp_path: Path) -> PriceMaster:
    p = tmp_path / "m.csv"
    p.write_text(MASTER, encoding="utf-8")
    return PriceMaster.from_csv(p)


@pytest.mark.parametrize("raw,want", [("20", Decimal("20")), ("２０", Decimal("20")), ("1,200", Decimal("1200")), ("2.5", Decimal("2.5"))])
def test_parse_quantity(raw, want):
    assert parse_quantity(raw) == want


@pytest.mark.parametrize("raw", [None, "", "約30", "一式", "1.2345", "-1", "10本"])
def test_parse_quantity_rejects(raw):
    assert parse_quantity(raw) is None


def test_parse_price():
    assert parse_price("¥1,500") == Decimal("1500")
    assert parse_price("12.5円") == Decimal("12.5")
    assert parse_price("時価") is None
    assert parse_price("1.234") is None


def test_round_down_and_tax():
    assert round_down_yen(Decimal("108.75")) == Decimal("108")
    assert tax_of(Decimal("96"), Decimal("0.10")) == Decimal("9")
    assert tax_of(Decimal("2860"), Decimal("0.08")) == Decimal("228")
    with pytest.raises(TypeError):
        tax_of(Decimal("1"), 0.1)


def test_tax_rate_validation():
    assert parse_tax_rate("0.10") == Decimal("0.10")
    for bad in ["NaN", "1", "-0.1", "0.1234567", "abc"]:
        with pytest.raises(ValueError):
            parse_tax_rate(bad)


def test_master_exact_match_only(master: PriceMaster):
    assert master.find("ＶＰ管　５０Ａ").code == "A-1"
    assert master.find("VP管 50A 曲がり") is None
    assert master.find("共通") is None  # 2品目に同じ別名 → 決めない
    assert master.get("A-2").unit_price == Decimal("48.5")
    assert normalize_name("M12x50") == normalize_name("Ｍ１２×５０")


def test_master_rejects_bad_price(tmp_path: Path):
    p = tmp_path / "bad.csv"
    p.write_text("code,name,spec,unit,unit_price\nX,品,,本,約100\n", encoding="utf-8")
    with pytest.raises(MasterError):
        PriceMaster.from_csv(p)


# ---------------------------------------------------------------- 日付
def test_parse_date_strict():
    assert parse_date("2026-11-28") == date(2026, 11, 28)
    assert parse_date("2026/1/5") == date(2026, 1, 5)
    assert parse_date("2026年3月1日") == date(2026, 3, 1)
    for bad in [None, "", "R8.11.28", "11/28", "2026-02-30", "去年の春"]:
        assert parse_date(bad) is None


def test_add_months_clamps_to_month_end():
    assert add_months(date(2016, 1, 31), 1) == date(2016, 2, 29)
    assert add_months(date(2016, 2, 29), 120) == date(2026, 2, 28)
    assert add_months(date(2025, 12, 15), 12) == date(2026, 12, 15)


def test_month_from_phrase():
    today = date(2026, 11, 29)
    assert month_from_phrase("今月の請求書", today) == "2026-11"
    assert month_from_phrase("先月分", today) == "2026-10"
    assert month_from_phrase("11月分", today) == "2026-11"
    assert month_from_phrase("12月分", today) == "2025-12"  # まだ来ていない月は去年
    assert month_from_phrase("2026年3月", today) == "2026-03"
    assert month_from_phrase("ぜんぶ", today) is None
    assert month_from_phrase("先月分", date(2027, 1, 10)) == "2026-12"


def test_window_from_phrase():
    today = date(2026, 11, 29)
    assert window_from_phrase(None, today) == (date(2026, 12, 1), date(2027, 2, 28))
    assert window_from_phrase("来月から3か月", today) == (date(2026, 12, 1), date(2027, 2, 28))
    assert window_from_phrase("今月", today) == (date(2026, 11, 1), date(2026, 11, 30))
    assert window_from_phrase("1月", today) == (date(2027, 1, 1), date(2027, 1, 31))


@pytest.mark.parametrize(
    "month,closing,start,end",
    [
        ("2026-11", "末", date(2026, 11, 1), date(2026, 11, 30)),
        ("2026-11", "20", date(2026, 10, 21), date(2026, 11, 20)),
        ("2026-03", "28", date(2026, 3, 1), date(2026, 3, 28)),  # 2月28日締めの翌日は3月1日
        ("2024-03", "28", date(2024, 2, 29), date(2024, 3, 28)),  # うるう年
        ("2026-01", "25", date(2025, 12, 26), date(2026, 1, 25)),
    ],
)
def test_invoice_period(month, closing, start, end):
    s, e, _ = invoice_period(month, closing)
    assert (s, e) == (start, end)


@pytest.mark.parametrize("closing", ["", "29", "0", "毎週"])
def test_invoice_period_rejects_unknown_closing(closing):
    with pytest.raises(ValueError):
        invoice_period("2026-11", closing)


# ---------------------------------------------------------------- 読み取り係（見本モード）
def test_mock_route(tmp_path: Path):
    r = MockReader(tmp_path)
    assert r.route("今月の請求書をぜんぶ作って").job == "invoices"
    assert r.route("今月の請求書をぜんぶ作って").period_phrase == "今月"
    assert r.route("来月から3か月の点検の案内").job == "notices"
    assert r.route("このFAXの見積").job == "estimate"
    assert r.route("こんにちは").job is None


def test_letter_with_numbers_or_money_is_not_used():
    assert check_letter(LetterDraft(body="点検の時期です。お問い合わせください。"))[0] is not None
    for bad in ["今なら10%引きです。", "点検は5,000円です。", "２年ごとの点検です。", "合計は別途ご案内します。"]:
        body, note = check_letter(LetterDraft(body=bad))
        assert body is None and note
