"""Test chuẩn hóa văn bản và so khớp trích dẫn cho guardrail (plan agent Task 4)."""

import unicodedata

import pytest

from src.guardrails.text import (
    contains_verbatim,
    locate_verbatim,
    nfc,
    normalize_for_match,
    shares_ngram,
)

CLAUSE = (
    "Điều 8. Phạt vi phạm\n"
    "1. Bên A thanh toán cho Bên B số tiền 15% giá trị hợp đồng khi vi phạm.\n"
    "2. Bên B có nghĩa vụ “phạt” theo thỏa thuận.\n"
)


# --- nfc ---------------------------------------------------------------------


def test_nfc_normalizes_nfd_text() -> None:
    text = "Phạt vi phạm hợp đồng"
    nfd = unicodedata.normalize("NFD", text)
    assert nfd != text
    assert nfc(nfd) == text


def test_nfc_is_idempotent() -> None:
    text = "Điều 8. Bên mua thanh toán 15% giá trị hợp đồng."
    assert nfc(nfc(text)) == text


# --- normalize_for_match -----------------------------------------------------


def test_normalize_for_match_collapses_whitespace_and_strips() -> None:
    text = "  Bên A\n\n\tthanh   toán \r\n 15%  "
    assert normalize_for_match(text) == "Bên A thanh toán 15%"


def test_normalize_for_match_normalizes_nfd() -> None:
    text = unicodedata.normalize("NFD", "phạt vi phạm")
    assert normalize_for_match(text) == "phạt vi phạm"


def test_normalize_for_match_collapses_non_breaking_space() -> None:
    assert normalize_for_match("Bên\xa0A") == "Bên A"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("“phạt”", '"phạt"'),
        ("”phạt“", '"phạt"'),
        ("„phạt“", '"phạt"'),
        ("«phạt»", '"phạt"'),
        ("‘phạt’", "'phạt'"),
        ("’phạt‘", "'phạt'"),
    ],
)
def test_normalize_for_match_unifies_quote_characters(raw: str, expected: str) -> None:
    assert normalize_for_match(raw) == expected


def test_normalize_for_match_keeps_plain_text() -> None:
    text = "Điều 8, khoản 2: mức phạt 7,5%."
    assert normalize_for_match(text) == text


# --- contains_verbatim -------------------------------------------------------


def test_contains_verbatim_accepts_nfd_quote_against_nfc_clause() -> None:
    quote = "Bên A thanh toán cho Bên B số tiền 15% giá trị hợp đồng"
    quote_nfd = unicodedata.normalize("NFD", quote)
    assert contains_verbatim(CLAUSE, quote_nfd) is True


def test_contains_verbatim_rejects_one_character_difference() -> None:
    assert contains_verbatim(CLAUSE, "số tiền 16% giá trị hợp đồng") is False


def test_contains_verbatim_ignores_newlines() -> None:
    quote = "Điều 8. Phạt vi phạm 1. Bên A thanh toán"
    assert contains_verbatim(CLAUSE, quote) is True


def test_contains_verbatim_ignores_repeated_spaces_and_tabs() -> None:
    assert contains_verbatim("Bên  A\tthanh toán", "Bên A thanh toán") is True


def test_contains_verbatim_unifies_double_quotes() -> None:
    assert contains_verbatim(CLAUSE, 'có nghĩa vụ "phạt" theo') is True
    assert contains_verbatim("“phạt”", '"phạt"') is True


def test_contains_verbatim_unifies_single_quotes() -> None:
    assert contains_verbatim("Bên A ‘phạt’ Bên B", "Bên A 'phạt' Bên B") is True


def test_contains_verbatim_is_case_sensitive() -> None:
    assert contains_verbatim(CLAUSE, "bên a thanh toán") is False


def test_contains_verbatim_rejects_empty_needle() -> None:
    assert contains_verbatim(CLAUSE, "") is False
    assert contains_verbatim(CLAUSE, "  \n\t ") is False


def test_contains_verbatim_rejects_empty_haystack() -> None:
    assert contains_verbatim("", "phạt") is False


# --- shares_ngram ------------------------------------------------------------


def test_shares_ngram_false_when_query_not_in_contract() -> None:
    contract = "Hợp đồng này quy định việc mua bán hàng hóa giữa Bên A và Bên B."
    assert shares_ngram("mức phạt vi phạm hợp đồng thương mại", contract) is False


def test_shares_ngram_true_when_six_words_copied() -> None:
    contract = (
        "Theo thỏa thuận, mức phạt vi phạm hợp đồng thương mại là 8% giá trị hợp đồng."
    )
    assert shares_ngram("mức phạt vi phạm hợp đồng thương mại", contract) is True


def test_shares_ngram_false_when_only_five_words_overlap() -> None:
    contract = "Theo thỏa thuận, mức phạt vi phạm hợp tác là 8%."
    assert shares_ngram("mức phạt vi phạm hợp đồng thương mại", contract) is False


