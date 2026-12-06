"""Parser HTML văn bản luật (văn bản giả dùng cho test)."""

import unicodedata
from pathlib import Path

import pytest

from src.retrieval.parse_html import parse_law_html

RAW = Path(__file__).parent.parent / "fixtures" / "laws_pipeline" / "raw"
LAW = "01/2026/TEST"


@pytest.fixture(scope="module")
def parsed():  # type: ignore[no-untyped-def]
    html = (RAW / "01-2026-test.html").read_text(encoding="utf-8")
    return parse_law_html(html, LAW)


def by_no(parsed, no):  # type: ignore[no-untyped-def]
    return next(a for a in parsed.articles if a.article == no)


def test_article_numbers(parsed) -> None:  # type: ignore[no-untyped-def]
    assert [a.article for a in parsed.articles] == ["1", "2", "3", "4", "5", "5a"]
    assert parsed.law == LAW
    assert parsed.detected_law == "01/2026/TEST"
    assert by_no(parsed, "2").title == "Điều giả số hai"


def test_clauses_and_points(parsed) -> None:  # type: ignore[no-untyped-def]
    a2 = by_no(parsed, "2")
    assert [c.clause for c in a2.clauses] == ["1", "2", "3"]
    c2 = a2.clauses[1].text.split("\n")
    assert "a) Điểm giả a;" in c2
    assert "đ) Điểm giả đ." in c2


def test_article_without_clauses(parsed) -> None:  # type: ignore[no-untyped-def]
    a1 = by_no(parsed, "1")
    assert a1.clauses == []
    assert a1.text != ""


def test_all_text_nfc(parsed) -> None:  # type: ignore[no-untyped-def]
    for a in parsed.articles:
        assert unicodedata.is_normalized("NFC", a.text)
        assert unicodedata.is_normalized("NFC", a.title)
    assert "hợp đồng giả" in by_no(parsed, "3").text


def test_dieu_nay_does_not_open_article(parsed) -> None:  # type: ignore[no-untyped-def]
    assert len(parsed.articles) == 6
    assert "Điều giả có ba khoản, theo Điều này." in by_no(parsed, "2").text


def test_chapter_section_and_appendix(parsed) -> None:  # type: ignore[no-untyped-def]
    assert by_no(parsed, "1").chapter == "I"
    assert by_no(parsed, "4").chapter == "II"
    blob = "\n".join(a.text for a in parsed.articles)
    assert "Mục 1" not in blob
    assert "TIÊU ĐỀ MỤC GIẢ" not in blob
    assert "CHƯƠNG GIẢ THỨ HAI" not in blob
    assert "phụ lục" not in blob
    assert "PHỤ LỤC" not in blob


def test_vbhn_footnotes_not_in_text() -> None:
    html = (RAW / "03-2026-vbhn-test.html").read_text(encoding="utf-8")
    p = parse_law_html(html, "03/2026/TEST")
    assert [a.article for a in p.articles] == ["1", "2", "3", "4"]
    assert len(p.notes) == 3
    for a in p.articles:
        assert "99/2026/TEST" not in a.text
        assert "[1]" not in a.title and "[1]" not in a.text


def test_legit_superscripts_kept_footnote_markers_dropped(parsed) -> None:  # type: ignore[no-untyped-def]
    text = by_no(parsed, "1").text
    assert "10 m2 và 106 đơn vị" in text


def test_dieu_nay_inside_clause_does_not_open_article(parsed) -> None:  # type: ignore[no-untyped-def]
    a2 = by_no(parsed, "2")
    assert len(parsed.articles) == 6
    assert "Điều này giả định dòng bắt đầu bằng chữ Điều trong khoản." in a2.clauses[2].text


def _appendix_html(heading: str) -> str:
    return (
        "<p>Điều 1. Giả</p><p>Nội dung giả.</p>"
        f"<p>{heading}</p><p>Chữ giả sau phụ lục.</p>"
    )


@pytest.mark.parametrize(
    "heading",
    ["PHỤ LỤC", "Phụ lục II", "Phụ lục I: Danh mục giả", "Phụ lục số 01", "Phụ lục 1. Danh mục"],
)
def test_appendix_headings_stop(heading: str) -> None:
    p = parse_law_html(_appendix_html(heading), LAW)
    assert "sau phụ lục" not in p.articles[0].text


@pytest.mark.parametrize(
    "line", ["Phụ lục này quy định giả.", "Phụ lục I ban hành kèm theo Luật này."]
)
def test_appendix_body_sentences_do_not_stop(line: str) -> None:
    p = parse_law_html(_appendix_html(line), LAW)
    assert line in p.articles[0].text
    assert "sau phụ lục" in p.articles[0].text
