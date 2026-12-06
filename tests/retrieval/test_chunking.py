"""Chia đoạn: mỗi khoản một đoạn, điều không khoản một đoạn (văn bản giả)."""

from pathlib import Path

import pytest

from src.retrieval.chunking import build_chunks
from src.retrieval.corpus import load_corpus

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
MODEL = "@cf/baai/bge-m3"


def _chunks(model: str = MODEL):
    sources, versions = load_corpus(FIXTURE)
    return build_chunks(versions, sources, model)


def test_article_with_clauses_gives_one_chunk_per_clause() -> None:
    chunks = [c for c in _chunks() if c.law == "01/2026/TEST" and c.article == "2"]
    assert [c.clause for c in chunks] == ["1", "2", "3"]
    assert chunks[0].embed_text == (
        "Luật Thử nghiệm Điều 2. Điều giả số hai\nĐiều giả có ba khoản.\nKhoản giả một."
    )


def test_lead_in_is_in_every_clause_chunk() -> None:
    chunks = [c for c in _chunks() if c.law == "01/2026/TEST" and c.article == "2"]
    assert len(chunks) == 3
    assert all("Điều giả có ba khoản." in c.embed_text for c in chunks)
    assert chunks[2].embed_text.endswith("\nKhoản giả ba.")


def test_article_without_lead_in_unchanged() -> None:
    sources, _ = load_corpus(FIXTURE)
    v = _version("v1", [("1", "Khoản một.")]).model_copy(update={"text": "1. Khoản một."})
    (chunk,) = build_chunks([v], sources, MODEL)
    assert chunk.embed_text == "Luật Thử nghiệm Điều 9. Điều giả\nKhoản một."


def test_article_without_clauses_gives_one_chunk() -> None:
    chunks = [c for c in _chunks() if c.law == "01/2026/TEST" and c.article == "1"]
    assert len(chunks) == 1
    assert chunks[0].clause is None
    assert chunks[0].embed_text == (
        "Luật Thử nghiệm Điều 1. Điều giả số một\nNội dung giả của điều một, chỉ dùng cho test."
    )


def test_sources_mapped_by_law_and_ids_stable() -> None:
    chunks = _chunks()
    nd = [c for c in chunks if c.law == "02/2026/NĐ-TEST"]
    assert nd and nd[0].embed_text.startswith("Nghị định thử nghiệm Điều 1.")
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert all(len(c.chunk_id) == 16 and c.chunk_id == c.content_hash[:16] for c in chunks)
    assert chunks == _chunks()


def test_model_change_changes_every_hash() -> None:
    a, b = _chunks(MODEL), _chunks("other-model")
    assert len(a) == len(b)
    assert all(x.content_hash != y.content_hash for x, y in zip(a, b, strict=True))
    assert all(x.embed_text == y.embed_text for x, y in zip(a, b, strict=True))


def _version(version_id: str, clauses: list[tuple[str, str]], law: str = "01/2026/TEST"):
    from datetime import date

    from src.retrieval.models import ArticleVersion, ParsedClause

    return ArticleVersion(
        law=law,
        article="9",
        version_id=version_id,
        title="Điều giả",
        text="x",
        clauses=[ParsedClause(clause=c, text=t) for c, t in clauses],
        effective_from=date(2020, 1, 1),
    )


def test_identical_clause_text_in_one_article_gets_distinct_ids() -> None:
    sources, _ = load_corpus(FIXTURE)
    v = _version("v1", [("1", "(được bãi bỏ)"), ("2", "(được bãi bỏ)")])
    chunks = build_chunks([v], sources, MODEL)
    assert chunks[0].embed_text == chunks[1].embed_text
    assert chunks[0].chunk_id != chunks[1].chunk_id


def test_same_clause_in_two_versions_gets_distinct_ids() -> None:
    sources, _ = load_corpus(FIXTURE)
    v1 = _version("v1", [("1", "Giống nhau.")])
    v2 = _version("v2", [("1", "Giống nhau.")])
    chunks = build_chunks([v1, v2], sources, MODEL)
    assert chunks[0].chunk_id != chunks[1].chunk_id
    assert chunks[0].content_hash != chunks[1].content_hash


def test_duplicate_chunk_id_raises_value_error() -> None:
    sources, _ = load_corpus(FIXTURE)
    v = _version("v1", [("1", "a"), ("1", "a")])
    with pytest.raises(ValueError, match="01/2026/TEST"):
        build_chunks([v], sources, MODEL)


def test_missing_source_raises_value_error_naming_law() -> None:
    sources, _ = load_corpus(FIXTURE)
    v = _version("v1", [("1", "a")], law="99/2026/KHONG")
    with pytest.raises(ValueError, match="99/2026/KHONG"):
        build_chunks([v], sources, MODEL)
