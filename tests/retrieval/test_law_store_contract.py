"""Bộ test hợp đồng `LawStore` chạy trên mọi bản cài (spec kho luật §12, "Tương thích").

Các test này chuyển từ `tests/tools/test_law_tools.py` (plan agent Task 8). Bản cài:
`InMemoryLawStore`, `HybridLawStore(MemoryLawRepo)`, `HybridLawStore(PgLawRepo)` (cần
`TEST_DATABASE_URL`).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.agent.trace import MemoryTraceSink
from src.llm.embeddings import FakeEmbeddingClient
from src.retrieval.chunking import build_chunks
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.models import ArticleVersion, LawSource, make_version_id
from src.retrieval.repo import IndexMeta, MemoryLawRepo
from src.retrieval.store import Article, ArticleHit, InMemoryLawStore, LawStore
from tests.retrieval.test_repo_contract import Corpus, _pg_repo

FAKE_LAWS_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "laws" / "fake_laws.yaml"
ON_DATE = date(2026, 3, 15)


async def _fake_corpus() -> Corpus:
    """Dữ liệu `fake_laws.yaml` dưới dạng corpus cho repo (văn bản giả `01/2026/TEST`)."""
    data: dict[str, Any] = yaml.safe_load(FAKE_LAWS_PATH.read_text(encoding="utf-8"))
    law: str = data["law"]
    source = LawSource(
        law=law,
        slug="01-2026-test",
        doc_type="luat",
        name=data["law_title"],
        short_label="Luật Thử nghiệm",
        source_url="https://example.invalid/test",
        effective_from=date(2025, 1, 1),
    )
    versions = [
        ArticleVersion(
            law=law,
            article=str(a["article"]),
            version_id=make_version_id(law, str(a["article"]), a["effective_from"]),
            title=a["title"],
            text=a["text"],
            effective_from=a["effective_from"],
            effective_to=a["effective_to"],
        )
        for a in data["articles"]
    ]
    emb = FakeEmbeddingClient()
    chunks = build_chunks(versions, [source], emb.model)
    vecs = await emb.embed("retrieval.index", [c.embed_text for c in chunks])
    meta = IndexMeta(
        corpus_hash="contract",
        embedding_model=emb.model,
        dim=emb.dim,
        tokenizer="syllable_bigram@1",
        chunk_count=len(chunks),
        synced_at=datetime(2026, 12, 6, tzinfo=UTC),
    )
    return Corpus(
        [source], versions, chunks, {c.chunk_id: v for c, v in zip(chunks, vecs, strict=True)}, meta
    )


async def _hybrid(repo: Any) -> LawStore:
    store = HybridLawStore(repo, FakeEmbeddingClient(), MemoryTraceSink())
    await store.start()
    return store


async def _in_memory() -> AsyncIterator[LawStore]:
    yield InMemoryLawStore.load(FAKE_LAWS_PATH)


async def _hybrid_memory() -> AsyncIterator[LawStore]:
    c = await _fake_corpus()
    yield await _hybrid(MemoryLawRepo(c.sources, c.versions, c.chunks, c.tokens, c.vectors, c.meta))


async def _hybrid_postgres() -> AsyncIterator[LawStore]:
    c = await _fake_corpus()
    async for repo in _pg_repo(c):
        yield await _hybrid(repo)


_FACTORIES: dict[str, Callable[[], AsyncIterator[LawStore]]] = {
    "in_memory": _in_memory,
    "hybrid_memory": _hybrid_memory,
    "hybrid_postgres": _hybrid_postgres,
}


@pytest.fixture(params=list(_FACTORIES))
async def store(request: pytest.FixtureRequest) -> AsyncIterator[LawStore]:
    if request.param == "hybrid_postgres" and not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    async for s in _FACTORIES[request.param]():
        yield s


async def test_get_returns_none_when_article_expired(store: LawStore) -> None:
    assert await store.get("01/2026/TEST", "3", ON_DATE) is None


async def test_get_finds_article_with_normalized_keys(store: LawStore) -> None:
    art = await store.get(" 01/2026/test ", "Điều 2.", ON_DATE)
    assert art is not None
    assert isinstance(art, Article)
    assert art.law == "01/2026/TEST"
    assert art.article == "2"
    assert art.text


async def test_search_only_returns_articles_valid_on_date(store: LawStore) -> None:
    hits = await store.search("quy tắc", ON_DATE, k=10)
    assert all(isinstance(h, ArticleHit) for h in hits)
    assert "3" not in {h.article for h in hits}


async def test_search_word_overlap_ranks_matching_articles_first(store: LawStore) -> None:
    hits = await store.search("nghĩa vụ của các bên", ON_DATE, k=4)
    assert hits, "phải có kết quả"
    assert hits[0].article == "2"


async def test_search_prefer_laws_does_not_filter(store: LawStore) -> None:
    without = await store.search("quy tắc", ON_DATE, k=10)
    with_prefer = await store.search("quy tắc", ON_DATE, k=10, prefer_laws=["01/2026/TEST"])
    assert {h.article for h in without} == {h.article for h in with_prefer}


