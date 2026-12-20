"""Hợp đồng `UsageStore`: bản memory luôn chạy, bản Postgres khi có `TEST_DATABASE_URL`."""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.dialects import postgresql

from src.llm.ratelimit import InMemoryUsageStore, UsageStore
from src.quota.usage import PostgresUsageStore, incr_stmt
from src.storage.postgres import make_engine
from src.storage.tables import metadata
from tests.pg_helpers import create_all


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
        await create_all(conn)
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
        await create_all(conn)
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
        await create_all(conn)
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


class _FakeResult:
    def __init__(self, value: int | None) -> None:
        self._value = value

    def scalar_one(self) -> int:
        assert self._value is not None
        return self._value

    def scalar_one_or_none(self) -> int | None:
        return self._value


class _FakeConn:
    def __init__(self, engine: "_FakeEngine") -> None:
        self._engine = engine

    async def __aenter__(self) -> "_FakeConn":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, stmt: object) -> _FakeResult:
        sql = str(stmt)
        self._engine.executed.append(sql)
        if sql.startswith("INSERT"):
            self._engine.value += 1
            return _FakeResult(self._engine.value)
        if sql.startswith("DELETE"):
            return _FakeResult(None)
        return _FakeResult(self._engine.value)


class _FakeEngine:
    def __init__(self, initial: int = 0) -> None:
        self.value = initial
        self.executed: list[str] = []
        self.isolation_levels: list[str | None] = []

    def execution_options(self, *, isolation_level: str | None = None) -> "_FakeEngine":
        self.isolation_levels.append(isolation_level)
        return self

    def connect(self) -> _FakeConn:
        return _FakeConn(self)


async def test_postgres_usage_store_autocommit_and_cache() -> None:
    eng = _FakeEngine(initial=7)
    store = PostgresUsageStore(eng)  # type: ignore[arg-type]
    assert eng.isolation_levels == ["AUTOCOMMIT"]

    # First get hits DB; repeat hits cache.
    assert await store.get("cf", "day", 100) == 7
    assert await store.get("cf", "day", 100) == 7
    assert len(eng.executed) == 1

    # incr writes through and updates cache so subsequent get makes 0 DB calls.
    assert await store.incr("cf", "day", 100) == 8
    assert len(eng.executed) == 2
    assert await store.get("cf", "day", 100) == 8
    assert len(eng.executed) == 2

    # delete_before evicts older cached keys.
    await store.delete_before(200)
    assert len(eng.executed) == 3
    eng.value = 0
    assert await store.get("cf", "day", 100) == 0
    assert len(eng.executed) == 4
