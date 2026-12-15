"""Bộ tách từ cho BM25 (spec kho luật §8.3): chữ thường, NFC, bỏ dấu câu."""

from __future__ import annotations

import re
from collections.abc import Callable

from src.guardrails.text import nfc

Tokenizer = Callable[[str], list[str]]

DEFAULT_TOKENIZER = "syllable_bigram"

_WORD = re.compile(r"[^\W_]+")


class TokenizerUnavailable(Exception):
    """Gói tách từ chưa cài (nhóm `eval`)."""


def _syllables(text: str) -> list[str]:
    return _WORD.findall(nfc(text).lower())


def syllable_bigram(text: str) -> list[str]:
    """Âm tiết rồi bigram âm tiết nối bằng `_`."""
    syl = _syllables(text)
    return syl + [f"{a}_{b}" for a, b in zip(syl, syl[1:], strict=False)]


def _joined(text: str, segment: Callable[[str], str]) -> list[str]:
    tokens: list[str] = []
    for word in segment(nfc(text).lower()).split():
        parts = _syllables(word)
        if parts:
            tokens.append("_".join(parts))
    return tokens


def pyvi_tokenize(text: str) -> list[str]:
    try:
        from pyvi import ViTokenizer  # type: ignore[import-not-found,unused-ignore]
    except ImportError as exc:
        raise TokenizerUnavailable("pyvi chưa cài (uv sync --group eval)") from exc
    return _joined(text, ViTokenizer.tokenize)


def underthesea_tokenize(text: str) -> list[str]:
    try:
        from underthesea import word_tokenize  # type: ignore[import-not-found,unused-ignore]
    except ImportError as exc:
        raise TokenizerUnavailable("underthesea chưa cài (uv sync --group eval)") from exc
    return _joined(text, lambda t: word_tokenize(t, format="text"))


TOKENIZERS: dict[str, Tokenizer] = {
    "syllable_bigram": syllable_bigram,
    "pyvi": pyvi_tokenize,
    "underthesea": underthesea_tokenize,
}

# Tăng số phiên bản khi đổi hành vi của một bộ tách từ: `meta.tokenizer` lưu "tên@phiên bản",
# nên sync tách lại token của đoạn được giữ và store không dùng token lệch phiên bản.
TOKENIZER_VERSIONS: dict[str, int] = {
    "syllable_bigram": 1,
    "pyvi": 1,
    "underthesea": 1,
}


def tokenizer_id(name: str) -> str:
    """Chuỗi ghi vào `law_index_meta.tokenizer`, ví dụ `syllable_bigram@1`."""
    return f"{name}@{TOKENIZER_VERSIONS[name]}"


def resolve_tokenizer(stored: str) -> Tokenizer:
    """Bộ tách từ khớp đúng `stored` ("tên@phiên bản"); không khớp hoặc thiếu gói thì ném."""
    name, _, _version = stored.partition("@")
    tokenize = TOKENIZERS.get(name)
    if tokenize is None or name not in TOKENIZER_VERSIONS or stored != tokenizer_id(name):
        raise TokenizerUnavailable(f"không có bộ tách từ {stored}")
    tokenize("thử")  # thiếu gói thì ném TokenizerUnavailable ngay
    return tokenize
