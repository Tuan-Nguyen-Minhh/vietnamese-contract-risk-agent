"""Test đọc số kiểu Việt (plan quy tắc Task 2).

Offset của `NumberSpan` chỉ vào chuỗi đã chuẩn hóa NFC (xem `find_numbers`).
"""

import re
import unicodedata
from decimal import Decimal

import pytest

from src.rules_engine.vn_numbers import (
    find_numbers,
    format_vn,
    parse_digits,
    parse_words,
)

D = Decimal

# (text, value, kind): mỗi dạng một case, qua find_numbers.
CASES: list[tuple[str, Decimal, str]] = [
    ("phạt 15% giá trị", D("15"), "percent"),
    ("7,5 %", D("7.5"), "percent"),
    ("mười lăm phần trăm", D("15"), "percent"),
    ("bảy phẩy năm phần trăm", D("7.5"), "percent"),
    ("5.310.000 đ", D("5310000"), "money"),
    ("5,31 triệu đồng", D("5310000"), "money"),
    ("năm trăm triệu đồng chẵn", D("500000000"), "money"),
    ("1 tỷ VNĐ", D("1000000000"), "money"),
    ("hai mươi mốt", D("21"), "plain"),
    ("một trăm linh năm", D("105"), "plain"),
    ("một trăm lẻ năm", D("105"), "plain"),
    ("hai mươi lăm", D("25"), "plain"),
    ("mười", D("10"), "plain"),
    ("60 ngày", D("60"), "duration"),
    ("02 tháng", D("2"), "duration"),
    ("05 ngày làm việc", D("5"), "duration"),
    ("gấp đôi giá trị", D("200"), "percent"),
    ("gấp ba giá trị", D("300"), "percent"),
    # Review Focus: dấu chấm kiểu Anh và kiểu Việt.
    ("7.5%", D("7.5"), "percent"),
    ("1.234,5 đ", D("1234.5"), "money"),
    ("mỗi 12 tuần", D("12"), "duration"),
    ("ba năm", D("3"), "duration"),
    ("số 42", D("42"), "plain"),
]


@pytest.mark.parametrize(("text", "value", "kind"), CASES)
def test_find_numbers_case(text: str, value: Decimal, kind: str) -> None:
    spans = find_numbers(text)
    assert len(spans) == 1, spans
    s = spans[0]
    assert s.value == value
    assert s.kind == kind
    seg = text[s.start : s.end]
    assert re.search(r"\d", seg) or re.search(
        r"mười|lăm|mốt|trăm|triệu|tỷ|hai|ba|một|bảy|năm|đôi", seg.lower()
    ), seg
    # NFD cho kết quả y hệt NFC (offset chỉ vào chuỗi NFC).
    nfd = unicodedata.normalize("NFD", text)
    assert find_numbers(nfd) == spans


@pytest.mark.parametrize(
    ("text", "unit", "working"),
    [
        ("60 ngày", "day", False),
        ("02 tháng", "month", False),
        ("3 năm", "year", False),
        ("2 tuần", "week", False),
        ("05 ngày làm việc", "day", True),
    ],
)
def test_duration_unit(text: str, unit: str, working: bool) -> None:
    (s,) = find_numbers(text)
    assert s.unit == unit
    assert s.working_days is working
    if working:
        assert text[s.start : s.end].endswith("làm việc")


@pytest.mark.parametrize(
    ("text", "per"),
    [
        ("0,05% mỗi ngày chậm trả", "day"),
        ("1,5%/tháng", "month"),
        ("12% một năm", "year"),
        ("2% /1 ngày", "day"),
        ("phạt 8%", None),
        ("phạt 8% giá trị hợp đồng", None),
        # Từ chỉ kỳ quá 30 ký tự sau con số thì không tính.
        ("8% " + "x" * 40 + " mỗi ngày", None),
        # Từ chỉ kỳ sau con số khác không thuộc về con số đầu.
        ("phạt 8% hoặc 3 năm", None),
    ],
)
def test_per(text: str, per: str | None) -> None:
    percent = [s for s in find_numbers(text) if s.kind == "percent"]
    assert len(percent) == 1
    assert percent[0].per == per


def test_money_single_span_not_split() -> None:
    spans = find_numbers("Giá 5,31 triệu đồng.")
    assert [(s.kind, s.value) for s in spans] == [("money", D("5310000"))]


def test_spans_sorted_non_overlapping() -> None:
    text = "Giá 5.310.000 đ, phạt 15%, trong 60 ngày, theo Điều 8."
    spans = find_numbers(text)
    assert [s.kind for s in spans] == ["money", "percent", "duration", "plain"]
    for a, b in zip(spans, spans[1:], strict=False):
        assert a.end <= b.start


def test_word_number_not_confused_with_year_word() -> None:
    # "mỗi năm" không phải số 5; "5 năm" là thời hạn.
    assert find_numbers("lãi mỗi năm") == []
    (s,) = find_numbers("thời hạn 5 năm")
    assert (s.value, s.kind, s.unit) == (D("5"), "duration", "year")


