"""今ある見積書の書式（.xlsx）に、値と数式を入れて保存する。

- 書式ファイルは読むだけで、上書きしない。出力は新しいファイル（バイト列）として返す。
- 値を入れるのは対応表（template_map.json）にあるセルだけ。罫線・列幅・印刷設定・会社名などは触らない。
- 金額欄には数式を入れる（Excel 上で数量や単価を直したら、合計も直る）。
  数式の端数処理は calculator.py と同じ「1円未満切り捨て」。小数の誤差で1円ずれないよう、
  掛け算の結果を ROUND(…,6) で整えてから ROUNDDOWN する（数量は小数3桁・単価は小数2桁までなので、
  積は小数5桁までに収まり、ROUND(…,6) で値は変わらない）。
- 赤枠（要確認）が残っている計算結果は出力しない。
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.worksheet.worksheet import Worksheet

from .schemas import EstimateResult, HeaderInput

LINE_COLUMNS = ("no", "name", "spec", "quantity", "unit", "unit_price", "amount")
HEADER_FIELDS = ("estimate_no", "issue_date", "customer_name", "contact_person", "subject", "delivery_date", "delivery_place", "remarks")
TOTAL_CELLS = ("subtotal", "tax_rate", "tax", "total")


class ExportError(Exception):
    """画面にそのまま出せる日本語のメッセージを持つ。"""


@dataclass(frozen=True)
class FieldSpec:
    cell: str
    prefix: str = ""
    suffix: str = ""


@dataclass(frozen=True)
class TemplateMap:
    sheet: str
    fields: dict[str, FieldSpec]
    first_row: int
    rows: int
    columns: dict[str, str]
    totals: dict[str, str]
    headline_total: Optional[str]

    @classmethod
    def load(cls, path: str | Path) -> "TemplateMap":
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ExportError(f"書式の対応表（{Path(path).name}）が読めません。") from e
        try:
            fields = {}
            for name, spec in raw.get("fields", {}).items():
                if name not in HEADER_FIELDS:
                    raise ExportError(f"書式の対応表に知らない欄があります: {name}")
                spec = {"cell": spec} if isinstance(spec, str) else spec
                fields[name] = FieldSpec(cell=_cell(spec["cell"]), prefix=spec.get("prefix", ""), suffix=spec.get("suffix", ""))
            lines = raw["lines"]
            columns = {k: _col(v) for k, v in lines["columns"].items()}
            missing = [c for c in LINE_COLUMNS if c not in columns]
            if missing:
                raise ExportError(f"書式の対応表に明細の列がありません: {', '.join(missing)}")
            totals = {k: _cell(raw["totals"][k]) for k in TOTAL_CELLS}
            headline = raw["totals"].get("headline_total")
            first_row, rows = int(lines["first_row"]), int(lines["rows"])
            if first_row < 1 or rows < 1:
                raise ExportError("書式の対応表の明細行の指定が正しくありません。")
            return cls(
                sheet=raw["sheet"],
                fields=fields,
                first_row=first_row,
                rows=rows,
                columns=columns,
                totals=totals,
                headline_total=_cell(headline) if headline else None,
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ExportError("書式の対応表の書き方が正しくありません。") from e

    @property
    def last_row(self) -> int:
        return self.first_row + self.rows - 1


def _cell(ref: str) -> str:
    ref = ref.strip().upper()
    coordinate_from_string(ref)  # 形が正しくなければ ValueError
    return ref


def _col(col: str) -> str:
    col = col.strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}", col):
        raise ValueError(col)
    return col


def _check_writable(ws: Worksheet, ref: str) -> None:
    """結合セルの途中には書けない（体裁が崩れるので止める）。"""
    for rng in ws.merged_cells.ranges:
        if ref in rng and ref != rng.start_cell.coordinate:
            raise ExportError(f"書式のセル {ref} は結合セルの途中です。対応表（template_map.json）を直してください。")


def _put(ws: Worksheet, ref: str, value) -> None:
    _check_writable(ws, ref)
    ws[ref].value = value


def _put_text(ws: Worksheet, ref: str, value: Optional[str]) -> None:
    """お客様名・品名など、注文から来た文字を入れる。"=" などで始まっても数式にはしない（文字として保存）。"""
    _put(ws, ref, value)
    if isinstance(value, str):
        ws[ref].data_type = "s"


def _put_formula(ws: Worksheet, ref: str, formula: str) -> None:
    """このツールが作った金額の数式だけを入れる。"""
    if not formula.startswith("="):
        raise ValueError(formula)
    _put(ws, ref, formula)


def safe_filename(customer: Optional[str], issue_date: date) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "", (customer or "").strip())[:40]
    parts = ["見積書"] + ([name] if name else []) + [issue_date.strftime("%Y%m%d")]
    return "_".join(parts) + ".xlsx"


def export_estimate(
    result: EstimateResult,
    header: HeaderInput,
    template_path: str | Path,
    template_map: TemplateMap,
    issue_date: date,
    estimate_no: str,
) -> bytes:
    if not result.complete:
        raise ExportError(f"赤枠が {result.review_count} か所残っています。すべて確かめてから出力してください。")
    if len(result.lines) > template_map.rows:
        raise ExportError(f"明細が {len(result.lines)} 行あります。書式に入るのは {template_map.rows} 行までです。")
    if any(l.amount is None or l.quantity is None or l.unit_price is None for l in result.lines):
        raise ExportError("金額が決まっていない行があります。")

    template_path = Path(template_path)
    if not template_path.is_file():
        raise ExportError("見積書の書式ファイルが見つかりません。")
    try:
        wb = load_workbook(template_path)
    except Exception as e:  # openpyxl は壊れたファイルで色々な例外を出す
        raise ExportError("見積書の書式ファイルが開けません。") from e
    if template_map.sheet not in wb.sheetnames:
        raise ExportError(f"書式に「{template_map.sheet}」のシートがありません。")
    ws = wb[template_map.sheet]

    # 見出しの欄
    values = {
        "estimate_no": estimate_no,
        "issue_date": issue_date,
        "customer_name": header.customer_name,
        "contact_person": header.contact_person,
        "subject": header.subject,
        "delivery_date": header.delivery_date,
        "delivery_place": header.delivery_place,
        "remarks": header.remarks,
    }
    for name, spec in template_map.fields.items():
        v = values.get(name)
        if isinstance(v, str) or v is None:
            v = (v or "").strip()
            _put_text(ws, spec.cell, f"{spec.prefix}{v}{spec.suffix}" if v else None)
        else:
            _put(ws, spec.cell, v)

    # 明細
    col = template_map.columns
    for i in range(template_map.rows):
        r = template_map.first_row + i
        if i >= len(result.lines):
            for key in LINE_COLUMNS:  # 余った行は空にする（書式に残っていた値を消す）
                _put(ws, f"{col[key]}{r}", None)
            continue
        line = result.lines[i]
        _put(ws, f"{col['no']}{r}", i + 1)
        _put_text(ws, f"{col['name']}{r}", line.name)
        _put_text(ws, f"{col['spec']}{r}", line.spec)
        _put(ws, f"{col['quantity']}{r}", line.quantity)
        _put_text(ws, f"{col['unit']}{r}", line.master_unit or line.unit)  # 単価表の品目は、同じ単位と確かめたうえで単価表の書き方にそろえる
        _put(ws, f"{col['unit_price']}{r}", line.unit_price)
        _put_formula(ws, f"{col['amount']}{r}", f"=ROUNDDOWN(ROUND({col['quantity']}{r}*{col['unit_price']}{r},6),0)")

    # 合計
    t = template_map.totals
    amount_col = col["amount"]
    _put_formula(ws, t["subtotal"], f"=SUM({amount_col}{template_map.first_row}:{amount_col}{template_map.last_row})")
    _put(ws, t["tax_rate"], result.tax_rate)
    _put_formula(ws, t["tax"], f"=ROUNDDOWN(ROUND({t['subtotal']}*{t['tax_rate']},6),0)")
    _put_formula(ws, t["total"], f"={t['subtotal']}+{t['tax']}")
    if template_map.headline_total:
        _put_formula(ws, template_map.headline_total, f"={t['total']}")

    wb.calculation.fullCalcOnLoad = True  # 開いたときに Excel に計算し直させる
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
