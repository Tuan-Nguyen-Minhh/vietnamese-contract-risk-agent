"""Test `HybridLawStore` trên `MemoryLawRepo` + `FakeEmbeddingClient` (spec kho luật §9, §12)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from src.agent.context import AgentError
from src.agent.trace import MemoryTraceSink
from src.llm.embeddings import EmbeddingUnavailable, FakeEmbeddingClient
from src.retrieval.chunking import build_chunks
from src.retrieval.corpus import load_corpus
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.models import ArticleVersion, LawSource
from src.retrieval.repo import ChunkRow, DenseHit, IndexMeta, LawRepo, MemoryLawRepo
from src.retrieval.tokenize import syllable_bigram

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "laws_pipeline"
LAW = "01/2026/TEST"
ON = date(2026, 3, 15)
BEFORE = date(2025, 12, 31)
MARKER = "MARKER-91c2"


async def make_repo(
    *,
    suffix: str = "",
    id_prefix: str = "",
    corpus_hash: str = "h1",
    model: str | None = None,
    empty: bool = False,
) -> MemoryLawRepo:
    sources, versions = load_corpus(FIXTURE, gated_only=True)
    emb = FakeEmbeddingClient()
    chunks = build_chunks(versions, sources, emb.model)
    chunks = [
        c.model_copy(
            update={"chunk_id": id_prefix + c.chunk_id, "embed_text": c.embed_text + suffix}
        )
        for c in chunks
    ]
    vecs = await emb.embed("retrieval.index", [c.embed_text for c in chunks])
    vectors = {c.chunk_id: v for c, v in zip(chunks, vecs, strict=True)}
    tokens = {c.chunk_id: syllable_bigram(c.embed_text) for c in chunks}
    meta = None
    if not empty:
        meta = IndexMeta(
            corpus_hash=corpus_hash,
            embedding_model=model or emb.model,
            dim=emb.dim,
            tokenizer="syllable_bigram",
            chunk_count=len(chunks),
            synced_at=datetime(2026, 12, 6, tzinfo=UTC),
        )
    return MemoryLawRepo(sources, versions, chunks, tokens, vectors, meta)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def make_store(
    repo: LawRepo,
    embedder: FakeEmbeddingClient | None = None,
    clock: Clock | None = None,
) -> tuple[HybridLawStore, FakeEmbeddingClient, MemoryTraceSink]:
    emb = embedder or FakeEmbeddingClient()
    trace = MemoryTraceSink()
    store = HybridLawStore(repo, emb, trace, clock=clock or Clock())
    await store.start()
    return store, emb, trace


async def test_date_filter_search_and_get() -> None:
    store, _, _ = await make_store(await make_repo())
    assert store.status == "ok"
    hits = await store.search("điều giả", ON, k=10)
    assert hits and {h.article for h in hits}.isdisjoint({"3", "4"})
    before = await store.search("điều giả", BEFORE, k=10)
    assert {"3", "4"} <= {h.article for h in before}
    art = await store.get(LAW, "3", BEFORE)
    assert art is not None and art.article == "3" and art.effective_to == BEFORE
    assert await store.get(LAW, "3", date(2026, 1, 1)) is None


async def test_k_larger_than_valid_articles() -> None:
    store, _, _ = await make_store(await make_repo())
    hits = await store.search("điều giả", ON, k=10)
    assert len(hits) == 4
    assert len({(h.law, h.article) for h in hits}) == 4


async def test_hit_fields() -> None:
    store, _, _ = await make_store(await make_repo())
    hits = await store.search("Khoản giả hai", ON, k=3)
    top = hits[0]
    assert top.article == "2" and top.law == LAW
    assert top.label == "Điều 2 Luật Thử nghiệm"
    assert top.title == "Điều giả số hai"
    assert "Khoản giả hai" in top.snippet and len(top.snippet) <= 300


async def test_get_label_and_loose_names() -> None:
    store, emb, _ = await make_store(await make_repo())
    art = await store.get(" 01/2026/test ", "Điều 2.", ON)
    assert art is not None and art.label == "Điều 2 Luật Thử nghiệm"
    a = await store.get("01/2026/test", "Điều 5A", date(2025, 1, 1))
    b = await store.get("01/2026/test", " 5a. ", date(2025, 1, 1))
    assert a is not None and b is not None
    assert a.article == b.article == "5a"
    assert emb.calls == []  # get không gọi embedding


async def test_embedding_failure_falls_back_to_bm25() -> None:
    emb = FakeEmbeddingClient(fail=EmbeddingUnavailable("rate_limited"))
    store, _, trace = await make_store(await make_repo(), emb)
    hits = await store.search("Khoản giả hai", ON, k=5)
    assert hits and hits[0].article == "2"
    rec = trace.records[-1]
    assert rec["kind"] == "retrieval_search"
    assert rec["mode"] == "bm25_only" and rec["fallback_reason"] == "rate_limited"
    assert rec["k"] == 5 and rec["n_hits"] == len(hits)
    assert "latency_ms" in rec and "dense_latency_ms" in rec and "query" not in rec


async def test_hybrid_trace_ok() -> None:
    store, _, trace = await make_store(await make_repo())
    await store.search("Khoản giả hai", ON, k=5)
    rec = trace.records[-1]
    assert rec["mode"] == "hybrid" and rec["fallback_reason"] is None


async def test_model_mismatch_is_bm25_only_without_embedding_calls() -> None:
    store, emb, trace = await make_store(await make_repo(model="khac"))
    assert store.status == "bm25_only"
    hits = await store.search("Khoản giả hai", ON, k=5)
    assert hits and hits[0].article == "2"
    assert emb.calls == []
    assert trace.records[-1]["mode"] == "bm25_only"


async def test_query_embedding_is_cached() -> None:
    store, emb, _ = await make_store(await make_repo())
    await store.search("Khoản giả hai", ON, k=5)
    await store.search("Khoản giả hai", ON, k=5)
    await store.search("  Khoản giả hai ", ON, k=5)
    assert emb.calls.count(("retrieval.query", 1)) == 1


async def test_prefer_laws_does_not_filter() -> None:
    store, _, _ = await make_store(await make_repo())
    without = await store.search("điều giả", ON, k=10)
    prefer = await store.search("điều giả", ON, k=10, prefer_laws=[LAW.lower()])
    assert {h.article for h in without} == {h.article for h in prefer}
    other = await store.search("điều giả", ON, k=10, prefer_laws=["99/2026/NĐ-CP"])
    assert {h.article for h in other} == {h.article for h in without}


async def test_query_never_in_trace_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    store, _, trace = await make_store(await make_repo())
    await store.search(f"{MARKER} phạt 77%", ON, k=5)
    emb_fail = FakeEmbeddingClient(fail=EmbeddingUnavailable("timeout"))
    store2, _, trace2 = await make_store(await make_repo(), emb_fail)
    await store2.search(f"{MARKER} phạt 77%", ON, k=5)
    for rec in [*trace.records, *trace2.records]:
        assert MARKER not in repr(rec)
    assert MARKER not in caplog.text


async def test_punctuation_only_query() -> None:
    store, _, _ = await make_store(await make_repo(), FakeEmbeddingClient())
    await store.search("!!! 123 ...", ON, k=5)  # không ném
    emb = FakeEmbeddingClient(fail=EmbeddingUnavailable("error"))
    store2, _, _ = await make_store(await make_repo(), emb)
    assert await store2.search("!!! ... ???", ON, k=5) == []
    assert await store2.search("   ", ON, k=5) == []


async def test_empty_corpus() -> None:
    store, emb, trace = await make_store(await make_repo(empty=True))
    assert store.status == "empty"
    assert await store.search("điều giả", ON, k=5) == []
    assert await store.get(LAW, "2", ON) is None
    assert emb.calls == []
    assert trace.records[-1]["n_hits"] == 0


class SwapRepo:
    """Repo chuyển được giữa hai bộ dữ liệu; `chunk_rows` nhường event loop vài lần."""

    def __init__(self, inner: MemoryLawRepo) -> None:
        self.inner = inner

    async def meta(self) -> IndexMeta | None:
        return await self.inner.meta()

    async def chunk_rows(self) -> list[ChunkRow]:
        for _ in range(5):
            await asyncio.sleep(0)
        return await self.inner.chunk_rows()

    async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]:
        return await self.inner.dense_search(q, on_date, limit)

    async def count_valid_chunks(self, on_date: date) -> int:
        return await self.inner.count_valid_chunks(on_date)

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None:
        return await self.inner.get_version(law, article, on_date)

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        return await self.inner.get_versions(keys, on_date)


async def test_hot_reload_is_atomic_per_search() -> None:
    repo = SwapRepo(await make_repo())
    clock = Clock()
    store, _, _ = await make_store(repo, clock=clock)
    old = await store.search("điều giả", ON, k=10)
    assert old and not any("MỚI" in h.snippet for h in old)

    repo.inner = await make_repo(suffix=" MỚI", id_prefix="n-", corpus_hash="h2")
    # Chưa tới 60 giây: vẫn bản cũ.
    clock.now += 30
    assert not any("MỚI" in h.snippet for h in await store.search("điều giả", ON, k=10))

    clock.now += 31
    results = await asyncio.gather(*[store.search("điều giả", ON, k=10) for _ in range(20)])
    for hits in results:
        assert hits
        flags = {"MỚI" in h.snippet for h in hits}
        assert len(flags) == 1, "một kết quả không được trộn bản cũ và bản mới"
    after = await store.search("điều giả", ON, k=10)
    assert after and all("MỚI" in h.snippet for h in after)


async def test_reload_from_empty_to_populated() -> None:
    repo = SwapRepo(await make_repo(empty=True))
    clock = Clock()
    store, _, _ = await make_store(repo, clock=clock)
    assert store.status == "empty"
    repo.inner = await make_repo()
    clock.now += 61
    assert await store.search("điều giả", ON, k=5)
    assert store.status == "ok"


async def test_dense_hits_outside_snapshot_are_dropped() -> None:
    """Dense trả đoạn của bản mới trong lúc chỉ mục là bản cũ: bỏ, không ném."""
    repo = SwapRepo(await make_repo())
    store, _, _ = await make_store(repo)
    repo.inner = await make_repo(suffix=" MỚI", id_prefix="n-", corpus_hash="h1")
    hits = await store.search("điều giả", ON, k=10)
    assert hits and not any("MỚI" in h.snippet for h in hits)


class DownRepo:
    async def meta(self) -> IndexMeta | None:
        raise ConnectionError("db down")

    async def chunk_rows(self) -> list[ChunkRow]:
        raise ConnectionError("db down")

    async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]:
        raise ConnectionError("db down")

    async def count_valid_chunks(self, on_date: date) -> int:
        raise ConnectionError("db down")

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None:
        raise ConnectionError("db down")

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        raise ConnectionError("db down")


async def test_postgres_down_raises_agent_error() -> None:
    store = HybridLawStore(DownRepo(), FakeEmbeddingClient(), MemoryTraceSink(), clock=Clock())
    with pytest.raises(AgentError) as exc:
        await store.start()
    assert exc.value.code == "law_store_unavailable" and exc.value.retryable

    repo = SwapRepo(await make_repo())
    store2, _, _ = await make_store(repo)
    repo.inner = DownRepo()  # type: ignore[assignment]
    with pytest.raises(AgentError) as exc2:
        await store2.get(LAW, "2", ON)
    assert exc2.value.code == "law_store_unavailable"
    assert exc2.value.message == "Không truy cập được kho luật"
    with pytest.raises(AgentError):
        await store2.search("điều giả", ON, k=5)


class SpyRepo(SwapRepo):
    def __init__(self, inner: MemoryLawRepo) -> None:
        super().__init__(inner)
        self.batch_calls = 0
        self.single_calls = 0

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        self.batch_calls += 1
        return await self.inner.get_versions(keys, on_date)

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None:
        self.single_calls += 1
        return await self.inner.get_version(law, article, on_date)


async def test_search_uses_one_batched_version_lookup() -> None:
    repo = SpyRepo(await make_repo())
    store, _, _ = await make_store(repo)
    hits = await store.search("điều giả", ON, k=10)
    assert len(hits) == 4
    assert repo.batch_calls == 1 and repo.single_calls == 0


async def test_reload_on_meta_identity_change_clears_mismatch() -> None:
    repo = SwapRepo(await make_repo(model="khac"))
    clock = Clock()
    store, emb, _ = await make_store(repo, clock=clock)
    assert store.status == "bm25_only"
    await store.search("Khoản giả hai", ON, k=5)
    assert emb.calls == []
    repo.inner = await make_repo()  # cùng corpus_hash "h1", model khớp
    clock.now += 61
    hits = await store.search("Khoản giả hai", ON, k=5)
    assert store.status == "ok" and hits
    assert ("retrieval.query", 1) in emb.calls


async def test_unknown_tokenizer_is_not_a_crash() -> None:
    repo = await make_repo()
    meta = await repo.meta()
    assert meta is not None
    repo._meta = meta.model_copy(update={"tokenizer": "khong_co"})  # noqa: SLF001
    store, _, trace = await make_store(repo)
    assert store.status == "empty"
    assert await store.search("điều giả", ON, k=5) == []
    assert trace.records[-1]["mode"] == "empty"


async def test_trace_marks_errors_and_empty_mode() -> None:
    repo = SwapRepo(await make_repo())
    store, _, trace = await make_store(repo)
    await store.search("điều giả", ON, k=5)
    assert trace.records[-1]["ok"] is True and trace.records[-1]["error_code"] is None
    repo.inner = DownRepo()  # type: ignore[assignment]
    with pytest.raises(AgentError):
        await store.search("điều giả", ON, k=5)
    rec = trace.records[-1]
    assert rec["ok"] is False and rec["error_code"] == "law_store_unavailable"
    assert "query" not in rec


async def test_cache_cleared_with_snapshot_swap() -> None:
    repo = SwapRepo(await make_repo())
    clock = Clock()
    store, emb, _ = await make_store(repo, clock=clock)
    await store.search("Khoản giả hai", ON, k=5)
    repo.inner = await make_repo(corpus_hash="h2")
    clock.now += 61
    await store.search("Khoản giả hai", ON, k=5)
    assert emb.calls.count(("retrieval.query", 1)) == 2
