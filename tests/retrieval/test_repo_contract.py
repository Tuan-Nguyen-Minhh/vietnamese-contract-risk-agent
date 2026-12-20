"""Hợp đồng `LawRepo`: bản memory luôn chạy, bản Postgres khi có `TEST_DATABASE_URL` (pgvector)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncEngine

from src.llm.embeddings import FakeEmbeddingClient
from src.retrieval import tables as t
from src.retrieval.chunking import Chunk, build_chunks
from src.retrieval.corpus import load_corpus
from src.retrieval.models import ArticleVersion, LawSource, make_version_id
from src.retrieval.repo import (
    HNSW_EF_SEARCH,
    HNSW_SESSION_SETTINGS,
    IndexMeta,
    LawRepo,
    MemoryLawRepo,
    PgLawRepo,
    dense_search_stmt,
)
from src.retrieval.tokenize import syllable_bigram
from src.storage.postgres import make_engine
from src.storage.tables import metadata

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "laws_pipeline"
LAW = "01/2026/TEST"
ON = date(2026, 3, 15)
FAKE_COUNT = 60


class Corpus:
    def __init__(
        self,
        sources: list[LawSource],
        versions: list[ArticleVersion],
        chunks: list[Chunk],
        vectors: dict[str, list[float]],
        meta: IndexMeta,
    ) -> None:
        self.sources = sources
        self.versions = versions
        self.chunks = chunks
        self.vectors = vectors
        self.meta = meta
        self.tokens = {c.chunk_id: syllable_bigram(c.embed_text) for c in chunks}
        self.models: dict[str, str] = {}  # chunk_id -> model khác meta (mặc định = meta)

    def chunk_of(self, article: str) -> Chunk:
        return next(c for c in self.chunks if c.article == article)


@pytest.fixture
async def corpus() -> Corpus:
    sources, versions = load_corpus(FIXTURE, gated_only=True)
    assert {s.law for s in sources} == {LAW}
    emb = FakeEmbeddingClient()
    chunks = build_chunks(versions, sources, emb.model)
    vecs = await emb.embed("retrieval.index", [c.embed_text for c in chunks])
    vectors = {c.chunk_id: v for c, v in zip(chunks, vecs, strict=True)}
    # 60 đoạn giả của Điều 3 (đã hết hiệu lực), vector trùng đúng với một đoạn của Điều 2:
    # gần truy vấn hơn mọi đoạn khác, nên nếu không lọc ngày thì chiếm hết top 50.
    v3 = next(v for v in versions if v.article == "3")
    q = vectors[next(c.chunk_id for c in chunks if c.article == "2")]
    for i in range(FAKE_COUNT):
        cid = f"fake{i:03d}"
        chunks.append(
            Chunk(
                chunk_id=cid,
                version_id=v3.version_id,
                law=v3.law,
                article="3",
                clause=f"x{i}",
                embed_text=f"đoạn giả {i}",
                content_hash=f"hash-fake-{i}",
            )
        )
        vectors[cid] = q
    meta = IndexMeta(
        corpus_hash="h",
        embedding_model=emb.model,
        dim=emb.dim,
        tokenizer="syllable_bigram@1",
        chunk_count=len(chunks),
        synced_at=datetime(2026, 12, 6, tzinfo=UTC),
    )
    return Corpus(sources, versions, chunks, vectors, meta)


def _alembic(*args: str, url: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DATABASE_URL": url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


async def _drop_all(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.execute(sa.text("DROP TABLE IF EXISTS alembic_version"))


async def _load_postgres(engine: AsyncEngine, c: Corpus, with_meta: bool = True) -> None:
    async with engine.begin() as conn:
        for s in c.sources:
            await conn.execute(
                sa.insert(t.law_documents).values(
                    law=s.law,
                    doc_type=s.doc_type,
                    name=s.name,
                    short_label=s.short_label,
                    effective_from=s.effective_from,
                    source_url=s.source_url,
                    consolidated=s.consolidated,
                )
            )
        await conn.execute(
            sa.insert(t.law_article_versions),
            [
                {
                    "law": v.law,
                    "article": v.article,
                    "version_id": v.version_id,
                    "title": v.title,
                    "text": v.text,
                    "effective_from": v.effective_from,
                    "effective_to": v.effective_to,
                }
                for v in c.versions
            ],
        )
        await conn.execute(
            sa.insert(t.law_chunks),
            [
                {
                    "id": ch.chunk_id,
                    "version_id": ch.version_id,
                    "law": ch.law,
                    "article": ch.article,
                    "clause": ch.clause,
                    "embed_text": ch.embed_text,
                    "content_hash": ch.content_hash,
                    "tokens": c.tokens[ch.chunk_id],
                    "embedding": c.vectors[ch.chunk_id],
                    "embedding_model": c.models.get(ch.chunk_id, c.meta.embedding_model),
                }
                for ch in c.chunks
            ],
        )
        if not with_meta:
            return
        await conn.execute(
            sa.insert(t.law_index_meta).values(
                id=1,
                corpus_hash=c.meta.corpus_hash,
                embedding_model=c.meta.embedding_model,
                dim=c.meta.dim,
                tokenizer=c.meta.tokenizer,
                chunk_count=c.meta.chunk_count,
                synced_at=c.meta.synced_at,
            )
        )


def _memory(c: Corpus, with_meta: bool = True) -> MemoryLawRepo:
    return MemoryLawRepo(
        c.sources,
        c.versions,
        c.chunks,
        c.tokens,
        c.vectors,
        c.meta if with_meta else None,
        models=c.models,
    )


async def _pg_repo(c: Corpus, with_meta: bool = True) -> AsyncIterator[LawRepo]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    await _drop_all(engine)
    up = _alembic("upgrade", "head", url=url)
    assert up.returncode == 0, up.stderr
    try:
        await _load_postgres(engine, c, with_meta)
        yield PgLawRepo(engine)
    finally:
        await _drop_all(engine)
        await engine.dispose()


async def _repos(c: Corpus, with_meta: bool = True) -> AsyncIterator[LawRepo]:
    """Mọi repo của hợp đồng: memory, và postgres nếu có `TEST_DATABASE_URL`."""
    yield _memory(c, with_meta)
    if os.environ.get("TEST_DATABASE_URL"):
        async for r in _pg_repo(c, with_meta):
            yield r


@pytest.fixture(params=["memory", "postgres"])
async def repo(request: pytest.FixtureRequest, corpus: Corpus) -> AsyncIterator[LawRepo]:
    if request.param == "memory":
        yield _memory(corpus)
        return
    async for r in _pg_repo(corpus):
        yield r


async def test_get_version_respects_dates(repo: LawRepo) -> None:
    assert await repo.get_version(LAW, "3", ON) is None
    got = await repo.get_version(LAW, "3", date(2025, 12, 31))
    assert got is not None
    version, source = got
    assert version.article == "3" and version.law == LAW
    assert version.version_id == make_version_id(LAW, "3", version.effective_from)
    assert source.law == LAW and source.short_label == "Luật Thử nghiệm"
    assert await repo.get_version(LAW, "5", date(2024, 6, 30)) is None
    assert await repo.get_version(LAW, "5", date(2024, 7, 1)) is not None


async def test_get_version_accepts_loose_names(repo: LawRepo) -> None:
    got = await repo.get_version(" 01/2026/test ", "Điều 2.", ON)
    assert got is not None and got[0].article == "2"


async def test_dense_search_ranks_exact_and_filters_dates(repo: LawRepo, corpus: Corpus) -> None:
    q = corpus.vectors[corpus.chunk_of("2").chunk_id]
    hits = await repo.dense_search(q, ON, 5)
    assert hits and hits[0].article == "2" and hits[0].law == LAW
    assert hits[0].chunk_id == corpus.chunk_of("2").chunk_id
    assert all(h.article not in {"3", "4"} for h in hits)
    assert all(not h.chunk_id.startswith("fake") for h in hits)


async def test_count_valid_chunks(repo: LawRepo, corpus: Corpus) -> None:
    expected = sum(1 for c in corpus.chunks if c.article not in {"3", "4"})
    assert expected > 0
    assert await repo.count_valid_chunks(ON) == expected


async def test_dense_filter_runs_before_limit(repo: LawRepo, corpus: Corpus) -> None:
    q = corpus.vectors[corpus.chunk_of("2").chunk_id]
    valid = await repo.count_valid_chunks(ON)
    hits = await repo.dense_search(q, ON, 50)
    assert len(hits) == min(50, valid)
    assert all(h.article != "3" for h in hits)
    assert len({h.chunk_id for h in hits}) == len(hits)


async def test_get_version_source_has_slug(repo: LawRepo) -> None:
    got = await repo.get_version(LAW, "2", ON)
    assert got is not None and got[1].slug == "01-2026-test"


async def test_dense_excludes_other_embedding_model(corpus: Corpus) -> None:
    other = corpus.chunk_of("2")
    stale = other.model_copy(update={"chunk_id": "stale0", "content_hash": "hash-stale"})
    c2 = Corpus(
        corpus.sources,
        corpus.versions,
        [*corpus.chunks, stale],
        {**corpus.vectors, "stale0": corpus.vectors[other.chunk_id]},
        corpus.meta,
    )
    c2.tokens["stale0"] = ["x"]
    c2.models = {"stale0": "old-model"}
    q = corpus.vectors[other.chunk_id]
    async for r in _repos(c2):
        hits = await r.dense_search(q, ON, 50)
        assert "stale0" not in {h.chunk_id for h in hits}
        assert other.chunk_id in {h.chunk_id for h in hits}


async def test_dense_empty_without_meta(corpus: Corpus) -> None:
    async for r in _repos(corpus, with_meta=False):
        assert await r.meta() is None
        assert await r.dense_search(corpus.vectors[corpus.chunk_of("2").chunk_id], ON, 5) == []


async def test_meta_and_chunk_rows(repo: LawRepo, corpus: Corpus) -> None:
    meta = await repo.meta()
    assert meta is not None
    assert meta.corpus_hash == "h" and meta.dim == 1024 and meta.chunk_count == len(corpus.chunks)
    rows = {r.chunk_id: r for r in await repo.chunk_rows()}
    assert set(rows) == {c.chunk_id for c in corpus.chunks}
    ch = corpus.chunk_of("2")
    r = rows[ch.chunk_id]
    assert r.tokens == corpus.tokens[ch.chunk_id]
    assert r.embed_text == ch.embed_text and r.clause == ch.clause
    assert r.effective_from == next(
        v.effective_from for v in corpus.versions if v.version_id == ch.version_id
    )
    assert rows["fake000"].effective_to == date(2025, 12, 31)


async def test_postgres_alembic_check_clean() -> None:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    await _drop_all(engine)
    try:
        assert _alembic("upgrade", "head", url=url).returncode == 0
        res = _alembic("check", url=url)
        assert res.returncode == 0, res.stdout + res.stderr
    finally:
        await _drop_all(engine)
        await engine.dispose()


# --- Kiểm tra không cần DB ---------------------------------------------------


def test_dense_sql_filters_date_then_orders_by_cosine() -> None:
    stmt = dense_search_stmt([0.5, 0.5], ON, 50)
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "JOIN law_article_versions" in sql
    assert "law_article_versions.version_id = law_chunks.version_id" in sql
    assert "law_article_versions.effective_from <=" in sql
    assert "law_article_versions.effective_to IS NULL" in sql
    assert "law_chunks.embedding_model =" in sql
    assert "law_chunks.embedding <=> %(embedding_1)s" in sql
    assert sql.index("WHERE") < sql.index("ORDER BY") < sql.index("LIMIT")
    params = stmt.compile(dialect=postgresql.dialect()).params
    assert 50 in params.values()
    assert any(isinstance(v, list | np.ndarray) or hasattr(v, "tolist") for v in params.values())
    # vector là tham số ràng buộc, không nội suy vào chuỗi SQL
    assert "0.5" not in sql


MIGRATION = ROOT / "migrations" / "versions" / "0002_law_tables.py"


class _Sink:
    def write(self, _: str) -> int:
        return 0

    def flush(self) -> None:
        return None


class _Recorder:
    def __init__(self, ops: Operations) -> None:
        self._ops = ops
        self.tables: dict[str, set[str]] = {}
        self.indexes: set[str] = set()
        self.executed: list[str] = []

    def create_table(self, name: str, *items: Any, **kw: Any) -> None:
        self.tables[name] = {c.name for c in items if hasattr(c, "type") and hasattr(c, "name")}
        self._ops.create_table(name, *items, **kw)

    def create_index(self, name: str, *a: Any, **kw: Any) -> None:
        self.indexes.add(name)
        self._ops.create_index(name, *a, **kw)

    def execute(self, stmt: Any, *a: Any, **kw: Any) -> None:
        self.executed.append(str(stmt))
        self._ops.execute(stmt, *a, **kw)


def test_migration_0002_matches_law_tables() -> None:
    spec = importlib.util.spec_from_file_location("m0002", MIGRATION)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "0002" and mod.down_revision == "0001"
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": _Sink()}
    )
    with Operations.context(ctx) as ops:
        rec = _Recorder(ops)
        mod.op = rec
        mod.upgrade()
    law_tables = {n: tbl for n, tbl in metadata.tables.items() if n.startswith("law_")}
    assert set(law_tables) == {
        "law_documents",
        "law_article_versions",
        "law_chunks",
        "law_index_meta",
    }
    assert rec.tables == {n: {c.name for c in tbl.columns} for n, tbl in law_tables.items()}
    expected_indexes = {
        i.name for tbl in law_tables.values() for i in tbl.indexes
    } - {"ix_law_chunks_embedding_hnsw"}
    assert rec.indexes == expected_indexes
    assert any("CREATE EXTENSION IF NOT EXISTS vector" in s for s in rec.executed)
    assert not any("hnsw" in s.lower() or "ivfflat" in s.lower() for s in rec.executed)
    assert t.law_chunks.c.embedding.type.dim == t.EMBED_DIM == 1024  # type: ignore[attr-defined]


def test_hnsw_session_settings_enable_iterative_scan() -> None:
    assert HNSW_EF_SEARCH == 60
    assert len(HNSW_SESSION_SETTINGS) == 1
    sql = HNSW_SESSION_SETTINGS[0]
    assert "set_config('hnsw.iterative_scan', 'strict_order', true)" in sql
    assert "set_config('hnsw.ef_search', '60', true)" in sql


def test_migration_0003_creates_hnsw_index() -> None:
    path = ROOT / "migrations" / "versions" / "0003_law_hnsw.py"
    spec = importlib.util.spec_from_file_location("m0003", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "0003" and mod.down_revision == "0002"

    created: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    dropped: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class _Op:
        @staticmethod
        def create_index(*a: Any, **kw: Any) -> None:
            created.append((a, kw))

        @staticmethod
        def drop_index(*a: Any, **kw: Any) -> None:
            dropped.append((a, kw))

    mod.op = _Op()
    mod.upgrade()
    assert len(created) == 1
    args, kwargs = created[0]
    assert args == ("ix_law_chunks_embedding_hnsw", "law_chunks", ["embedding"])
    assert kwargs["postgresql_using"] == "hnsw"
    assert kwargs["postgresql_ops"] == {"embedding": "vector_cosine_ops"}
    mod.downgrade()
    assert dropped and dropped[0][0][0] == "ix_law_chunks_embedding_hnsw"
    assert dropped[0][1]["table_name"] == "law_chunks"


async def test_get_versions_batch(repo: LawRepo, corpus: Corpus) -> None:
    keys = [(" 01/2026/test ", "Điều 2."), (LAW, "3"), (LAW, "5a"), (LAW, "nope")]
    got = await repo.get_versions(keys, ON)
    assert set(got) == {(LAW, "2"), (LAW, "5a")}  # Điều 3 hết hiệu lực, "nope" không có
    version, source = got[(LAW, "2")]
    assert version.article == "2" and source.short_label == "Luật Thử nghiệm"
    single = await repo.get_version(LAW, "2", ON)
    assert single is not None and single[0] == version
    old = await repo.get_versions([(LAW, "3")], date(2025, 12, 31))
    assert set(old) == {(LAW, "3")}
    assert await repo.get_versions([], ON) == {}
