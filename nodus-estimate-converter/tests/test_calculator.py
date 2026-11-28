"""calculator.py の単体テスト。

単価はテストの中で作る一時的な単価表から取る（サンプル単価表の値に依存しない）。
期待値は Decimal の手計算で書き、float は使わない。
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.calculator import (
    DEFAULT_TAX_RATE,
    MasterError,
    PriceMaster,
    calculate_estimate,
    header_from_extraction,
    lines_from_extraction,
    normalize_name,
    parse_price,
    parse_quantity,
)
from app.schemas import (
    EstimateRequest,
    ExtractedItem,
    ExtractionResult,
    HeaderInput,
    LineInput,
    ReviewCode,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

MASTER_CSV = """code,name,spec,unit,unit_price,category,aliases
A-1,硬質塩ビ管 VP,50A 4m,本,2860,配管材,VP管 50A|VP50
A-2,六角ボルト,M12×50,本,48.5,締結部品,ボルト M12×50
A-3,セパレーター,200mm,本,36.25,型枠,セパ 200
A-4,鉄板切板,t6,kg,215,鋼材,
A-5,ナット,M12,個,14,締結部品,共通名
A-6,ナット,M16,個,22,締結部品,共通名
"""


@pytest.fixture()
def master(tmp_path: Path) -> PriceMaster:
    p = tmp_path / "master.csv"
    p.write_text(MASTER_CSV, encoding="utf-8")
    return PriceMaster.from_csv(p)


def header(**kw) -> HeaderInput:
    kw.setdefault("customer_name", "テスト建設株式会社")
    return HeaderInput(**kw)


def line(line_id: str = "L1", **kw) -> LineInput:
    return LineInput(line_id=line_id, **kw)


def calc(master: PriceMaster, lines, hdr=None, **kw):
    return calculate_estimate(EstimateRequest(header=hdr or header(), lines=lines), master, **kw)


# ---------------------------------------------------------------------------
# 単価表
# ---------------------------------------------------------------------------
def test_master_prices_are_decimal(master: PriceMaster):
    item = master.get("A-2")
    assert item is not None
    assert isinstance(item.unit_price, Decimal)
    assert item.unit_price == Decimal("48.5")


def test_sample_master_loads_with_decimal_prices():
    m = PriceMaster.from_csv(DATA_DIR / "price_master.csv")
    assert len(m.items) > 0
    assert all(isinstance(i.unit_price, Decimal) for i in m.items)
    assert all(i.unit for i in m.items)


def test_master_rejects_unreadable_price(tmp_path: Path):
    p = tmp_path / "bad.csv"
    p.write_text("code,name,spec,unit,unit_price\nX-1,品,,本,約100\n", encoding="utf-8")
    with pytest.raises(MasterError):
        PriceMaster.from_csv(p)


def test_master_rejects_duplicate_code(tmp_path: Path):
    p = tmp_path / "dup.csv"
    p.write_text("code,name,spec,unit,unit_price\nX-1,品,,本,100\nX-1,別,,本,200\n", encoding="utf-8")
    with pytest.raises(MasterError):
        PriceMaster.from_csv(p)


def test_find_absorbs_width_and_space_differences(master: PriceMaster):
    found = master.find("ＶＰ管　５０Ａ")
    assert found is not None and found.code == "A-1"
    assert master.find("ボルト M12x50").code == "A-2"
    assert normalize_name("VP管 50A") == normalize_name("ＶＰ管５０Ａ")


def test_find_does_not_guess_similar_names(master: PriceMaster):
    # 似ているが一致しない品名は、照合しない（候補として出すだけ）
    assert master.find("VP管 50A 曲がり") is None
    assert master.find("VP管 65A") is None
    assert master.find("") is None
    assert master.find(None) is None


def test_ambiguous_alias_is_not_matched(master: PriceMaster):
    # 2つの品目に同じ別名がある場合は、どちらとも決めない
    assert master.find("共通名") is None


def test_candidates_are_suggestions_only(master: PriceMaster):
    r = calc(master, [line(source_name="VP管 50A 曲がり", quantity="2", unit="本")])
    l = r.lines[0]
    assert l.needs_review
    assert l.unit_price is None and l.amount is None and l.master_code is None
    assert "A-1" in [s.code for s in l.suggestions]


# ---------------------------------------------------------------------------
# 数の読み取り
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("20", Decimal("20")),
        ("２０", Decimal("20")),
        ("1,200", Decimal("1200")),
        ("2.5", Decimal("2.5")),
        (" 3 ", Decimal("3")),
        ("0.125", Decimal("0.125")),
    ],
)
def test_parse_quantity_valid(raw, expected):
    assert parse_quantity(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "約30", "30くらい", "三十", "1.2345", "-5", "12,34", "10本", "1e3"])
def test_parse_quantity_rejects_ambiguous(raw):
    assert parse_quantity(raw) is None


@pytest.mark.parametrize(
    "raw,expected",
    [("1500", Decimal("1500")), ("¥1,500", Decimal("1500")), ("1500円", Decimal("1500")), ("12.5", Decimal("12.5"))],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "時価", "1500円くらい", "12.345"])
def test_parse_price_rejects_ambiguous(raw):
    assert parse_price(raw) is None


# ---------------------------------------------------------------------------
# 金額・端数処理
# ---------------------------------------------------------------------------
def test_line_amount_and_totals_exact(master: PriceMaster):
    r = calc(
        master,
        [
            line("L1", master_code="A-1", quantity="3", unit="本"),   # 2860 × 3 = 8580
            line("L2", master_code="A-2", quantity="7", unit="本"),   # 48.5 × 7 = 339.5 → 339
        ],
    )
    assert [l.amount for l in r.lines] == [Decimal("8580"), Decimal("339")]
    assert r.subtotal == Decimal("8919")
    assert r.tax == Decimal("891")            # 891.9 → 切り捨て
    assert r.total == Decimal("9810")
    assert r.complete and r.review_count == 0


def test_line_amount_rounds_down_not_half_up(master: PriceMaster):
    # 36.25 × 3 = 108.75 → 四捨五入なら 109、切り捨てで 108
    r = calc(master, [line(master_code="A-3", quantity="3", unit="本")])
    assert r.lines[0].amount == Decimal("108")


def test_decimal_quantity(master: PriceMaster):
    # 数量は小数3桁まで受け付ける。215 × 12.345 = 2654.175 → 2654
    r = calc(master, [line(master_code="A-4", quantity="12.345", unit="kg")])
    assert r.lines[0].amount == Decimal("2654")


def test_tax_rounds_down_once_on_subtotal(master: PriceMaster):
    # 行ごとに税を切り捨てると 4+4=8、小計に1回なら 9
    r = calc(
        master,
        [
            line("L1", master_code="A-2", quantity="1", unit="本"),  # 48
            line("L2", master_code="A-2", quantity="1", unit="本"),  # 48
        ],
    )
    assert r.subtotal == Decimal("96")
    assert r.tax == Decimal("9")
    assert r.total == Decimal("105")


def test_tax_rate_is_parameter(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity="1", unit="本")], tax_rate=Decimal("0.08"))
    assert r.tax_rate == Decimal("0.08")
    assert r.tax == Decimal("228")   # 2860 × 0.08 = 228.8 → 228
    assert r.total == Decimal("3088")


def test_default_tax_rate_is_ten_percent():
    assert DEFAULT_TAX_RATE == Decimal("0.10")


def test_tax_rate_must_be_decimal(master: PriceMaster):
    with pytest.raises(TypeError):
        calc(master, [line(master_code="A-1", quantity="1", unit="本")], tax_rate=0.1)
    with pytest.raises(ValueError):
        calc(master, [line(master_code="A-1", quantity="1", unit="本")], tax_rate=Decimal("1.5"))


def test_money_values_are_decimal(master: PriceMaster):
    r = calc(master, [line(master_code="A-2", quantity="3", unit="本")])
    for v in (r.subtotal, r.tax, r.total, r.lines[0].amount, r.lines[0].unit_price, r.lines[0].quantity):
        assert isinstance(v, Decimal)


def test_json_output_keeps_exact_strings(master: PriceMaster):
    r = calc(master, [line(master_code="A-3", quantity="2", unit="本")])
    data = r.model_dump(mode="json")
    assert data["lines"][0]["unit_price"] == "36.25"
    assert data["subtotal"] == "72"


# ---------------------------------------------------------------------------
# 要確認（推測で埋めない）
# ---------------------------------------------------------------------------
def codes(result_line):
    return {i.code for i in result_line.issues}


def test_unregistered_item_is_flagged_and_excluded(master: PriceMaster):
    r = calc(
        master,
        [
            line("L1", master_code="A-1", quantity="1", unit="本"),
            line("L2", source_name="特注金物 Lアングル", quantity="5", unit="個"),
        ],
    )
    bad = r.lines[1]
    assert bad.needs_review
    assert ReviewCode.NOT_IN_MASTER in codes(bad)
    assert bad.unit_price is None and bad.amount is None
    assert r.subtotal == Decimal("2860")   # 未登録品は小計に入れない
    assert not r.complete
    assert r.review_count == 1


def test_unknown_code_is_flagged(master: PriceMaster):
    r = calc(master, [line(master_code="ZZZ", quantity="1", unit="本")])
    assert ReviewCode.UNKNOWN_CODE in codes(r.lines[0])
    assert r.lines[0].amount is None


def test_missing_quantity_is_flagged(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity=None, unit="本")])
    l = r.lines[0]
    assert ReviewCode.QUANTITY_MISSING in codes(l)
    assert l.quantity is None and l.amount is None


@pytest.mark.parametrize("raw", ["約30", "0", "-2", "たくさん"])
def test_invalid_quantity_is_flagged(master: PriceMaster, raw):
    r = calc(master, [line(master_code="A-1", quantity=raw, unit="本")])
    l = r.lines[0]
    assert ReviewCode.QUANTITY_INVALID in codes(l)
    assert l.quantity is None and l.amount is None


def test_missing_unit_is_not_filled_from_master(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity="2", unit=None)])
    l = r.lines[0]
    assert ReviewCode.UNIT_MISSING in codes(l)
    assert l.unit is None
    assert l.amount is None
    assert l.master_unit == "本"


def test_unit_mismatch_is_flagged_without_conversion(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity="8", unit="m")])
    l = r.lines[0]
    assert ReviewCode.UNIT_MISMATCH in codes(l)
    assert l.amount is None


def test_unit_width_difference_is_not_mismatch(master: PriceMaster):
    r = calc(master, [line(master_code="A-4", quantity="3", unit="ｋｇ")])
    assert not r.lines[0].needs_review
    assert r.lines[0].amount == Decimal("645")


def test_low_confidence_needs_confirmation(master: PriceMaster):
    l1 = line(master_code="A-1", quantity="2", unit="本", confidence=0.4)
    r = calc(master, [l1])
    assert ReviewCode.LOW_CONFIDENCE in codes(r.lines[0])
    assert not r.complete

    r2 = calc(master, [l1.model_copy(update={"confirmed": True})])
    assert not r2.lines[0].needs_review
    assert r2.complete


def test_uncertain_field_needs_confirmation_even_with_high_confidence(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity="2", unit="本", confidence=0.95, uncertain_fields=["quantity"])])
    assert ReviewCode.LOW_CONFIDENCE in codes(r.lines[0])


def test_confidence_threshold_is_parameter(master: PriceMaster):
    l1 = line(master_code="A-1", quantity="2", unit="本", confidence=0.7)
    assert calc(master, [l1], confidence_threshold=0.6).complete
    assert not calc(master, [l1], confidence_threshold=0.8).complete


def test_blank_line_is_flagged(master: PriceMaster):
    r = calc(master, [line()])
    assert {ReviewCode.NAME_MISSING, ReviewCode.QUANTITY_MISSING, ReviewCode.UNIT_MISSING} <= codes(r.lines[0])


def test_manual_item_uses_entered_price(master: PriceMaster):
    r = calc(master, [line(source_name="特注金物", manual=True, manual_name="特注金物", manual_unit_price="1,250", quantity="3", unit="個")])
    l = r.lines[0]
    assert not l.needs_review
    assert l.price_source == "manual"
    assert l.unit_price == Decimal("1250")
    assert l.amount == Decimal("3750")


def test_manual_item_without_price_is_flagged(master: PriceMaster):
    r = calc(master, [line(manual=True, manual_name="特注金物", manual_unit_price="", quantity="3", unit="個")])
    assert ReviewCode.PRICE_MISSING in codes(r.lines[0])
    r2 = calc(master, [line(manual=True, manual_name="特注金物", manual_unit_price="時価", quantity="3", unit="個")])
    assert ReviewCode.PRICE_INVALID in codes(r2.lines[0])
    assert r2.lines[0].amount is None


def test_missing_customer_is_flagged(master: PriceMaster):
    r = calc(master, [line(master_code="A-1", quantity="1", unit="本")], hdr=HeaderInput(customer_name="  "))
    assert ReviewCode.HEADER_MISSING in {i.code for i in r.header_issues}
    assert not r.complete


def test_uncertain_header_field_until_confirmed(master: PriceMaster):
    lines = [line(master_code="A-1", quantity="1", unit="本")]
    r = calc(master, lines, hdr=header(uncertain_fields=["delivery_date"]))
    assert [i.field for i in r.header_issues] == ["delivery_date"]
    r2 = calc(master, lines, hdr=header(uncertain_fields=["delivery_date"], confirmed_fields=["delivery_date"]))
    assert r2.complete


def test_no_lines_is_incomplete(master: PriceMaster):
    r = calc(master, [])
    assert not r.complete
    assert ReviewCode.NO_LINES in {i.code for i in r.header_issues}
    assert r.total == Decimal("0")


def test_too_many_lines(master: PriceMaster):
    lines = [line(f"L{i}", master_code="A-1", quantity="1", unit="本") for i in range(3)]
    r = calc(master, lines, max_lines=2)
    assert ReviewCode.TOO_MANY_LINES in {i.code for i in r.header_issues}
    assert not r.complete


# ---------------------------------------------------------------------------
# 抽出結果 → 行（AIの出力に計算の欄が無いこと）
# ---------------------------------------------------------------------------
def test_extraction_schema_has_no_money_fields():
    forbidden = {"unit_price", "price", "amount", "subtotal", "tax", "total"}
    assert not forbidden & set(ExtractedItem.model_fields)
    assert not forbidden & set(ExtractionResult.model_fields)


def test_money_sent_by_extractor_is_ignored(master: PriceMaster):
    ext = ExtractionResult.model_validate(
        {
            "customer_name": "テスト建設",
            "items": [{"name": "VP管 50A", "quantity": "2", "unit": "本", "confidence": 0.99, "amount": "999999", "unit_price": "1"}],
            "total": "123",
        }
    )
    lines = lines_from_extraction(ext, master)
    r = calculate_estimate(EstimateRequest(header=header_from_extraction(ext), lines=lines), master)
    assert r.lines[0].unit_price == Decimal("2860")
    assert r.lines[0].amount == Decimal("5720")
    assert r.total == Decimal("6292")


def test_lines_from_extraction_matches_only_exact(master: PriceMaster):
    ext = ExtractionResult(
        items=[
            ExtractedItem(name="ＶＰ管 ５０Ａ", quantity="2", unit="本"),
            ExtractedItem(name="VP管 50A 曲がり", quantity="1", unit="個"),
            ExtractedItem(name=None, quantity=None, unit=None, confidence=0.2),
        ]
    )
    lines = lines_from_extraction(ext, master)
    assert [l.master_code for l in lines] == ["A-1", None, None]
    assert lines[0].quantity == "2"         # 文字のまま渡す（変換は計算側）
    assert lines[2].confidence == 0.2
    assert len({l.line_id for l in lines}) == 3
