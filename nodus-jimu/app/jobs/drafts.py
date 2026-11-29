"""型⑤⑥：文書の下書き（求人原稿・問い合わせへの返信）。

AIは文を書くだけ。書いた文は、このプログラムで確かめてから画面に出す。
- 数字（給与・時間・日付・金額・日数）は、メモ・問い合わせ・会社の資料に書かれているものだけ。
  無い数字が入っていたら赤枠（AIが計算したり作ったりした数字を、そのまま出さない）。
- 求人原稿：年齢・性別などで応募を制限する言い方は赤枠（担当者が言い換える）。書かれていない欄は空のまま赤枠。
- 返信：資料やメモに無い約束（無料・値引き・返金など）は赤枠。出典は本文と照合し、照合できないものは外す。
- 赤枠は、担当者が直すか「確認した」を押すと消える（年齢・性別の言い方は、言い換えるまで消えない）。
"""
from __future__ import annotations

import io
import re
import unicodedata
from typing import Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from ..core.excel import ExportError, safe_name
from ..core.knowledge import _KANJI_NUM, Section, mask_personal_info, needs_staff, numbers_in, verify_citations
from ..schemas import DraftIssue, JobPostDraft, JobPostRequest, JobPostResult, ReplyRequest, ReplyResult

MAX_MEMO = 3000
MAX_INQUIRY = 6000

# ------------------------------------------------------------------ 求人原稿
JOB_FIELDS: list[tuple[str, str, bool]] = [  # (欄, 見出し, 必ず要るか)
    ("job_title", "職種", True),
    ("employment", "雇用形態", True),
    ("wage", "給与", True),
    ("hours", "勤務時間", True),
    ("holidays", "休日", True),
    ("location", "勤務地", True),
    ("requirements", "応募資格", False),
    ("benefits", "待遇・福利厚生", False),
    ("description", "仕事内容", True),
    ("appeal", "PRの文", False),
]
JOB_LABELS = {k: label for k, label, _ in JOB_FIELDS}
FIELD_LIMITS = {"description": 800, "appeal": 400}

# 年齢・性別・国籍などで応募をしぼる言い方（雇用対策法・男女雇用機会均等法で原則できない）。言い換えるまで消えない
_LIMIT_RE = re.compile(
    r"男性のみ|女性のみ|男性限定|女性限定|男性歓迎|女性歓迎|男性向け|女性向け|男子|女子|主婦|主夫|ＯＬ|OL歓迎|"
    r"若い|若手|若者|ヤング|シニア限定|中高年不可|"
    r"[0-9０-９]+\s*[歳才]\s*(?:まで|以下|未満|位まで|くらいまで)|[0-9０-９]{2}\s*代(?!目)|"
    r"日本人のみ|日本人限定|国籍|容姿|独身|既婚"
)
LIMIT_MSG = "年齢・性別などで応募をしぼる言い方は、法律で原則できません。言い換えてください。"
# メモ・資料に無ければ書いてはいけない待遇（書かれていない約束）
_PERK_RE = re.compile(r"賞与|ボーナス|昇給|手当|残業なし|残業ゼロ|残業少なめ|寮|社宅|交通費|退職金|資格取得支援|週休2日|週休二日|完全週休|有給|社会保険|研修")
PERK_MSG = "メモ・資料に無い待遇です。直すか、確かめて「確認した」。"
MISSING_MSG = "メモに書かれていません。分かれば入れてください。"
NUMBER_MSG = "メモ・資料に無い数字があります。直すか、確かめて「確認した」。"


def _norm(s: Optional[str]) -> str:
    return unicodedata.normalize("NFKC", s or "").strip()


def clean(v: Optional[str], limit: int) -> Optional[str]:
    v = (v or "").strip()
    return v[:limit] if v else None


def finalize_job_post(raw: JobPostDraft) -> JobPostDraft:
    """AIの下書きの後始末（空白を除く・長すぎる欄を切る）。値は作らない。"""
    return JobPostDraft(**{k: clean(getattr(raw, k), FIELD_LIMITS.get(k, 200)) for k, _, _ in JOB_FIELDS})


def foreign_numbers(text: Optional[str], sources: list[str]) -> list[str]:
    """文の中の数字のうち、元の文（メモ・資料など）に書かれていないもの。並びは文の中の順。計算や変換はしない。"""
    found = set().union(*(numbers_in(s) for s in sources)) if sources else set()
    t = unicodedata.normalize("NFKC", text or "").replace(",", "")
    ordered = re.findall(r"\d+(?:\.\d+)?", t) + _KANJI_NUM.findall(t)
    return [n for n in dict.fromkeys(ordered) if n not in found]


def limiting_words(text: Optional[str]) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in _LIMIT_RE.finditer(_norm(text))))


