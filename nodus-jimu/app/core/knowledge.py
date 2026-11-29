"""会社の資料（知識）：取り込み・探す・出典の照合。

- 取り込み：PDF・Word・Excel・テキストを文字にし、節に分けて [資料ID#節ID] の番号を付けて保存する。
  文字が取れないもの（スキャン・手書き）は取り込まず、理由を返す（読み取ってから人が確かめて入れる）。
- 探す：資料が少なければ全部を渡す。多ければ、質問と文字の並び（2文字ずつ）が似ている節を選ぶ。
- 照合：AIの出典（どの資料のどの節の、どの文か）を本文と照合し、合わないものは捨てる。
  答えの中の数字は、出典の節に書かれているものだけを認める（AIに計算させない・作らせない）。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import shutil
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

SECTION_CHARS = 900          # 1節のおおよその長さ（これを超えたら分ける）
FULL_CONTEXT_CHARS = 80_000  # 資料の合計がこれ以下なら、探さずに全部をAIに渡す（キャッシュで安くなる）
TOP_K = 12
SUPPORTED = {".pdf", ".docx", ".xlsx", ".txt", ".md", ".csv"}


class KnowledgeError(ValueError):
    """画面・コマンドにそのまま出せる日本語のメッセージ。"""


@dataclass(frozen=True)
class Section:
    doc_id: str
    section_id: str
    title: str      # 資料の名前
    heading: str    # 節の見出し（無ければ「ページ3」など）
    text: str

    @property
    def key(self) -> str:
        return f"{self.doc_id}#{self.section_id}"


# ---------------------------------------------------------------------------
# 文字にする
# ---------------------------------------------------------------------------
def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "euc-jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise KnowledgeError("文字コードが分からず読めませんでした。")


def _chunk(heading: str, lines: list[str]) -> list[tuple[str, str]]:
    """見出しと行を、SECTION_CHARS ごとの節に分ける（行の途中では切らない）。"""
    out: list[tuple[str, str]] = []
    buf: list[str] = []
    size = 0
    part = 1
    for line in lines:
        line = line.rstrip()
        if not line.strip():
            if buf and buf[-1] != "":
                buf.append("")
            continue
        if size + len(line) > SECTION_CHARS and buf:
            out.append((heading if part == 1 else f"{heading}（続き{part - 1}）", "\n".join(buf).strip()))
            buf, size, part = [], 0, part + 1
        buf.append(line)
        size += len(line)
    if "".join(buf).strip():
        out.append((heading if part == 1 else f"{heading}（続き{part - 1}）", "\n".join(buf).strip()))
    return out


def _from_markdown(text: str, title: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading, lines = title, []
    for line in text.splitlines():
        m = re.match(r"^#{1,4}\s+(.+)$", line)
        if m:
            sections += _chunk(heading, lines)
            heading, lines = m.group(1).strip(), []
        else:
            lines.append(line)
    return sections + _chunk(heading, lines)


def _from_plain(text: str, title: str) -> list[tuple[str, str]]:
    """段落の先頭が短い1行（「1. 有給休暇」「■ 遅刻」など）なら、それを見出しにする。"""
    sections: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", text):
        lines = [l for l in para.splitlines() if l.strip()]
        if not lines:
            continue
        first = lines[0].strip()
        if len(lines) > 1 and len(first) <= 30 and not first.endswith("。"):
            sections += _chunk(first.strip("■□●・#【】 　"), lines[1:])
        else:
            sections += _chunk(title, lines)
    return sections


def _from_docx(data: bytes, title: str) -> list[tuple[str, str]]:
    from docx import Document

    doc = Document(io.BytesIO(data))
    sections: list[tuple[str, str]] = []
    heading, lines = title, []
    for p in doc.paragraphs:
        style = (p.style.name if p.style is not None else "") or ""
        if (style.lower().startswith("heading") or style.startswith("見出し")) and p.text.strip():
            sections += _chunk(heading, lines)
            heading, lines = p.text.strip(), []
        else:
            lines.append(p.text)
    sections += _chunk(heading, lines)
    for i, table in enumerate(doc.tables, start=1):
        rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
        sections += _chunk(f"{title}の表{i}", rows)
    return sections


def _from_pdf(data: bytes, title: str) -> list[tuple[str, str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    sections: list[tuple[str, str]] = []
    total = 0
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        total += len(text.strip())
        sections += _chunk(f"{i}ページ", text.splitlines())
    if total < 20:
        raise KnowledgeError("PDFから文字が取れませんでした（スキャンや画像のPDF）。読み取ってから、確かめて入れてください。")
    return sections


def _from_rows(rows: list[list[str]], heading: str) -> list[tuple[str, str]]:
    rows = [[str(c).strip() if c is not None else "" for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    head, body = rows[0], rows[1:]
    lines = ["、".join(f"{h or f'列{j + 1}'}：{v}" for j, (h, v) in enumerate(zip(head, r)) if v) for r in body] if body else [" | ".join(head)]
    return _chunk(heading, lines)


def _from_xlsx(data: bytes, title: str) -> list[tuple[str, str]]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sections: list[tuple[str, str]] = []
    for ws in wb.worksheets:
        sections += _from_rows([list(r) for r in ws.iter_rows(values_only=True)], f"{title}（{ws.title}）")
    return sections


def extract_sections(filename: str, data: bytes) -> list[tuple[str, str]]:
    ext = Path(filename).suffix.lower()
    title = Path(filename).stem
    if ext not in SUPPORTED:
        raise KnowledgeError(f"{ext or 'この種類'} の資料は取り込めません（PDF・Word・Excel・テキスト）。")
    if ext == ".pdf":
        sections = _from_pdf(data, title)
    elif ext == ".docx":
        sections = _from_docx(data, title)
    elif ext == ".xlsx":
        sections = _from_xlsx(data, title)
    elif ext == ".csv":
        sections = _from_rows(list(csv.reader(io.StringIO(_decode(data)))), title)
    elif ext == ".md":
        sections = _from_markdown(_decode(data), title)
    else:
        sections = _from_plain(_decode(data), title)
    sections = [(h, t) for h, t in sections if t.strip()]
    if not sections:
        raise KnowledgeError("資料から文字が取れませんでした。")
    return sections


# ---------------------------------------------------------------------------
# 保存と読み出し
# ---------------------------------------------------------------------------
class KnowledgeBase:
    """data/companies/<会社>/knowledge/ に、資料ごとの JSON と元のファイルを置く。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.docs_dir = self.root / "docs"
        self.files_dir = self.root / "files"

    def _index_path(self) -> Path:
        return self.root / "index.json"

    def index(self) -> list[dict]:
        p = self._index_path()
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []

    def _save_index(self, items: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._index_path().write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def import_file(self, path: Path, title: Optional[str] = None, now: Optional[datetime] = None) -> dict:
        path = Path(path)
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        items = self.index()
        if any(i["sha256"] == sha for i in items):
            raise KnowledgeError(f"{path.name} はもう取り込んであります。")
        sections = extract_sections(path.name, data)
        doc_id = f"D{max((int(i['id'][1:]) for i in items), default=0) + 1:03d}"
        title = title or path.stem
        doc = {
            "id": doc_id,
            "title": title,
            "file": path.name,
            "sha256": sha,
            "imported_at": (now or datetime.now()).isoformat(timespec="seconds"),
            "sections": [{"id": f"s{i:02d}", "heading": h, "text": t} for i, (h, t) in enumerate(sections, start=1)],
        }
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        (self.docs_dir / f"{doc_id}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        shutil.copy(path, self.files_dir / f"{doc_id}{path.suffix.lower()}")
        meta = {k: doc[k] for k in ("id", "title", "file", "sha256", "imported_at")} | {"sections": len(doc["sections"]), "chars": sum(len(t) for _, t in sections)}
        self._save_index(items + [meta])
        return meta

    def remove(self, doc_id: str) -> None:
        items = self.index()
        if not any(i["id"] == doc_id for i in items):
            raise KnowledgeError(f"{doc_id} は見つかりません。")
        (self.docs_dir / f"{doc_id}.json").unlink(missing_ok=True)
        for f in self.files_dir.glob(f"{doc_id}.*"):
            f.unlink()
        self._save_index([i for i in items if i["id"] != doc_id])

    def sections(self, allowed_titles: Optional[list[str]] = None) -> list[Section]:
        """取り込んだ節をすべて返す。allowed_titles があれば、その資料（名前かファイル名）だけ。"""
        out: list[Section] = []
        for meta in self.index():
            if allowed_titles and meta["title"] not in allowed_titles and meta["file"] not in allowed_titles:
                continue
            doc = json.loads((self.docs_dir / f"{meta['id']}.json").read_text(encoding="utf-8"))
            out += [Section(doc["id"], s["id"], doc["title"], s["heading"], s["text"]) for s in doc["sections"]]
        return out


# ---------------------------------------------------------------------------
# 探す（文字2つずつの並びで似ている節を選ぶ。日本語は単語の区切りが無いため）
# ---------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"[\s、。・「」『』（）()【】:：,，.．!?！？]+", "", unicodedata.normalize("NFKC", s or "").lower())


def bigrams(s: str) -> list[str]:
    s = _norm(s)
    return [s[i:i + 2] for i in range(len(s) - 1)] if len(s) > 1 else ([s] if s else [])


def retrieve(question: str, sections: list[Section], top_k: int = TOP_K, full_limit: int = FULL_CONTEXT_CHARS) -> list[Section]:
    """資料が少なければ全部。多ければ BM25（文字2つずつ）で上位の節。"""
    if sum(len(s.text) for s in sections) <= full_limit:
        return list(sections)
    q = Counter(bigrams(question))
    if not q:
        return []
    docs = [Counter(bigrams(f"{s.title} {s.heading} {s.text}")) for s in sections]
    n = len(docs)
    avg = sum(sum(d.values()) for d in docs) / max(n, 1)
    df = Counter(t for d in docs for t in d)
    k1, b = 1.5, 0.75
    scores = []
    for i, d in enumerate(docs):
        dl = sum(d.values())
        sc = 0.0
        for t in q:
            if t in d:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                sc += idf * d[t] * (k1 + 1) / (d[t] + k1 * (1 - b + b * dl / avg))
        scores.append((sc, i))
    ranked = [sections[i] for sc, i in sorted(scores, key=lambda x: (-x[0], x[1])) if sc > 0][:top_k]
    return ranked


def docs_text(sections: list[Section]) -> str:
    """AIに渡す資料の本文。[資料ID#節ID] で箇所を指せるようにする。"""
    by_doc: dict[str, list[Section]] = {}
    for s in sections:
        by_doc.setdefault(s.doc_id, []).append(s)
    blocks = []
    for doc_id, secs in by_doc.items():
        blocks.append("\n".join([f"### 資料 {doc_id}：{secs[0].title}"] + [f"[{s.key}] {s.heading}\n{s.text}" for s in secs]))
    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# 照合
# ---------------------------------------------------------------------------
MIN_QUOTE = 8  # 引用は8文字以上（見出しや短い言葉だけでは照合を通さない）


def _match_norm(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).rstrip("。．.")


def quote_in_text(quote: str, text: str) -> bool:
    q = _match_norm(quote)
    if len(q) < MIN_QUOTE:
        return False
    t = _match_norm(text)
    if q in t:
        return True
    parts = [p for p in re.split(r"…|\.\.\.", q) if len(p) >= 4]  # 「…」で省いた引用は、各部分が順に含まれていればよい
    if len(parts) < 2:
        return False
    pos = 0
    for p in parts:
        i = t.find(p, pos)
        if i < 0:
            return False
        pos = i + len(p)
    return True


def verify_citations(sections: list[Section], citations) -> tuple[list[dict], int]:
    """出典を本文と照合する。存在しない資料・節・文は捨てる。（照合できた出典, 捨てた数）"""
    by_key = {s.key: s for s in sections}
    valid, invalid, seen = [], 0, set()
    for c in citations or []:
        s = by_key.get(f"{c.doc_id}#{c.section_id}")
        if s is None or not quote_in_text(c.quote, s.text):
            invalid += 1
            continue
        if s.key in seen:
            continue
        seen.add(s.key)
        valid.append({"doc_id": s.doc_id, "section_id": s.section_id, "title": s.title, "heading": s.heading, "quote": c.quote.strip()})
    return valid, invalid


# 漢数字の数（「十日」「三回」「二週間」など。単位が続くものだけを数として見る）
_KANJI_NUM = re.compile(r"[〇一二三四五六七八九十百千万]+(?=(?:日|か月|ヶ月|カ月|年|回|時間|分|秒|週間|週|人|名|円|枚|本|個|件|台|着|社|歳|割|階|%|％))")  # 「一度」「一番」は言い回しなので数に入れない


def numbers_in(s: str) -> set[str]:
    """数字（算用数字と、単位の付いた漢数字）を文字のまま取り出す。計算や変換はしない。"""
    t = unicodedata.normalize("NFKC", s or "").replace(",", "")
    return set(re.findall(r"\d+(?:\.\d+)?", t)) | set(_KANJI_NUM.findall(t))


def unsupported_numbers(answer: str, cited: list[Section]) -> set[str]:
    """答えの中の数字のうち、出典の節に（同じ書き方で）書かれていないもの。"""
    found = set().union(*(numbers_in(s.text) for s in cited)) if cited else set()
    return numbers_in(answer) - found


# ---------------------------------------------------------------------------
# 伏せる・注意を添える
# ---------------------------------------------------------------------------
_MASKS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "［メール］"),
    (re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "［番号］"),          # マイナンバー・カード番号らしいもの
    (re.compile(r"(?<!\d)0\d{1,4}[-(（ ]?\d{1,4}[-)） ]?\d{3,4}(?!\d)"), "［電話番号］"),
]


