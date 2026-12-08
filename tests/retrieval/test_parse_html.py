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


def test_detects_bo_luat_number() -> None:
    html = "<p>Bộ luật số: 45/2019/QH14</p><p>Điều 1. Phạm vi điều chỉnh</p><p>Nội dung giả.</p>"
    parsed = parse_law_html(html, "45/2019/QH14")
    assert parsed.detected_law == "45/2019/QH14"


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


def test_nextjs_rsc_chunks_with_prov_article_parse_articles_verbatim() -> None:
    import json

    content_html = (
        '<p class="prov-chapter"><strong>Chương I</strong></p>'
        '<p class="prov-article"><strong>Điều 1. Quyền dân sự</strong></p>'
        '<p class="prov-clause">1. Người có quyền dân sự phải được tôn trọng.</p>'
        '<p class="prov-clause">2. Quyền dân sự chỉ có thể bị hạn chế theo quy định của luật.</p>'
        '<p class="prov-article"><strong>Điều 2. Nghĩa vụ dân sự</strong></p>'
        '<p class="prov-clause">1. Người phải thực hiện đúng nghĩa vụ.</p>'
        '<p class="prov-clause">2. Việc thực hiện nghĩa vụ phải đúng thiện chí.</p>'
    )
    # Giữ đúng cấu trúc escape của Next.js RSC: < > được escape, " được escape, chữ cái giữ nguyên.
    literal = json.dumps(content_html, ensure_ascii=False).replace("<", "\\u003c").replace(
        ">", "\\u003e"
    )
    html = f"<html><body><script>self.__next_f.push([1,{literal}])</script></body></html>"

    parsed = parse_law_html(html, LAW)

    assert [a.article for a in parsed.articles] == ["1", "2"]
    first, second = parsed.articles
    assert first.title == "Quyền dân sự"
    assert first.text == (
        "1. Người có quyền dân sự phải được tôn trọng.\n"
        "2. Quyền dân sự chỉ có thể bị hạn chế theo quy định của luật."
    )
    assert [c.clause for c in first.clauses] == ["1", "2"]
    assert first.clauses[0].text == "Người có quyền dân sự phải được tôn trọng."
    assert second.title == "Nghĩa vụ dân sự"
    assert second.text == (
        "1. Người phải thực hiện đúng nghĩa vụ.\n"
        "2. Việc thực hiện nghĩa vụ phải đúng thiện chí."
    )
    assert first.chapter == "I"


_REPO_ROOT = Path(__file__).parent.parent.parent


@pytest.mark.parametrize(
    ("sample_name", "source_name", "law"),
    [
        ("vbpl_sample_luat.html", "91-2015-qh13.html", "91/2015/QH13"),
        ("vbpl_sample_nghi_dinh.html", "145-2020-nd-cp.html", "145/2020/NĐ-CP"),
        ("vbpl_sample_vbhn.html", "54-2010-qh12-goc.html", "54/2010/QH12"),
    ],
)
def test_vbpl_real_rsc_samples_match_original_first_two_articles(
    sample_name: str, source_name: str, law: str
) -> None:
    sample = parse_law_html((RAW / sample_name).read_text(encoding="utf-8"), law)
    original_path = _REPO_ROOT / "laws" / "raw" / source_name
    if not original_path.exists():
        original_path = RAW / source_name
    original = parse_law_html(original_path.read_text(encoding="utf-8"), law)

    assert len(sample.articles) == 2
    assert [a.article for a in sample.articles] == ["1", "2"]
    assert len(original.articles) >= 2
    for got, want in zip(sample.articles, original.articles[:2], strict=True):
        assert got.article == want.article
        assert got.title == want.title
        assert got.text == want.text
        assert got.clauses == want.clauses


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


def test_appended_document_does_not_reopen_articles() -> None:
    html = (
        "<p>Chương I</p>"
        "<p>Điều 1. Phạm vi điều chỉnh</p>"
        "<p>1. Luật này quy định giả.</p>"
        "<p>CHỦ TỊCH QUỐC HỘI</p>"
        "<p>Số: 06 /2024/TT-BTTTT Hà Nội, ngày 01 tháng 7 năm 2024</p>"
        "<p>THÔNG TƯ</p>"
        "<p>Điều 1. Phạm vi điều chỉnh</p>"
        "<p>Thông tư này quy định khác.</p>"
    )
    p = parse_law_html(html, LAW)
    assert [a.article for a in p.articles] == ["1"]
    assert p.articles[0].title == "Phạm vi điều chỉnh"
    assert "Thông tư này" not in p.articles[0].text
    assert "Số:" not in p.articles[0].text
