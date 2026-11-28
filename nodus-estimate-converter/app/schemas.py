"""データの形（Pydantic v2）。

3種類に分ける。
- 抽出結果（Extraction*）: 読み取り係（LLM／見本モード）が返すもの。書かれていた文字をそのまま持つ。
  単価・金額・合計・税の欄は「わざと」持たない。読み取り係に計算させないため。
- 画面からの入力（*Input / EstimateRequest）: 担当者が直した内容。数量や単価は文字のまま受け取り、
  計算側（calculator.py）が Decimal に変換して確かめる。
- 計算結果（LineResult / EstimateResult）: calculator.py だけが作る。金額は Decimal。
"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

HeaderField = Literal["customer_name", "contact_person", "subject", "delivery_date", "delivery_place"]
LineField = Literal["name", "quantity", "unit"]


# ---------------------------------------------------------------------------
# 抽出結果（読み取り係の出力）。計算に使う欄は持たない。
# extra="ignore": 万一、読み取り係が金額などを付けて返しても、ここで捨てる。
# ---------------------------------------------------------------------------
class ExtractedItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Optional[str] = Field(None, description="品名・規格。書かれていたまま。読めなければ null")
    quantity: Optional[str] = Field(None, description="数量。書かれていた文字のまま（例: '20', '約30'）。無ければ null")
    unit: Optional[str] = Field(None, description="単位。書かれていたまま。無ければ null")
    confidence: float = Field(1.0, description="この行を正しく読めた自信（0〜1）。範囲外は ai_extractor.finalize で丸める")
    uncertain_fields: list[LineField] = Field(default_factory=list, description="自信のない欄")
    note: Optional[str] = Field(None, description="行の書き添え（例: 急ぎ）。書かれていたまま")


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    customer_name: Optional[str] = None
    contact_person: Optional[str] = None
    subject: Optional[str] = None
    delivery_date: Optional[str] = None
    delivery_place: Optional[str] = None
    header_uncertain_fields: list[HeaderField] = Field(default_factory=list)
    items: list[ExtractedItem] = Field(default_factory=list)
    remarks_draft: Optional[str] = Field(None, description="備考欄の下書き（金額・数量を含めない）")
    unreadable_notes: list[str] = Field(default_factory=list, description="読めなかった箇所のメモ")


# ---------------------------------------------------------------------------
# 画面からの入力
# ---------------------------------------------------------------------------
class LineInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    line_id: str = Field(..., min_length=1, max_length=64)
    source_name: Optional[str] = Field(None, max_length=200, description="読み取った品名（原文）")
    master_code: Optional[str] = Field(None, max_length=32, description="単価表のコード。未選択なら null")
    manual: bool = Field(False, description="単価表にない品として、品名と単価を手で入れる")
    manual_name: Optional[str] = Field(None, max_length=200)
    manual_spec: Optional[str] = Field(None, max_length=200)
    manual_unit_price: Optional[str] = Field(None, max_length=32, description="手入力の単価（文字のまま）")
    quantity: Optional[str] = Field(None, max_length=32, description="数量（文字のまま）")
    unit: Optional[str] = Field(None, max_length=16)
    confidence: float = Field(1.0, ge=0.0, le=1.0)
    uncertain_fields: list[LineField] = Field(default_factory=list)
    confirmed: bool = Field(False, description="担当者が原本と見比べて「これでよい」とした")
    note: Optional[str] = Field(None, max_length=200)


class HeaderInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    customer_name: Optional[str] = Field(None, max_length=100)
    contact_person: Optional[str] = Field(None, max_length=100)
    subject: Optional[str] = Field(None, max_length=200)
    delivery_date: Optional[str] = Field(None, max_length=100)
    delivery_place: Optional[str] = Field(None, max_length=200)
    remarks: Optional[str] = Field(None, max_length=1000)
    uncertain_fields: list[HeaderField] = Field(default_factory=list)
    confirmed_fields: list[HeaderField] = Field(default_factory=list)


class EstimateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    header: HeaderInput = Field(default_factory=HeaderInput)
    lines: list[LineInput] = Field(default_factory=list, max_length=200)


# ---------------------------------------------------------------------------
# 計算結果（calculator.py だけが作る）
# ---------------------------------------------------------------------------
class ReviewCode(str, Enum):
    NOT_IN_MASTER = "not_in_master"        # 単価表に無い品名（または品目が未選択）
    UNKNOWN_CODE = "unknown_code"          # 指定されたコードが単価表に無い
    NAME_MISSING = "name_missing"          # 品名が読めない・空
    QUANTITY_MISSING = "quantity_missing"  # 数量が無い
    QUANTITY_INVALID = "quantity_invalid"  # 数量が数として読めない・0以下・桁が細かすぎる
    UNIT_MISSING = "unit_missing"          # 単位が無い
    UNIT_MISMATCH = "unit_mismatch"        # 注文の単位と単価表の単位が違う
    PRICE_MISSING = "price_missing"        # 手入力の単価が無い
    PRICE_INVALID = "price_invalid"        # 手入力の単価が数として読めない
    LOW_CONFIDENCE = "low_confidence"      # 読み取りに自信がない（未確認）
    HEADER_MISSING = "header_missing"      # 宛先など必須の欄が空
    HEADER_UNCERTAIN = "header_uncertain"  # 宛先などの読み取りに自信がない（未確認）
    NO_LINES = "no_lines"                  # 明細が1行も無い
    TOO_MANY_LINES = "too_many_lines"      # 書式の明細欄に入りきらない


class ReviewIssue(BaseModel):
    code: ReviewCode
    field: str
    message: str


class Suggestion(BaseModel):
    code: str
    name: str
    spec: str
    unit: str
    unit_price: Decimal


class LineResult(BaseModel):
    line_id: str
    no: int
    source_name: Optional[str]
    master_code: Optional[str]
    name: Optional[str]
    spec: Optional[str]
    quantity_raw: Optional[str]
    quantity: Optional[Decimal]
    unit: Optional[str]
    master_unit: Optional[str]
    unit_price: Optional[Decimal]
    amount: Optional[Decimal]
    price_source: Optional[Literal["master", "manual"]]
    needs_review: bool
    issues: list[ReviewIssue]
    suggestions: list[Suggestion] = Field(default_factory=list)
    confirmed: bool = False
    low_confidence: bool = False
    note: Optional[str] = None


class EstimateResult(BaseModel):
    lines: list[LineResult]
    header_issues: list[ReviewIssue]
    subtotal: Decimal
    tax_rate: Decimal
    tax: Decimal
    total: Decimal
    review_count: int
    complete: bool
