"""会社の書式（.xlsx）に値と数式を入れる共通の部品。

- 書式ファイルは読むだけで上書きしない。対応表（*.map.json）にあるセルだけに書く。
- 注文や台帳から来た文字は、"=" で始まっても数式にしない（文字として保存）。
- 数式はこのツールが作ったものだけ（金額・小計・税・合計）。端数は calculator と同じ1円未満切り捨て。
  掛け算の結果を ROUND(…,6) で整えてから ROUNDDOWN する（数量は小数3桁・単価は小数2桁までなので値は変わらない）。
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet


class ExportError(Exception):
    """画面にそのまま出せる日本語のメッセージ。"""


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

    @property
    def last_row(self) -> int:
        return self.first_row + self.rows - 1

    @classmethod
    def load(cls, path: Path, line_columns: tuple[str, ...], total_cells: tuple[str, ...]) -> "TemplateMap":
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            fields = {}
            for name, spec in raw.get("fields", {}).items():
                spec = {"cell": spec} if isinstance(spec, str) else spec
                fields[name] = FieldSpec(_cell(spec["cell"]), spec.get("prefix", ""), spec.get("suffix", ""))
            columns = {k: _col(v) for k, v in raw["lines"]["columns"].items()}
            missing = [c for c in line_columns if c not in columns]
            totals = {k: _cell(v) for k, v in raw["totals"].items()}
            missing += [k for k in total_cells if k not in totals]
            first_row, rows = int(raw["lines"]["first_row"]), int(raw["lines"]["rows"])
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            raise ExportError(f"書式の対応表（{Path(path).name}）が正しくありません。") from e
        if missing:
            raise ExportError(f"書式の対応表に足りない欄があります: {', '.join(missing)}")
        if first_row < 1 or rows < 1:
            raise ExportError("書式の対応表の明細行の指定が正しくありません。")
        return cls(raw["sheet"], fields, first_row, rows, columns, totals)


def _cell(ref: str) -> str:
    ref = ref.strip().upper()
    coordinate_from_string(ref)
    return ref


def _col(col: str) -> str:
    col = col.strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}", col):
        raise ValueError(col)
    return col


class SheetWriter:
    def __init__(self, template_path: Path, tmap: TemplateMap):
        if not Path(template_path).is_file():
            raise ExportError("書式ファイルが見つかりません。")
        try:
            self.wb: Workbook = load_workbook(template_path)
        except Exception as e:  # 壊れたファイルで色々な例外が出る
            raise ExportError("書式ファイルが開けません。") from e
        if tmap.sheet not in self.wb.sheetnames:
            raise ExportError(f"書式に「{tmap.sheet}」のシートがありません。")
        self.ws: Worksheet = self.wb[tmap.sheet]
        self.map = tmap

    def _check(self, ref: str) -> None:
        for rng in self.ws.merged_cells.ranges:
            if ref in rng and ref != rng.start_cell.coordinate:
                raise ExportError(f"書式のセル {ref} は結合セルの途中です。対応表を直してください。")

    def value(self, ref: str, v: Any) -> None:
        """数・日付・空欄を入れる。"""
        if isinstance(v, str):
            raise TypeError("文字は text() で入れてください")
        self._check(ref)
        self.ws[ref].value = v

    def text(self, ref: str, v: Optional[str]) -> None:
        """注文・台帳から来た文字を入れる。"=" で始まっても数式にしない。"""
        self._check(ref)
        self.ws[ref].value = v
        if isinstance(v, str):
            self.ws[ref].data_type = "s"

    def formula(self, ref: str, f: str) -> None:
        if not f.startswith("="):
            raise ValueError(f)
        self._check(ref)
        self.ws[ref].value = f

    def fields(self, values: dict[str, Any]) -> None:
        for name, spec in self.map.fields.items():
            v = values.get(name)
            if isinstance(v, str) or v is None:
                v = (v or "").strip()
                self.text(spec.cell, f"{spec.prefix}{v}{spec.suffix}" if v else None)
            else:
                self.value(spec.cell, v)

    def lines(self, rows: list[dict[str, Any]], text_cols: tuple[str, ...], amount_formula: bool = True) -> None:
        """明細を入れる。金額の列は 数量×単価 の数式（切り捨て）にする。"""
        if len(rows) > self.map.rows:
            raise ExportError(f"明細が {len(rows)} 行あります。書式に入るのは {self.map.rows} 行までです。")
        col = self.map.columns
        for i in range(self.map.rows):
            r = self.map.first_row + i
            if i >= len(rows):
                for c in col.values():
                    self.text(f"{c}{r}", None)
                continue
            for key, c in col.items():
                if key == "amount" and amount_formula:
                    self.formula(f"{c}{r}", f"=ROUNDDOWN(ROUND({col['quantity']}{r}*{col['unit_price']}{r},6),0)")
                elif key in text_cols:
                    self.text(f"{c}{r}", rows[i].get(key))
                else:
                    self.value(f"{c}{r}", rows[i].get(key))

    def totals(self, tax_rate: Decimal, headline: Optional[str] = "headline_total") -> None:
        t, amount = self.map.totals, self.map.columns["amount"]
        self.formula(t["subtotal"], f"=SUM({amount}{self.map.first_row}:{amount}{self.map.last_row})")
        self.value(t["tax_rate"], tax_rate)
        self.formula(t["tax"], f"=ROUNDDOWN(ROUND({t['subtotal']}*{t['tax_rate']},6),0)")
        self.formula(t["total"], f"={t['subtotal']}+{t['tax']}")
        if headline and headline in t:
            self.formula(t[headline], f"={t['total']}")

    def to_bytes(self) -> bytes:
        self.wb.calculation.fullCalcOnLoad = True
        buf = io.BytesIO()
        self.wb.save(buf)
        return buf.getvalue()


def safe_name(s: Optional[str], limit: int = 40) -> str:
    return re.sub(r'[\\/:*?"<>|\r\n\t]', "", (s or "").strip())[:limit]
