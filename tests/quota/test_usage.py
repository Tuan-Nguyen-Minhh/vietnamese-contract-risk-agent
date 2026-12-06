"""Hợp đồng `UsageStore`: bản memory luôn chạy, bản Postgres khi có `TEST_DATABASE_URL`."""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.dialects import postgresql

from src.llm.ratelimit import InMemoryUsageStore, UsageStore
from src.quota.usage import PostgresUsageStore, incr_stmt
from src.storage.postgres import make_engine
from src.storage.tables import metadata


@pytest.fixture(params=["memory", "postgres"])
async def usage(request: pytest.FixtureRequest) -> AsyncIterator[UsageStore]:
    if request.param == "memory":
        yield InMemoryUsageStore()
        return
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    try:
        yield PostgresUsageStore(engine)
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await engine.dispose()


async def test_incr_counts_up(usage: UsageStore) -> None:
    assert await usage.get("p", "day", 100) == 0
    assert await usage.incr("p", "day", 100) == 1
    assert await usage.incr("p", "day", 100) == 2
    assert await usage.get("p", "day", 100) == 2
    assert await usage.get("p", "minute", 100) == 0
    assert await usage.incr("q", "day", 100) == 1


async def test_postgres_survives_restart() -> None:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    try:
        assert await PostgresUsageStore(engine).incr("p", "minute", 60) == 1
        assert await PostgresUsageStore(engine).incr("p", "minute", 60) == 2
        assert await PostgresUsageStore(engine).get("p", "minute", 60) == 2
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await engine.dispose()


async def test_postgres_incr_amount() -> None:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    try:
        store = PostgresUsageStore(engine)
        assert await store.incr("p", "day", 0, amount=5) == 5
        assert await store.incr("p", "day", 0) == 6
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await engine.dispose()


def test_incr_stmt_sql_adds_amount() -> None:
    sql = str(incr_stmt("p", "day", 0, 5).compile(dialect=postgresql.dialect()))
    assert 'ON CONFLICT (provider, "window", window_start) DO UPDATE' in sql
    assert "SET count = (llm_usage.count + %(count_1)s" in sql
    assert "RETURNING llm_usage.count" in sql
