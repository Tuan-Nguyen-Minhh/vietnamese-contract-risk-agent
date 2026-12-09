"""Đồng bộ `laws/` vào Postgres (spec kho luật §8.5).

Test thuần và test engine giả luôn chạy; test Postgres chạy khi có `TEST_DATABASE_URL`
(Postgres có pgvector), thiếu thì SKIP.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
import yaml
from sqlalchemy.ext.asyncio import AsyncEngine

from src.llm.embeddings import EmbeddingUnavailable, FakeEmbeddingClient
from src.retrieval import tables as t
from src.retrieval.chunking import Chunk
from src.retrieval.sync import SyncAborted, SyncReport, plan_sync, sync_corpus
from src.storage.postgres import make_engine
from tests.retrieval.test_repo_contract import _alembic, _drop_all

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
GATED = "01/2026/TEST"
UNGATED = "02/2026/NĐ-TEST"
TOKENIZER = "syllable_bigram"
TOKENIZER_ID = "syllable_bigram@1"


def _chunk(h: str) -> Chunk:
    return Chunk(
        chunk_id=h[:16],
        version_id="v",
        law=GATED,
        article="1",
        clause=None,
        embed_text=h,
        content_hash=h,
    )


def test_plan_sync_is_pure_set_arithmetic() -> None:
    chunks = [_chunk("a" * 20), _chunk("b" * 20)]
    plan = plan_sync(chunks, {"a" * 20, "c" * 20})
    assert [c.content_hash for c in plan.to_embed] == ["b" * 20]
    assert plan.keep == ["a" * 20]
    assert plan.to_delete == ["c" * 20]


def test_embed_batches_respect_char_budget_and_count() -> None:
    """Batch embed không vượt ngân sách ký tự (provider giới hạn tổng token/request)."""
    from src.retrieval.sync import MAX_BATCH_CHARS, _embed_batches

    chunks = [_chunk("a" * 15000), _chunk("b" * 15000), _chunk("c" * 1000)]
    batches = _embed_batches(chunks, batch_size=64)
    assert [[len(c.embed_text) for c in b] for b in batches] == [[15000], [15000, 1000]]
    assert all(
        sum(len(c.embed_text) for c in b) <= MAX_BATCH_CHARS or len(b) == 1 for b in batches
    )
    tiny = [_chunk(ch * 10) for ch in "abcde"]
    assert [len(b) for b in _embed_batches(tiny, batch_size=2)] == [2, 2, 1]


def test_embed_batches_single_oversize_chunk_goes_alone() -> None:
    from src.retrieval.sync import _embed_batches

    chunks = [_chunk("a" * 30000), _chunk("b" * 10)]
    batches = _embed_batches(chunks, batch_size=64)
    assert [[len(c.embed_text) for c in b] for b in batches] == [[30000], [10]]


@pytest.fixture
def laws_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "laws"
    shutil.copytree(FIXTURE, dst)
    return dst


def _edit(path: Path, fn: Callable[[Any], None]) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _gate_second(laws: Path, reviewed_by: str | None = "test", confirmed: bool = True) -> None:
    def fn(d: Any) -> None:
        d[1]["number_confirmed"] = confirmed
        d[1]["reviewed_by"] = reviewed_by

    _edit(laws / "sources.yaml", fn)


class CountingEngine:
    """Engine giả: đếm số lần mở kết nối."""

    def __init__(self) -> None:
        self.opened = 0

    def begin(self) -> Any:
        self.opened += 1
        raise AssertionError("không được mở kết nối")

    def connect(self) -> Any:
        self.opened += 1
        raise AssertionError("không được mở kết nối")


async def test_gated_validate_error_aborts_before_any_db_access(laws_dir: Path) -> None:
    _edit(laws_dir / "sources.yaml", lambda d: d[0].update(expected_articles=99))
    engine = CountingEngine()
    with pytest.raises(SyncAborted) as exc:
        await sync_corpus(engine, laws_dir, FakeEmbeddingClient(), TOKENIZER)  # type: ignore[arg-type]
    assert exc.value.issues and all(i.law == GATED for i in exc.value.issues)
    assert engine.opened == 0


async def test_wrong_embedding_dim_aborts_before_embedding(laws_dir: Path) -> None:
    engine = CountingEngine()
    emb = FakeEmbeddingClient(dim=8)
    with pytest.raises(ValueError, match="1024"):
        await sync_corpus(engine, laws_dir, emb, TOKENIZER)  # type: ignore[arg-type]
    assert emb.calls == [] and engine.opened == 0


# ---------------------------------------------------------------------------
# Postgres
# ---------------------------------------------------------------------------


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    eng = make_engine(url)
    await _drop_all(eng)
    up = _alembic("upgrade", "head", url=url)
    assert up.returncode == 0, up.stderr
    try:
        yield eng
    finally:
        await _drop_all(eng)
        await eng.dispose()


async def _count(engine: AsyncEngine, table: sa.Table, where: Any = None) -> int:
    stmt = sa.select(sa.func.count()).select_from(table)
    if where is not None:
        stmt = stmt.where(where)
    async with engine.connect() as conn:
        return int((await conn.execute(stmt)).scalar_one())


async def _hashes(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(sa.select(t.law_chunks.c.content_hash))
        return {r[0] for r in rows}


async def _meta_row(engine: AsyncEngine) -> Any:
    async with engine.connect() as conn:
        return (await conn.execute(sa.select(t.law_index_meta))).one_or_none()


async def _sync(
    engine: AsyncEngine, laws: Path, emb: FakeEmbeddingClient | None = None, **kw: Any
) -> tuple[SyncReport, FakeEmbeddingClient]:
    emb = emb or FakeEmbeddingClient()
    return await sync_corpus(engine, laws, emb, TOKENIZER, **kw), emb


def _edit_clause_two(laws: Path) -> None:
    def fn(d: Any) -> None:
        art = d["articles"][1]
        art["text"] = art["text"].replace("Khoản giả hai.", "Khoản giả hai đã sửa.")
        art["clauses"][1]["text"] = "Khoản giả hai đã sửa."

    _edit(laws / "parsed" / "01-2026-test.yaml", fn)


async def test_first_sync_then_idempotent(engine: AsyncEngine, laws_dir: Path) -> None:
    report, emb = await _sync(engine, laws_dir)
    n = await _count(engine, t.law_chunks)
    assert n > 0 and report.added == n and report.kept == 0 and report.deleted == 0
    assert emb.calls and all(p == "retrieval.index" for p, _ in emb.calls)
    assert report.tokens_embedded > 0 and not report.dry_run
    assert report.synced_laws == [GATED]
    meta = await _meta_row(engine)
    assert meta.chunk_count == n and meta.embedding_model == emb.model
    assert meta.tokenizer == TOKENIZER_ID and meta.dim == emb.dim and meta.id == 1

    report2, emb2 = await _sync(engine, laws_dir)
    assert report2.added == 0 and report2.deleted == 0 and report2.kept == n
    assert emb2.calls == []
    assert await _count(engine, t.law_chunks) == n


async def test_ungated_document_is_skipped_and_its_issues_do_not_block(
    engine: AsyncEngine, laws_dir: Path
) -> None:
    _edit(laws_dir / "sources.yaml", lambda d: d[1].update(expected_articles=7))
    report, _ = await _sync(engine, laws_dir)
    assert report.ungated_issues > 0
    assert report.synced_laws == [GATED]
    assert (UNGATED, "number_unconfirmed") in report.skipped_laws
    assert await _count(engine, t.law_documents, t.law_documents.c.law == UNGATED) == 0
    assert await _count(engine, t.law_chunks, t.law_chunks.c.law == UNGATED) == 0
    assert await _count(engine, t.law_chunks) > 0


async def test_not_reviewed_reason(engine: AsyncEngine, laws_dir: Path) -> None:
    _gate_second(laws_dir, reviewed_by=None)
    report, _ = await _sync(engine, laws_dir)
    assert (UNGATED, "not_reviewed") in report.skipped_laws


async def test_edit_one_clause_keeps_other_chunks(engine: AsyncEngine, laws_dir: Path) -> None:
    await _sync(engine, laws_dir)
    before = await _hashes(engine)
    _edit_clause_two(laws_dir)
    report, emb = await _sync(engine, laws_dir)
    after = await _hashes(engine)
    assert report.added == 1 and report.deleted == 1
    assert report.kept == len(before) - 1
    assert len(before & after) == len(before) - 1  # đoạn giữ nguyên không bị cascade
    assert sum(n for _, n in emb.calls) == 1
    meta = await _meta_row(engine)
    assert meta.chunk_count == len(after)


async def test_removing_article_deletes_its_chunks(engine: AsyncEngine, laws_dir: Path) -> None:
    await _sync(engine, laws_dir)
    five_a = await _count(engine, t.law_chunks, t.law_chunks.c.article == "5a")
    assert five_a > 0
    _edit(laws_dir / "sources.yaml", lambda d: d[0].update(expected_articles=5))
    _edit(laws_dir / "parsed" / "01-2026-test.yaml", lambda d: d["articles"].pop())
    report, _ = await _sync(engine, laws_dir)
    assert report.deleted == five_a and report.added == 0
    assert await _count(engine, t.law_chunks, t.law_chunks.c.article == "5a") == 0
    v = t.law_article_versions
    assert await _count(engine, v, v.c.article == "5a") == 0


async def test_dry_run_changes_nothing(engine: AsyncEngine, laws_dir: Path) -> None:
    report, emb = await _sync(engine, laws_dir, dry_run=True)
    assert report.dry_run and report.tokens_estimated > 0 and report.tokens_embedded == 0
    assert report.added > 0 and emb.calls == []
    assert await _count(engine, t.law_chunks) == 0
    assert await _count(engine, t.law_documents) == 0
    assert await _meta_row(engine) is None

    await _sync(engine, laws_dir)
    before = await _hashes(engine)
    _edit_clause_two(laws_dir)
    report2, emb2 = await _sync(engine, laws_dir, dry_run=True)
    assert report2.added == 1 and report2.deleted == 1 and emb2.calls == []
    assert await _hashes(engine) == before


class FlakyEmbedder(FakeEmbeddingClient):
    """Lô thứ `fail_on` (đếm từ 1) ném `bad_vector`."""

    def __init__(self, fail_on: int) -> None:
        super().__init__()
        self.fail_on = fail_on

    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]:
        if len(self.calls) + 1 == self.fail_on:
            self.calls.append((purpose, len(texts)))
            raise EmbeddingUnavailable("bad_vector")
        return await super().embed(purpose, texts)


async def test_embedding_failure_in_second_batch_writes_nothing(
    engine: AsyncEngine, laws_dir: Path
) -> None:
    await _sync(engine, laws_dir)
    before = await _hashes(engine)
    meta_before = await _meta_row(engine)
    n_docs = await _count(engine, t.law_documents)
    _edit_clause_two(laws_dir)
    _edit(laws_dir / "parsed" / "01-2026-test.yaml", lambda d: d["articles"][0].update(title="Đổi"))
    flaky = FlakyEmbedder(fail_on=2)
    with pytest.raises(EmbeddingUnavailable):
        await _sync(engine, laws_dir, flaky, batch_size=1)
    assert len(flaky.calls) == 2
    assert await _hashes(engine) == before
    assert await _meta_row(engine) == meta_before
    assert await _count(engine, t.law_documents) == n_docs

    report, _ = await _sync(engine, laws_dir, batch_size=1)
    assert report.added == 2 and report.deleted == 2


async def test_gated_error_aborts_without_touching_existing_rows(
    engine: AsyncEngine, laws_dir: Path
) -> None:
    await _sync(engine, laws_dir)
    before = await _hashes(engine)
    _edit(laws_dir / "sources.yaml", lambda d: d[0].update(expected_articles=99))
    with pytest.raises(SyncAborted):
        await _sync(engine, laws_dir)
    assert await _hashes(engine) == before


async def test_un_gating_removes_document_versions_and_chunks(
    engine: AsyncEngine, laws_dir: Path
) -> None:
    _gate_second(laws_dir)
    report, _ = await _sync(engine, laws_dir)
    assert set(report.synced_laws) == {GATED, UNGATED}
    second = t.law_chunks.c.law == UNGATED
    n_second = await _count(engine, t.law_chunks, second)
    assert n_second > 0
    assert await _count(engine, t.law_documents, t.law_documents.c.law == UNGATED) == 1

    _gate_second(laws_dir, reviewed_by=None)
    report2, _ = await _sync(engine, laws_dir)
    assert report2.deleted == n_second and report2.added == 0
    assert (UNGATED, "not_reviewed") in report2.skipped_laws
    assert await _count(engine, t.law_documents, t.law_documents.c.law == UNGATED) == 0
    v = t.law_article_versions.c
    assert await _count(engine, t.law_article_versions, v.law == UNGATED) == 0
    assert await _count(engine, t.law_chunks, second) == 0
    assert await _count(engine, t.law_chunks) > 0


@pytest.mark.parametrize("stored", ["pyvi@1", "syllable_bigram@0", "syllable_bigram"])
async def test_changing_tokenizer_or_version_retokenizes_kept_chunks(
    engine: AsyncEngine, laws_dir: Path, stored: str
) -> None:
    await _sync(engine, laws_dir)
    async with engine.begin() as conn:
        await conn.execute(sa.update(t.law_chunks).values(tokens=["cu"]))
        await conn.execute(sa.update(t.law_index_meta).values(tokenizer=stored))
    report, emb = await _sync(engine, laws_dir)
    assert report.added == 0 and emb.calls == []
    async with engine.connect() as conn:
        rows = (await conn.execute(sa.select(t.law_chunks.c.tokens))).all()
    assert rows and all(r[0] != ["cu"] for r in rows)
    assert (await _meta_row(engine)).tokenizer == TOKENIZER_ID


# ---------------------------------------------------------------------------
# scripts/laws/sync_db.py
# ---------------------------------------------------------------------------


def test_script_requires_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.laws import sync_db

    monkeypatch.setattr(sync_db, "load_dotenv", lambda: None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert sync_db.main(["--dry-run"]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err


def test_script_requires_embeddings_config(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from scripts.laws import sync_db

    monkeypatch.setattr(sync_db, "load_dotenv", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    missing = tmp_path / "nope.yaml"
    assert sync_db.main(["--config", str(missing)]) == 1
    assert "llm.example.yaml" in capsys.readouterr().err


def test_default_embedder_uses_long_timeout_for_indexing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Đồng bộ embed batch dài: timeout lập chỉ mục phải lớn hơn timeout truy vấn (3 giây)."""
    from unittest.mock import MagicMock

    from scripts.laws import sync_db
    from src.llm.config import load_llm_config

    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    cfg_path = Path(__file__).parent.parent.parent / "config" / "llm.example.yaml"
    cfg = load_llm_config(cfg_path)
    assert cfg.embeddings is not None
    emb = sync_db._default_embedder(cfg.embeddings, MagicMock(), dry_run=False)  # type: ignore[arg-type]
    assert emb._timeout_s >= 30  # type: ignore[attr-defined]


async def test_script_prints_one_line_report(
    engine: AsyncEngine,
    laws_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from scripts.laws import sync_db

    monkeypatch.setattr(sync_db, "load_dotenv", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    cfg = Path(__file__).parent.parent.parent / "config" / "llm.example.yaml"
    emb = FakeEmbeddingClient()
    # main chạy event loop riêng: tạo engine mới trong factory, cùng URL test.
    url = os.environ["TEST_DATABASE_URL"]
    code = await asyncio.to_thread(
        sync_db.main,
        ["--laws-dir", str(laws_dir), "--config", str(cfg)],
        engine_factory=lambda _u: make_engine(url),
        embedder_factory=lambda _c, _e, _d: emb,
    )
    out = capsys.readouterr().out.strip().splitlines()
    assert code == 0 and len(out) == 1 and "đoạn thêm" in out[0]
    assert await _count(engine, t.law_chunks) > 0
