import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa

from src.jobs.cleanup import cleanup
from src.llm.embeddings import FakeEmbeddingClient
from src.retrieval import tables as law_tables
from src.retrieval.sync import sync_corpus
from src.storage.memory import InMemoryStore
from src.storage.postgres import PostgresStore, make_engine
from src.storage.tables import metadata
from tests.pg_helpers import create_all
from tests.storage.test_store_contract import make_run, make_session

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
LAW_TABLES = (
    law_tables.law_documents,
    law_tables.law_article_versions,
    law_tables.law_chunks,
    law_tables.law_index_meta,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


async def test_cleanup_deletes_only_stale_sessions_and_old_usage() -> None:
    store = InMemoryStore()
    await store.create_session(make_session("old", last_active=NOW - timedelta(days=8)), None)
    await store.create_session(make_session("fresh", last_active=NOW - timedelta(days=6)), None)
    await store.create_session(make_session("busy", last_active=NOW - timedelta(days=9)), None)
    await store.create_run_if_idle(make_run("r1", "busy", "running"))
    today = NOW.date()
    await store.incr_quota("global", "all", today - timedelta(days=3), 10)
    await store.incr_quota("global", "all", today - timedelta(days=1), 10)

    assert await cleanup(store, NOW) == 1
    ids = {s.id for s in await store.list_sessions("h1")}
    assert ids == {"fresh", "busy"}
    assert await store.quota_used("global", "all", today - timedelta(days=3)) == 0
    assert await store.quota_used("global", "all", today - timedelta(days=1)) == 1


async def _law_table_counts(engine) -> dict[str, int]:  # type: ignore[no-untyped-def]
    counts: dict[str, int] = {}
    async with engine.connect() as conn:
        for table in LAW_TABLES:
            counts[table.name] = int(
                (await conn.execute(sa.select(sa.func.count()).select_from(table))).scalar_one()
            )
    return counts


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL chưa đặt"
)
async def test_cleanup_never_touches_law_tables() -> None:
    """Job dọn 7 ngày của backend không xóa dòng nào trong bảng `law_*`
    (spec kho luật §12; plan kho luật Task 10)."""
    engine = make_engine(os.environ["TEST_DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
            await create_all(conn)
        await sync_corpus(engine, FIXTURE, FakeEmbeddingClient(), "syllable_bigram")
        before = await _law_table_counts(engine)
        assert before["law_chunks"] > 0 and before["law_documents"] > 0

        await cleanup(PostgresStore(engine), NOW + timedelta(days=30))

        assert await _law_table_counts(engine) == before
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await engine.dispose()
