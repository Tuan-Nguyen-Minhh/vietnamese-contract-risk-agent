"""Chia đoạn: mỗi khoản một đoạn, điều không khoản một đoạn (văn bản giả)."""

from pathlib import Path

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
        "Luật Thử nghiệm Điều 2. Điều giả số hai\nKhoản giả một."
    )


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
