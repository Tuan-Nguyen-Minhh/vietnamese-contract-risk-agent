"""Parser DOCX văn bản luật, dùng khi `laws/raw/<slug>.docx` tồn tại."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from docx import Document

from src.retrieval.parse_html import parse_law_docx

LAW = "54/2010/QH12"


def test_parse_law_docx_articles_and_clauses_verbatim(tmp_path: Path) -> None:
    path = tmp_path / "mini.docx"
    doc = Document()
    doc.add_paragraph("Điều 1. Phạm vi điều chỉnh")
    doc.add_paragraph("1. Nội dung khoản một.")
    doc.add_paragraph("2. Nội dung khoản hai.")
    doc.add_paragraph("")
    doc.add_paragraph("Điều 2. Thẩm quyền")
    doc.add_paragraph("1. Nội dung khoản một Điều 2.")
    doc.add_paragraph("2. Nội dung khoản hai Điều 2.")
    doc.save(str(path))

    parsed = parse_law_docx(path, LAW)

    assert parsed.law == LAW
    assert [a.article for a in parsed.articles] == ["1", "2"]
    assert parsed.articles[0].title == "Phạm vi điều chỉnh"
    assert parsed.articles[0].text == "1. Nội dung khoản một.\n2. Nội dung khoản hai."
    assert [c.clause for c in parsed.articles[0].clauses] == ["1", "2"]
    assert [c.text for c in parsed.articles[0].clauses] == [
        "Nội dung khoản một.",
        "Nội dung khoản hai.",
    ]
    assert parsed.articles[1].title == "Thẩm quyền"
    assert parsed.articles[1].text == "1. Nội dung khoản một Điều 2.\n2. Nội dung khoản hai Điều 2."
    assert [c.text for c in parsed.articles[1].clauses] == [
        "Nội dung khoản một Điều 2.",
        "Nội dung khoản hai Điều 2.",
    ]


def test_parse_law_docx_normalizes_legacy_d_latin_article_marker(tmp_path: Path) -> None:
    path = tmp_path / "legacy-d.docx"
    doc = Document()
    doc.add_paragraph("Ðiều 1. Căn cứ hủy phán quyết trọng tài")
    doc.add_paragraph("1. Nội dung khoản.")
    doc.save(str(path))

    parsed = parse_law_docx(path, LAW)

    assert [a.article for a in parsed.articles] == ["1"]
    assert parsed.articles[0].title == "Căn cứ hủy phán quyết trọng tài"
    assert parsed.articles[0].text == "1. Nội dung khoản."


def test_parse_law_docx_reads_amendment_note_from_word_footnotes_xml(tmp_path: Path) -> None:
    source = tmp_path / "mini.docx"
    doc = Document()
    doc.add_paragraph("Điều 1. Phạm vi điều chỉnh")
    doc.add_paragraph("1. Nội dung khoản.")
    doc.save(str(source))

    footnote = (
        '<w:footnote w:id="1">'
        "<w:p><w:r><w:t>Điều 1 được sửa đổi theo quy định tại "
        "Luật số 99/2025/QH15, có hiệu lực kể từ ngày 01 tháng 7 năm 2025."
        "</w:t></w:r></w:p>"
        "</w:footnote>"
    )
    footnotes_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"{footnote}"
        "</w:footnotes>"
    ).encode()

    with_footnote = tmp_path / "mini-with-footnote.docx"
    source_copy = tmp_path / "mini-copy.docx"
    shutil.copyfile(source, source_copy)
    with zipfile.ZipFile(source_copy) as zin, zipfile.ZipFile(with_footnote, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("word/footnotes.xml", footnotes_xml)

    parsed = parse_law_docx(with_footnote, LAW)

    assert len(parsed.notes) == 1
    note = parsed.notes[0]
    assert note.article == "1"
    assert note.kind == "amended"
    assert note.amending_law == "99/2025/QH15"
    assert note.effective_date is not None
    assert note.effective_date.isoformat() == "2025-07-01"
    assert note.raw.startswith("[1] Điều 1 được sửa đổi")
    assert all("99/2025/QH15" not in a.text for a in parsed.articles)
