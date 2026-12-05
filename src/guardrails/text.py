"""Text normalization and verbatim matching used by the agent guardrails."""

import re
import unicodedata

__all__ = ["contains_verbatim", "nfc", "normalize_for_match", "shares_ngram"]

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
    return any(
        tuple(a_words[i : i + n]) in b_ngrams for i in range(len(a_words) - n + 1)
    )
