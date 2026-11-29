"""型④：社内の質問。会社の資料だけを根拠に答え、出典を付ける。

- 質問は、AIに送る前に個人情報らしい文字を伏せる（会社の設定で切り替え）。
- AIの出典は本文と照合し、照合できた出典が1つも無ければ答えを出さない（「資料に見当たりません」）。
- 答えの中の数字が出典の節に無ければ、答えの文は出さず、出典だけを示す（数字を作らせない）。
- 安全・けが・給与・雇用などに関わるときは「担当者に確認」を必ず添える（AIの判断に加え、プログラムでも見る）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..core.knowledge import Section, mask_personal_info, needs_staff, retrieve, unsupported_numbers, verify_citations

MAX_QUESTION = 500
NOT_FOUND = "資料に見当たりませんでした。担当者に聞いてください。"
STAFF_NOTE = "大事なことなので、担当者にも確認してください。"
NUMBER_NOTE = "答えの数字が資料と合わなかったので、資料の該当箇所だけを示します。原文で確かめてください。"


class QAError(ValueError):
    pass


@dataclass
class QAResult:
    found: bool
    answer: Optional[str]
    citations: list[dict]
    notes: list[str]
    masked: int
    invalid_citations: int
    searched_sections: int

    def public(self) -> dict:
        return {"found": self.found, "answer": self.answer, "citations": self.citations, "notes": self.notes, "masked": self.masked}


def ask(question: str, sections: list[Section], reader, mask: bool = True) -> QAResult:
    q = (question or "").strip()
    if not q:
        raise QAError("質問を書いてください。")
    if len(q) > MAX_QUESTION:
        raise QAError(f"質問は{MAX_QUESTION}文字までにしてください。")
    sent, masked = mask_personal_info(q) if mask else (q, 0)
    found_sections = retrieve(sent, sections)
    if not found_sections:
        return QAResult(False, None, [], [NOT_FOUND], masked, 0, 0)
    raw = reader.answer(sent, found_sections)
    valid, invalid = verify_citations(found_sections, raw.citations)
    if not raw.found or not valid:
        return QAResult(False, None, [], [NOT_FOUND], masked, invalid, len(found_sections))

    cited = [s for s in found_sections if any(c["doc_id"] == s.doc_id and c["section_id"] == s.section_id for c in valid)]
    answer, notes = (raw.answer or "").strip() or None, []
    if answer is None or unsupported_numbers(answer, cited):
        answer = None
        notes.append(NUMBER_NOTE)
    if raw.needs_staff or needs_staff(q, raw.answer or ""):
        notes.append(STAFF_NOTE)
    return QAResult(True, answer, valid, notes, masked, invalid, len(found_sections))