def check_job_post(req: JobPostRequest, doc_texts: list[str]) -> JobPostResult:
    sources = [req.memo, *doc_texts]
    issues: list[DraftIssue] = []
    for key, label, required in JOB_FIELDS:
        v = getattr(req.draft, key)
        if not (v or "").strip():
            if required:
                issues.append(DraftIssue(code="missing", field=key, message=MISSING_MSG))
            continue
        words = limiting_words(v)
        if words:
            issues.append(DraftIssue(code="limiting", field=key, message=LIMIT_MSG, words=words))
        if key not in req.confirmed:
            nums = foreign_numbers(v, sources)
            if nums:
                issues.append(DraftIssue(code="number", field=key, message=NUMBER_MSG, words=nums))
            allowed = "\n".join(_norm(x) for x in sources)
            perks = [w for w in dict.fromkeys(m.group(0) for m in _PERK_RE.finditer(_norm(v))) if w not in allowed]
            if perks:
                issues.append(DraftIssue(code="perk", field=key, message=PERK_MSG, words=perks))
    title = (req.draft.job_title or "").strip()
    return JobPostResult(issues=issues, review_count=len(issues), complete=not issues, title=f"求人：{title}" if title else "求人原稿")


def _font(doc: Document, name: str = "游明朝") -> None:
    style = doc.styles["Normal"]
    style.font.name = name
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), name)


def export_job_post(req: JobPostRequest, result: JobPostResult, company: dict) -> tuple[str, bytes]:
    """求人原稿（Word）。赤枠が残っていれば作らない。"""
    if not result.complete:
        raise ExportError(f"赤枠が {result.review_count} か所残っています。")
    d = req.draft
    doc = Document()
    _font(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(22)
    sec.top_margin, sec.bottom_margin = Mm(20), Mm(18)
    head = doc.add_paragraph()
    head.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = head.add_run(f"{d.job_title or ''} 募集")
    r.bold = True
    r.font.size = Pt(16)
    if company.get("name"):
        p = doc.add_paragraph(company["name"])
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for key, label, _ in JOB_FIELDS:
        v = getattr(d, key)
        if key in ("description", "appeal") or not v:
            continue
        cells = table.add_row().cells
        cells[0].text, cells[1].text = label, v
        cells[0].width, cells[1].width = Mm(32), Mm(134)
    for key in ("description", "appeal"):
        v = getattr(d, key)
        if v:
            p = doc.add_paragraph()
            p.add_run(JOB_LABELS[key]).bold = True
            doc.add_paragraph(v)
    buf = io.BytesIO()
    doc.save(buf)
    name = f"求人原稿_{safe_name(d.job_title) or '下書き'}.docx"
    return name, buf.getvalue()


# ------------------------------------------------------------------ 問い合わせへの返信
_PROMISE_RE = re.compile(r"無料|無償|値引|割引|おまけ|サービスいたします|返金|返品|交換いたします|取り替えいたします|弁償|補償|保証いたします|必ず|確実に|お約束")
PROMISE_MSG = "資料・指示に無い約束の言葉です。直すか、確かめて「確認した」。"
REPLY_NUMBER_MSG = "問い合わせ・指示・資料に無い数字があります。直すか、確かめて「確認した」。"
REPLY_FIELDS = {"subject": "件名", "body": "本文"}
STAFF_NOTE = "大事な内容なので、送る前に責任者にも見てもらってください。"
CITATION_NOTE = "根拠として示された箇所のうち、資料と合わないものは外しました。"


def check_reply(req: ReplyRequest, sections: list[Section]) -> ReplyResult:
    cited, invalid = verify_citations(sections, req.draft.citations)
    texts = {s.key: s.text for s in sections}
    for c in cited:
        c["text"] = texts[f"{c['doc_id']}#{c['section_id']}"]
    cited_text = [c["text"] for c in cited]
    issues: list[DraftIssue] = []
    for key in ("subject", "body"):
        v = getattr(req.draft, key)
        if not (v or "").strip():
            if key == "body":
                issues.append(DraftIssue(code="missing", field=key, message="本文がありません。"))
            continue
        if key in req.confirmed:
            continue
        nums = foreign_numbers(v, [req.inquiry, req.memo, *cited_text])
        if nums:
            issues.append(DraftIssue(code="number", field=key, message=REPLY_NUMBER_MSG, words=nums))
        allowed = _norm(req.memo) + "\n" + "\n".join(_norm(t) for t in cited_text)
        words = [w for w in dict.fromkeys(m.group(0) for m in _PROMISE_RE.finditer(_norm(v))) if w not in allowed]
        if words:
            issues.append(DraftIssue(code="promise", field=key, message=PROMISE_MSG, words=words))
    notes = []
    if req.draft.needs_staff or needs_staff(req.inquiry, req.draft.body or ""):
        notes.append(STAFF_NOTE)
    if invalid:
        notes.append(CITATION_NOTE)
    subject = (req.draft.subject or "").strip()
    return ReplyResult(issues=issues, citations=cited, invalid_citations=invalid, notes=notes, review_count=len(issues), complete=not issues,
                       title=f"返信：{subject[:30]}" if subject else "問い合わせ返信")


def reply_text(req: ReplyRequest, result: ReplyResult, company: dict) -> dict:
    """送る形（件名と本文＋署名）。赤枠が残っていれば作らない。"""
    if not result.complete:
        raise ExportError(f"赤枠が {result.review_count} か所残っています。")
    sign = [x for x in (company.get("name"), company.get("address"), f"TEL {company['tel']}" if company.get("tel") else None) if x]
    body = (req.draft.body or "").rstrip()
    if sign:
        body += "\n\n" + "\n".join(["――――――――――", *sign])
    return {"subject": (req.draft.subject or "").strip(), "body": body}


def mask(text: str, on: bool) -> str:
    return mask_personal_info(text)[0] if on else text
