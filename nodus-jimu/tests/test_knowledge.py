"""社内の質問のテスト：取り込み・探す・出典の照合・数字の確かめ・伏せる・担当者への確認。"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.knowledge import (
    KnowledgeBase,
    KnowledgeError,
    Section,
    extract_sections,
    mask_personal_info,
    quote_in_text,
    retrieve,
    verify_citations,
)
from app.core.reader import Citation, MockReader, QAAnswer
from app.jobs import qa

SECS = [
    Section("D001", "s01", "就業規則", "有給休暇", "入社して6か月たつと、10日の有給休暇がつきます。届けは3日前までに事務へ出します。"),
    Section("D002", "s01", "見積の決まり", "有効期限", "見積書の有効期限は、発行日から30日です。値引きは5%までです。"),
    Section("D003", "s01", "安全作業の手順", "けがをしたとき", "すぐに現場責任者へ連絡し、必要なら病院へ行く。"),
]


class FixedReader:
    """AIの代わり：決めた答えを返す。"""

    def __init__(self, answer: QAAnswer):
        self.answer_value, self.seen = answer, None

    def answer(self, question, sections):
        self.seen = (question, sections)
        return self.answer_value


def cite(doc, sec, quote):
    return Citation(doc_id=doc, section_id=sec, quote=quote)


# ---------------------------------------------------------------- 取り込み
def test_extract_text_and_markdown():
    md = extract_sections("手順.md", "# 手順\n## 脚立\n天板に乗らない。\n## 溶接\n消火器を置く。\n".encode())
    assert [h for h, _ in md] == ["脚立", "溶接"]
    txt = extract_sections("faq.txt", "作業着\n年に2着です。\n\n駐車場\n北側です。\n".encode("cp932"))
    assert txt == [("作業着", "年に2着です。"), ("駐車場", "北側です。")]


def test_extract_rejects_unknown_and_empty():
    with pytest.raises(KnowledgeError):
        extract_sections("a.exe", b"x")
    with pytest.raises(KnowledgeError):
        extract_sections("a.txt", b"   \n")


def test_extract_office_files(tmp_path: Path):
    from docx import Document
    from openpyxl import Workbook

    d = Document()
    d.add_heading("有給休暇", level=2)
    d.add_paragraph("3日前までに届けます。")
    d.save(tmp_path / "規則.docx")
    assert extract_sections("規則.docx", (tmp_path / "規則.docx").read_bytes()) == [("有給休暇", "3日前までに届けます。")]
    wb = Workbook()
    wb.active.append(["品目", "保証"])
    wb.active.append(["給湯器", "2年"])
    wb.save(tmp_path / "保証.xlsx")
    assert "品目：給湯器、保証：2年" in extract_sections("保証.xlsx", (tmp_path / "保証.xlsx").read_bytes())[0][1]


def test_scanned_pdf_is_not_imported(tmp_path: Path):
    from reportlab.pdfgen import canvas

    p = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(p))
    c.rect(10, 10, 100, 100)  # 文字の無いページ
    c.save()
    with pytest.raises(KnowledgeError):
        extract_sections("scan.pdf", p.read_bytes())


def test_knowledge_base_import_and_remove(tmp_path: Path):
    src = tmp_path / "faq.txt"
    src.write_text("作業着\n年に2着です。\n", encoding="utf-8")
    kb = KnowledgeBase(tmp_path / "kb")
    meta = kb.import_file(src)
    assert meta["id"] == "D001" and kb.sections()[0].key == "D001#s01"
    with pytest.raises(KnowledgeError):
        kb.import_file(src)  # 同じ中身は2回入れない
    assert kb.sections(["別の資料"]) == []
    kb.remove("D001")
    assert kb.sections() == [] and kb.index() == []


# ---------------------------------------------------------------- 探す
def test_retrieve_all_when_small_and_ranked_when_large():
    assert retrieve("有給", SECS) == SECS
    many = SECS + [Section("D9", f"s{i}", "雑", "雑", "関係のない文章です。" * 20) for i in range(50)]
    top = retrieve("見積書の有効期限", many, top_k=3, full_limit=100)
    assert top[0].key == "D002#s01"


# ---------------------------------------------------------------- 照合
def test_quote_must_be_in_the_section():
    assert quote_in_text("有効期限は、発行日から30日です", SECS[1].text)
    assert quote_in_text("有効期限は…30日です", SECS[1].text)
    assert not quote_in_text("有効期限は60日です", SECS[1].text)
    valid, invalid = verify_citations(SECS, [cite("D002", "s01", "有効期限は、発行日から30日です"), cite("D002", "s09", "有効期限"), cite("D001", "s01", "作り話の文です")])
    assert [v["doc_id"] for v in valid] == ["D002"] and invalid == 2


def test_answer_without_valid_citation_is_not_shown():
    r = qa.ask("見積の有効期限は？", SECS, FixedReader(QAAnswer(found=True, answer="60日です。", citations=[cite("D002", "s01", "有効期限は60日です")])))
    assert not r.found and r.answer is None and r.notes == [qa.NOT_FOUND]


def test_numbers_must_come_from_the_cited_section():
    good = qa.ask("見積の有効期限は？", SECS, FixedReader(QAAnswer(found=True, answer="発行日から30日です。", citations=[cite("D002", "s01", "見積書の有効期限は、発行日から30日です")])))
    assert good.found and good.answer == "発行日から30日です。"
    bad = qa.ask("見積の有効期限は？", SECS, FixedReader(QAAnswer(found=True, answer="発行日から45日です。", citations=[cite("D002", "s01", "見積書の有効期限は、発行日から30日です")])))
    assert bad.found and bad.answer is None and qa.NUMBER_NOTE in bad.notes and bad.citations


def test_staff_note_for_safety_even_if_ai_forgets():
    r = qa.ask("けがをしたら？", SECS, FixedReader(QAAnswer(found=True, answer="現場責任者へ連絡します。", citations=[cite("D003", "s01", "すぐに現場責任者へ連絡し")], needs_staff=False)))
    assert qa.STAFF_NOTE in r.notes


def test_personal_info_is_masked_before_sending():
    reader = FixedReader(QAAnswer(found=False))
    r = qa.ask("taro@example.com と 090-1234-5678 と 1234 5678 9012 の件で有給は？", SECS, reader)
    sent = reader.seen[0]
    assert "example.com" not in sent and "090-1234-5678" not in sent and "9012" not in sent
    assert r.masked == 3
    assert mask_personal_info("10日前までに")[1] == 0  # 普通の数字は伏せない


def test_question_length():
    with pytest.raises(qa.QAError):
        qa.ask("", SECS, FixedReader(QAAnswer()))
    with pytest.raises(qa.QAError):
        qa.ask("あ" * 501, SECS, FixedReader(QAAnswer()))


def test_mock_reader_answers_with_exact_sentence(tmp_path: Path):
    r = qa.ask("見積書の有効期限は何日ですか", SECS, MockReader(tmp_path))
    assert r.found and r.citations[0]["doc_id"] == "D002"
    assert quote_in_text(r.citations[0]["quote"], SECS[1].text)
    assert not qa.ask("会社の創業は何年ですか", SECS, MockReader(tmp_path)).found
