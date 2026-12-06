"""Text normalization and verbatim matching used by the agent guardrails."""

import re
import unicodedata

__all__ = ["contains_verbatim", "locate_verbatim", "nfc", "normalize_for_match", "shares_ngram"]

# Curly quotes are unified so a quote copied from a .docx/.pdf still matches
# the contract text regardless of which quotation-mark variant the font uses.
_QUOTE_TRANSLATION = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "„": '"',
        "«": '"',
        "»": '"',
        "‘": "'",
        "’": "'",
    }
)
_WHITESPACE_RE = re.compile(r"\s+")
# Words for n-gram matching: Unicode word runs, keeping number formats such as
# "15%", "7,5%" and "5.310.000" as one token while dropping trailing
# punctuation (e.g. "kho," -> "kho").
_WORD_RE = re.compile(r"\w+(?:[.,]\d+)*%?")


def _words(s: str) -> list[str]:
    return _WORD_RE.findall(normalize_for_match(s).casefold())


def nfc(s: str) -> str:
    """Return ``s`` normalized to Unicode NFC.

    Contract text may arrive decomposed (NFD) from .docx/.pdf extraction;
    normalizing on read keeps comparisons and regexes stable.
    """
    return unicodedata.normalize("NFC", s)


def normalize_for_match(s: str) -> str:
    """Normalize text before comparing a quote with its source.

    Applies NFC, unifies curly quotation marks to straight ones, collapses
    every whitespace run (including newlines and tabs) to a single space and
    strips both ends.
    """
    translated = nfc(s).translate(_QUOTE_TRANSLATION)
    return _WHITESPACE_RE.sub(" ", translated).strip()


def contains_verbatim(haystack: str, needle: str) -> bool:
    """Return whether ``needle`` occurs verbatim in ``haystack``.

    Both sides are normalized with :func:`normalize_for_match`; the
    comparison is case-sensitive. An empty or whitespace-only needle never
    counts as a match.
    """
    normalized_needle = normalize_for_match(needle)
    if not normalized_needle:
        return False
    return normalized_needle in normalize_for_match(haystack)


def _normalize_with_offsets(s: str) -> tuple[str, list[tuple[int, int]]]:
    """Như :func:`normalize_for_match` nhưng kèm, cho từng ký tự đã chuẩn hóa, đoạn ``[start, end)``
    tương ứng trong ``s`` gốc.

    NFC chạy theo cụm (ký tự gốc + các dấu tổ hợp theo sau), nên mỗi ký tự dựng sẵn trỏ về cả cụm
    NFD của nó. Mỗi dãy khoảng trắng gộp thành một dấu cách trỏ về cả dãy.
    """
    chars: list[str] = []
    spans: list[tuple[int, int]] = []
    i, n = 0, len(s)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(s[j]):
            j += 1
        for ch in unicodedata.normalize("NFC", s[i:j]):
            chars.append(ch.translate(_QUOTE_TRANSLATION))
            spans.append((i, j))
        i = j
    out: list[str] = []
    out_spans: list[tuple[int, int]] = []
    k = 0
    while k < len(chars):
        if chars[k].isspace():
            m = k
            while m < len(chars) and chars[m].isspace():
                m += 1
            out.append(" ")
            out_spans.append((spans[k][0], spans[m - 1][1]))
            k = m
        else:
            out.append(chars[k])
            out_spans.append(spans[k])
            k += 1
    # strip hai đầu
    lo, hi = 0, len(out)
    if hi and out[0] == " ":
        lo = 1
    if hi > lo and out[hi - 1] == " ":
        hi -= 1
    return "".join(out[lo:hi]), out_spans[lo:hi]


def locate_verbatim(haystack: str, needle: str) -> tuple[int, int] | None:
    """Vị trí ``(start, end)`` trong ``haystack`` gốc của đoạn khớp ``needle``.

    Khớp theo đúng phép chuẩn hóa của :func:`contains_verbatim` (NFC, thống nhất dấu nháy, gộp
    khoảng trắng); trả ``None`` khi ``contains_verbatim`` trả ``False``. Lần xuất hiện đầu tiên.
    """
    normalized_needle = normalize_for_match(needle)
    if not normalized_needle:
        return None
    text, spans = _normalize_with_offsets(haystack)
    pos = text.find(normalized_needle)
    if pos == -1:
        return None
    return spans[pos][0], spans[pos + len(normalized_needle) - 1][1]


def shares_ngram(a: str, b: str, n: int = 6) -> bool:
    """Return whether ``a`` and ``b`` share a run of ``n`` consecutive words.

    Words are compared after :func:`normalize_for_match` and ``casefold``,
    so matching ignores case and whitespace differences. ``n`` must be at
    least 1.
    """
    if n < 1:
        raise ValueError("n must be at least 1")
    a_words = _words(a)
    b_words = _words(b)
    if len(a_words) < n or len(b_words) < n:
        return False
    b_ngrams = {tuple(b_words[i : i + n]) for i in range(len(b_words) - n + 1)}
    return any(tuple(a_words[i : i + n]) in b_ngrams for i in range(len(a_words) - n + 1))
