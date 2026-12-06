"""Đường nối sync -> Postgres -> HybridLawStore (cần `TEST_DATABASE_URL`, thiếu thì SKIP)."""

from __future__ import annotations

import os
import shutil
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from src.agent.trace import MemoryTraceSink
from src.llm.embeddings import FakeEmbeddingClient
from src.retrieval.corpus import load_corpus
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.repo import PgLawRepo
from src.retrieval.sync import sync_corpus
from src.storage.postgres import make_engine
from tests.retrieval.test_repo_contract import _alembic, _drop_all

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
QUERY_MARKER = "MARKER-e2e-77"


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


async def test_sync_then_hybrid_store_returns_verbatim_text(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    laws = tmp_path / "laws"
    shutil.copytree(FIXTURE, laws)
    emb = FakeEmbeddingClient()
    await sync_corpus(engine, laws, emb, "syllable_bigram")

    trace = MemoryTraceSink()
    store = HybridLawStore(PgLawRepo(engine), emb, trace)
    await store.start()
    assert store.status == "ok"

    _, versions = load_corpus(laws, gated_only=True)
    assert versions
    for v in versions:
        art = await store.get(v.law.lower(), f"Điều {v.article.upper()}.", v.effective_from)
        assert art is not None, v.version_id
        assert art.text == v.text, v.version_id  # nguyên văn, không đổi một ký tự

    first = versions[0]
    hits = await store.search(f"{QUERY_MARKER} {first.title}", first.effective_from, k=5)
    assert hits
    rec = trace.records[-1]
    assert rec["kind"] == "retrieval_search" and rec["mode"] == "hybrid"
    assert rec["ok"] is True and QUERY_MARKER not in repr(trace.records)
    assert "query" not in rec
    assert await store.get(first.law, first.article, date(1999, 1, 1)) is None
