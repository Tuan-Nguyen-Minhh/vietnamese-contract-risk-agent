"""Bộ tách từ cho BM25."""

import builtins
import unicodedata

import pytest

from src.retrieval.tokenize import (
    DEFAULT_TOKENIZER,
    TOKENIZER_VERSIONS,
    TOKENIZERS,
    TokenizerUnavailable,
    resolve_tokenizer,
    tokenizer_id,
)


def test_syllable_bigram_exact_output() -> None:
    out = TOKENIZERS["syllable_bigram"]("Mức phạt, vi phạm!")
    assert out == ["mức", "phạt", "vi", "phạm", "mức_phạt", "phạt_vi", "vi_phạm"]


def test_syllable_bigram_nfd_equals_nfc() -> None:
    text = "Mức phạt, vi phạm!"
    nfd = unicodedata.normalize("NFD", text)
    assert nfd != text
    assert TOKENIZERS["syllable_bigram"](nfd) == TOKENIZERS["syllable_bigram"](text)


def test_single_syllable_and_empty() -> None:
    assert TOKENIZERS["syllable_bigram"]("Phạt") == ["phạt"]
    assert TOKENIZERS["syllable_bigram"]("...") == []


def test_default_tokenizer_registered() -> None:
    assert DEFAULT_TOKENIZER == "syllable_bigram"
    assert set(TOKENIZERS) == {"syllable_bigram", "pyvi", "underthesea"}


@pytest.mark.parametrize("name", ["pyvi", "underthesea"])
def test_missing_package_raises_unavailable(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(mod: str, *a: object, **k: object) -> object:
        if mod == name or mod.startswith(name + "."):
            raise ImportError(mod)
        return real_import(mod, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(TokenizerUnavailable):
        TOKENIZERS[name]("Mức phạt")


def test_tokenizer_id_and_resolve() -> None:
    assert set(TOKENIZER_VERSIONS) == set(TOKENIZERS)
    assert tokenizer_id("syllable_bigram") == "syllable_bigram@1"
    assert resolve_tokenizer("syllable_bigram@1") is TOKENIZERS["syllable_bigram"]


@pytest.mark.parametrize("stored", ["syllable_bigram", "syllable_bigram@0", "khong_co@1", "x@"])
def test_resolve_rejects_unknown_or_mismatched_version(stored: str) -> None:
    with pytest.raises(TokenizerUnavailable):
        resolve_tokenizer(stored)