def mask_personal_info(text: str) -> tuple[str, int]:
    """AIに送る前に、メール・電話番号・12桁の番号らしい文字を伏せる。（伏せた文, 伏せた数）"""
    s = unicodedata.normalize("NFKC", text)
    count = 0
    for rx, label in _MASKS:
        s, n = rx.subn(label, s)
        count += n
    return s, count


_STAFF_RE = re.compile(r"けが|怪我|ケガ|切り傷|血|やけど|火傷|体調|発熱|熱が|頭痛|倒れ|転落|墜落|感電|薬品|危な|事故|労災|給料|給与|賃金|残業代|割増|解雇|クビ|退職金|在留|ビザ|ハラスメント|セクハラ|パワハラ")


def needs_staff(*texts: str) -> bool:
    return any(_STAFF_RE.search(t or "") for t in texts)


# ---------------------------------------------------------------------------
# 見本モードの答え（AIを使わない）
# ---------------------------------------------------------------------------
def mock_answer(question: str, sections: list[Section]):
    """渡された節の中から、質問と文字の並びがいちばん重なる1文を、そのまま答えにする（言い換えない）。"""
    from .reader import Citation, QAAnswer

    q = set(bigrams(question))
    best = (0.0, None, "")
    for s in sections:
        for sent in re.split(r"(?<=[。！？])|\n", s.text):
            sent = sent.strip()
            if len(_match_norm(sent)) < MIN_QUOTE:
                continue
            grams = set(bigrams(f"{s.heading} {sent}"))
            score = len(q & grams) / (len(q) ** 0.5 + 1)
            if score > best[0]:
                best = (score, s, sent)
    score, s, sent = best
    if s is None or score < 1.0:
        return QAAnswer(found=False)
    return QAAnswer(found=True, answer=sent, citations=[Citation(doc_id=s.doc_id, section_id=s.section_id, quote=sent)])