def test_values_are_decimal() -> None:
    for text, _, _ in CASES:
        for s in find_numbers(text):
            assert isinstance(s.value, Decimal)


@pytest.mark.parametrize(
    ("s", "expected"),
    [
        ("5.310.000", D("5310000")),
        ("7.5", D("7.5")),
        ("7,5", D("7.5")),
        ("1.234,5", D("1234.5")),
        ("02", D("2")),
        ("1,5", D("1.5")),
        ("1.234.567", D("1234567")),
        ("1,234,5", None),
        ("12.34.567", None),
        ("abc", None),
        ("", None),
    ],
)
def test_parse_digits(s: str, expected: Decimal | None) -> None:
    assert parse_digits(s) == expected


@pytest.mark.parametrize(
    ("s", "expected"),
    [
        ("mười lăm", D("15")),
        ("Hai Mươi Mốt", D("21")),
        ("một trăm linh năm", D("105")),
        ("hai nghìn không trăm", D("2000")),
        ("hai tỷ năm trăm triệu", D("2500000000")),
        ("một nghìn hai trăm ba mươi tư", D("1234")),
        ("không phẩy không năm", D("0.05")),
        ("năm mươi triệu đồng", D("50000000")),
        ("năm mươi triệu chẵn", D("50000000")),
        ("hai ba", None),
        ("trăm", None),
        ("phẩy năm", None),
        ("bảy phẩy", None),
        ("một trăm lẻ", None),
        ("", None),
        ("xin chào", None),
    ],
)
def test_parse_words(s: str, expected: Decimal | None) -> None:
    assert parse_words(s) == expected


def test_parse_words_ignores_dong_chan() -> None:
    assert parse_words("Năm trăm triệu đồng chẵn") == D("500000000")


def test_format_vn() -> None:
    assert format_vn(D("7.5")) == "7,5"
    assert format_vn(D("5310000")) == "5.310.000"
    assert format_vn(D("15.0")) == "15"
    assert format_vn(D("1234.5")) == "1.234,5"
    assert format_vn(D("0.05")) == "0,05"
    assert format_vn(D("5310000.00")) == "5.310.000"
    assert format_vn(D("0")) == "0"
    assert format_vn(D("-1500")) == "-1.500"


# Số viết lại bằng chữ trong ngoặc, đứng trước đơn vị: một span, giá trị theo chữ số.
PAREN_CASES: list[tuple[str, Decimal, str, str]] = [
    (
        "trong vòng 30 (ba mươi) ngày kể từ ngày ký",
        D("30"),
        "duration",
        "30 (ba mươi) ngày",
    ),
    ("giá 5.000.000 (năm triệu) đồng", D("5000000"), "money", "5.000.000 (năm triệu) đồng"),
    (
        "giá 500.000.000 (Bằng chữ: Năm trăm triệu) đồng",
        D("500000000"),
        "money",
        "500.000.000 (Bằng chữ: Năm trăm triệu) đồng",
    ),
    (
        "thử việc 60 (sáu mươi) ngày làm việc",
        D("60"),
        "duration",
        "60 (sáu mươi) ngày làm việc",
    ),
    ("lãi 15 (mười lăm) %", D("15"), "percent", "15 (mười lăm) %"),
    ("phạt 15 (mười lăm) phần trăm", D("15"), "percent", "15 (mười lăm) phần trăm"),
    # Chữ lệch chữ số: vẫn lấy giá trị chữ số (Task 3 lo việc báo lệch).
    ("giá 5.000.000 (bốn triệu) đồng", D("5000000"), "money", "5.000.000 (bốn triệu) đồng"),
    ("phạt 15 phần trăm giá trị", D("15"), "percent", "15 phần trăm"),
]


@pytest.mark.parametrize(("text", "value", "kind", "segment"), PAREN_CASES)
def test_paren_words_before_unit(text: str, value: Decimal, kind: str, segment: str) -> None:
    spans = find_numbers(text)
    assert len(spans) == 1, spans
    s = spans[0]
    assert (s.value, s.kind) == (value, kind)
    assert text[s.start : s.end] == segment


def test_paren_working_days_and_unit() -> None:
    (s,) = find_numbers("thử việc 60 (sáu mươi) ngày làm việc")
    assert s.unit == "day"
    assert s.working_days is True


def test_amount_then_words_after_currency_unchanged() -> None:
    text = "Tổng giá trị 500.000.000 đ (Bằng chữ: Năm mươi triệu đồng)"
    spans = find_numbers(text)
    assert spans[0].value == D("500000000")
    assert spans[0].kind == "money"
    assert text[spans[0].start : spans[0].end] == "500.000.000 đ"
    for a, b in zip(spans, spans[1:], strict=False):
        assert a.end <= b.start