def test_shares_ngram_false_when_query_shorter_than_n() -> None:
    contract = "mức phạt vi phạm hợp đồng thương mại"
    assert shares_ngram("mức phạt vi phạm hợp", contract) is False


def test_shares_ngram_is_case_insensitive() -> None:
    contract = "MỨC PHẠT VI PHẠM HỢP ĐỒNG thương mại"
    assert shares_ngram("mức phạt vi phạm hợp đồng", contract) is True


def test_shares_ngram_ignores_whitespace_differences() -> None:
    contract = "mức  phạt\nvi phạm\thợp đồng thương mại"
    assert shares_ngram("mức phạt vi phạm hợp đồng", contract) is True


def test_shares_ngram_handles_nfd_text() -> None:
    contract = unicodedata.normalize("NFD", "mức phạt vi phạm hợp đồng thương mại")
    assert shares_ngram("mức phạt vi phạm hợp đồng", contract) is True


def test_shares_ngram_ignores_trailing_punctuation() -> None:
    contract = "Bên bán giao hàng tại kho, Bên mua chịu chi phí vận chuyển."
    assert shares_ngram("giao hàng tại kho Bên mua chịu", contract) is True


def test_shares_ngram_ignores_quotes_semicolons_colons_parentheses() -> None:
    contract = 'Bên A "giao hàng"; Bên B (nhận hàng): ngay hôm nay.'
    assert shares_ngram("A giao hàng Bên B nhận", contract) is True


@pytest.mark.parametrize(
    ("contract", "query"),
    [
        (
            "Mức phạt 7,5%, giá trị hợp đồng và tạm ứng 5.310.000 đồng.",
            "Mức phạt 7,5% giá trị hợp đồng",
        ),
        (
            "Bên mua tạm ứng 5.310.000 đồng; ngay khi ký hợp đồng.",
            "Bên mua tạm ứng 5.310.000 đồng",
        ),
    ],
)
def test_shares_ngram_keeps_number_with_separators_as_single_word(
    contract: str, query: str
) -> None:
    assert shares_ngram(query, contract) is True


def test_shares_ngram_supports_other_n() -> None:
    assert shares_ngram("mức phạt vi phạm", "phạt vi phạm hợp đồng", n=3) is True
    assert shares_ngram("mức phạt vi phạm", "phạt vi phạm hợp đồng", n=1) is True


def test_shares_ngram_rejects_non_positive_n() -> None:
    with pytest.raises(ValueError):
        shares_ngram("a b", "a b", n=0)


def test_locate_verbatim_plan_example() -> None:
    haystack = "Bên  A\nphạt “15%”"
    span = locate_verbatim(haystack, 'Bên A phạt "15%"')
    assert span is not None
    s, e = span
    assert haystack[s:e].startswith("Bên")
    assert haystack[s:e].endswith("”")


def test_locate_verbatim_at_start_and_end() -> None:
    h = "  abc def ghi  "
    assert locate_verbatim(h, "abc") == (2, 5)
    assert locate_verbatim(h, "ghi") == (10, 13)
    assert locate_verbatim("abc", "abc") == (0, 3)


def test_locate_verbatim_collapses_whitespace_runs() -> None:
    h = "x \n\t y\n\n\nz tail"
    span = locate_verbatim(h, "y z")
    assert span is not None
    assert h[span[0] : span[1]] == "y\n\n\nz"


def test_locate_verbatim_nfd_haystack_maps_to_original_offsets() -> None:
    h = unicodedata.normalize("NFD", "Điều 8: phạt 15% giá trị")
    needle = "phạt 15%"
    span = locate_verbatim(h, needle)
    assert span is not None
    assert unicodedata.normalize("NFC", h[span[0] : span[1]]) == needle


def test_locate_verbatim_not_found_and_empty() -> None:
    assert locate_verbatim("abc def", "xyz") is None
    assert locate_verbatim("abc def", "   ") is None
    assert locate_verbatim("abc def", "") is None


@pytest.mark.parametrize(
    ("haystack", "needle"),
    [
        ("Bên  A\nphạt “15%”", 'Bên A phạt "15%"'),
        ("a  b", "a b"),
        ("a b", "a  b"),
        ("abc", "abd"),
        (unicodedata.normalize("NFD", "phạt 15%"), "phạt 15%"),
        ("«x»  y", '"x" y'),
        ("abc", ""),
        ("", "a"),
        ("  lead", "lead  "),
    ],
)
def test_locate_verbatim_consistent_with_contains_verbatim(haystack: str, needle: str) -> None:
    span = locate_verbatim(haystack, needle)
    assert (span is not None) == contains_verbatim(haystack, needle)
    if span is not None:
        assert normalize_for_match(haystack[span[0] : span[1]]) == normalize_for_match(needle)
