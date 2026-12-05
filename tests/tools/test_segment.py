"""Test `segment_clauses` (plan agent Task 7, Step 1): mỗi kiểu đánh số một test."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from src.domain.types import Clause
from src.tools.segment_clauses import SEGMENT_CLAUSES, segment

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "contracts"


def _clauses(text: str) -> list[Clause]:
    return segment(text)


# --- Điều đơn giản: "1.", "2." ---------------------------------------------


def test_dieu_with_two_simple_khoan() -> None:
    text = "Điều 8. Phạt vi phạm\n1. Bên A ...\n2. Bên B ..."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 8, khoản 1", "Điều 8, khoản 2"]
    assert clauses[0].heading == "Phạt vi phạm"
    assert clauses[1].heading == "Phạt vi phạm"
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- ĐIỀU viết hoa và dấu ":" ---------------------------------------------


def test_dieu_uppercase_colon_recognized_as_dieu_8() -> None:
    text = "ĐIỀU 8: PHẠT VI PHẠM"
    clauses = _clauses(text)

    assert len(clauses) == 1
    assert clauses[0].label == "Điều 8"
    assert clauses[0].heading == "PHẠT VI PHẠM"
    assert text[clauses[0].start:clauses[0].end] == clauses[0].text


# --- Khoản dạng chấm "8.2." dưới Điều 8 ------------------------------------


def test_dotted_khoan_under_dieu() -> None:
    text = "Điều 8. Nội dung\n8.2. Bên bán giao hàng theo đúng hạn."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 8, khoản 2"]
    assert clauses[0].heading == "Nội dung"
    assert text[clauses[0].start:clauses[0].end] == clauses[0].text


# --- Điểm "a)", "b)" ở trong văn bản khoản, không thành clause riêng ------


def test_diem_stays_within_khoan_not_separate_clause() -> None:
    text = (
        "Điều 8. Nội dung\n"
        "1. Nội dung khoản nhất\n"
        "a) điểm a\n"
        "b) điểm b\n"
        "2. Khoản hai"
    )
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 8, khoản 1", "Điều 8, khoản 2"]
    assert "a) điểm a" in clauses[0].text
    assert "b) điểm b" in clauses[0].text
    assert "2. Khoản hai" in clauses[1].text
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- Văn bản NFD vẫn tách đúng --------------------------------------------


def test_nfd_text_segmented_correctly() -> None:
    original = "Điều 8. Phạt vi phạm\n1. Khoa mot\n2. Khoa hai"
    nfd_text = unicodedata.normalize("NFD", original)
    assert nfd_text != original

    clauses = _clauses(nfd_text)

    assert [c.label for c in clauses] == ["Điều 8, khoản 1", "Điều 8, khoản 2"]
    assert clauses[0].heading == "Phạt vi phạm"
    # Bất biến tính trên văn bản gốc (NFD), vì ranh giới được tính trên text gốc.
    for c in clauses:
        assert nfd_text[c.start:c.end] == c.text


# --- Bất biến text[start:end] == text cho mọi kiểu -------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Điều 1. X\n1. A\n2. B",
        "ĐIỀU 2: Y",
        "Điều 3. Z\n8.2. khoan cham",
        "Phần mở đầu.\n\nĐiều 4. W\n1. A",
        "Điều 5. Q\n1. A\na) điểm\nb) điểm\n2. B",
        "Đoạn uno.\n\nĐoạn hai.\n\nĐoạn ba.",
        "",
    ],
)
def test_invariant_text_slice_equals_clause_text(text: str) -> None:
    clauses = _clauses(text)
    for c in clauses:
        assert text[c.start:c.end] == c.text
        assert isinstance(c, Clause)
        assert c.id.startswith("c")


# --- Review Focus: không có Điều nào --------------------------------------


def test_no_dieu_paragraphs_become_doan_clauses() -> None:
    text = "Đoạn mở đầu về bên bán.\n\nĐoạn thứ hai nói về giá.\n\nĐoạn thứ ba về thanh toán."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Đoạn 1", "Đoạn 2", "Đoạn 3"]
    assert clauses[0].heading is None
    for c in clauses:
        assert text[c.start:c.end] == c.text


def test_empty_text_returns_empty() -> None:
    assert _clauses("") == []
    assert _clauses("   \n\n  \t") == []


# --- Phần mở đầu và Điều không khoản --------------------------------------


def test_intro_and_dieu_without_khoan() -> None:
    text = (
        "Phần mở đầu nói về hai bên.\n"
        "Điều 8. Phạt vi phạm\n"
        "Nội dung điều 8 không có khoản.\n"
        "Điều 9. Khác."
    )
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Phần mở đầu", "Điều 8", "Điều 9"]
    assert clauses[1].heading == "Phạt vi phạm"
    assert clauses[2].heading == "Khác."
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- Dùng trên hợp đồng mẫu tự soạn ----------------------------------------


def test_segment_realistic_contract_fixture() -> None:
    path = FIXTURES_DIR / "mua_ban_hang_hoa.txt"
    text = path.read_text(encoding="utf-8")
    clauses = _clauses(text)

    assert len(clauses) >= 3
    assert any(c.label == "Điều 1, khoản 1" for c in clauses)
    assert any(c.label == "Điều 2, khoản 1" for c in clauses)
    assert any(c.label == "Điều 2, khoản 2" for c in clauses)
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- ToolSpec --------------------------------------------------------------


def test_segment_clauses_tool_spec() -> None:
    assert SEGMENT_CLAUSES.name == "segment_clauses"
    assert SEGMENT_CLAUSES.llm_callable is False
    out = SEGMENT_CLAUSES.output_model(
        clauses=[Clause(id="c1", label="x", heading=None, text="a", start=0, end=1)]
    )
    assert SEGMENT_CLAUSES.summarize_result(out) == "1 điều khoản"
    assert SEGMENT_CLAUSES.summarize_args(SEGMENT_CLAUSES.input_model(), None, "code") == ""


# --- Dấu gạch ngang "-" / "–" / "—" sau số Điều ---------------------------


def test_dieu_with_dash_separator() -> None:
    text = (
        "ĐIỀU 1 - ĐỐI TƯỢNG HỢP ĐỒNG\n"
        "Nội dung điều 1.\n"
        "ĐIỀU 2 – GIÁ\n"
        "Nội dung điều 2."
    )
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 1", "Điều 2"]
    assert clauses[0].heading == "ĐỐI TƯỢNG HỢP ĐỒNG"
    assert clauses[1].heading == "GIÁ"
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- Dòng chỉ có "Điều N" (không dấu câu, không tiêu đề) ------------------


def test_dieu_no_punctuation_no_heading() -> None:
    text = "Điều 3\nThanh toán trong 10 ngày."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 3"]
    assert clauses[0].heading is None
    assert all(text[c.start:c.end] == c.text for c in clauses)


# --- Nội dung giữa tiêu đề Điều và khoản đầu tiên không bị mất ------------


def test_content_between_dieu_title_and_first_khoan() -> None:
    text = (
        "Điều 8. Phạt vi phạm\n"
        "Các bên thỏa thuận như sau:\n"
        "1. Nội dung khoản nhất\n"
        "2. Nội dung khoản hai"
    )
    clauses = _clauses(text)

    assert [c.label for c in clauses] == [
        "Điều 8",
        "Điều 8, khoản 1",
        "Điều 8, khoản 2",
    ]
    assert clauses[0].heading == "Phạt vi phạm"
    assert clauses[1].heading == "Phạt vi phạm"
    assert clauses[2].heading == "Phạt vi phạm"
    assert "Các bên thỏa thuận như sau:" in clauses[0].text
    assert "1. Nội dung khoản nhất" in clauses[1].text
    assert "2. Nội dung khoản hai" in clauses[2].text
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- Dòng "Khoản N." / "Khoản N:" / "Khoản N -" là khoản N ----------------


@pytest.mark.parametrize(
    ("khoan_line", "first_label"),
    [
        ("Khoản 1: Nội dung khoản nhất.", "Điều 5, khoản 1"),
        ("Khoản 2. Nội dung khoản hai.", "Điều 5, khoản 2"),
        ("Khoản 3 - Nội dung khoản ba.", "Điều 5, khoản 3"),
    ],
)
def test_khoan_patterns(khoan_line: str, first_label: str) -> None:
    text = f"Điều 5. Thanh toán\n{khoan_line}\nKhoản 4: Nội dung khác."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == [first_label, "Điều 5, khoản 4"]
    assert clauses[0].heading == "Thanh toán"
    for c in clauses:
        assert text[c.start:c.end] == c.text


# --- Số Điều có hậu tố chữ ("Điều 8a.") -----------------------------------


def test_dieu_with_letter_suffix() -> None:
    text = "Điều 8a. Nội dung điều 8a."
    clauses = _clauses(text)

    assert [c.label for c in clauses] == ["Điều 8a"]
    assert clauses[0].heading == "Nội dung điều 8a."
    assert all(text[c.start:c.end] == c.text for c in clauses)
