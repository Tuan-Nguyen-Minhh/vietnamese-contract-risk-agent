"""Test hợp đồng cho `Store`; nhánh `postgres` chạy khi có `TEST_DATABASE_URL`."""

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import pytest

from src.storage.memory import InMemoryStore
from src.storage.models import EventRow, RunRow, SessionRow, SourceRow
from src.storage.postgres import PostgresStore, make_engine
from src.storage.store import Store
from src.storage.tables import metadata
from tests.pg_helpers import create_all

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


@pytest.fixture(params=["memory", "postgres"])
async def store(request: pytest.FixtureRequest) -> AsyncIterator[Store]:
    if request.param == "memory":
        yield InMemoryStore()
        return
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL chưa đặt")
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await create_all(conn)
    try:
        yield PostgresStore(engine)
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await engine.dispose()


def make_session(
    sid: str = "s1", client_hash: str = "h1", last_active: datetime = NOW
) -> SessionRow:
    return SessionRow(
        id=sid,
        client_hash=client_hash,
        title="Hợp đồng",
        title_locked=False,
        role="auto",
        source_kind="file",
        sample_id=None,
        source_name="hd.txt",
        created_at=last_active,
        last_active_at=last_active,
    )


def make_source(sid: str = "s1") -> SourceRow:
    return SourceRow(session_id=sid, mime="text/plain", size=3, data=b"abc", text=None)


def make_run(rid: str = "r1", sid: str = "s1", status: str = "running") -> RunRow:
    return RunRow.model_validate(
        {
            "id": rid,
            "session_id": sid,
            "kind": "initial",
            "request": {},
            "status": status,
            "report_version": None,
            "started_at": NOW,
            "finished_at": None,
        }
    )


async def test_isolation_by_client_hash(store: Store) -> None:
    await store.create_session(make_session(), make_source())
    assert await store.get_session("h2", "s1") is None
    assert await store.list_sessions("h2") == []
    assert await store.rename_session("h2", "s1", "x") is False
    assert await store.delete_session("h2", "s1") is False
    got = await store.get_session("h1", "s1")
    assert got is not None and got.title == "Hợp đồng"
    assert [s.id for s in await store.list_sessions("h1")] == ["s1"]


async def test_list_sessions_newest_first(store: Store) -> None:
    await store.create_session(make_session("old", last_active=NOW - timedelta(days=1)), None)
    await store.create_session(make_session("new"), None)
    assert [s.id for s in await store.list_sessions("h1")] == ["new", "old"]


async def test_getters_return_copies(store: Store) -> None:
    await store.create_session(make_session(), make_source())
    got = await store.get_session("h1", "s1")
    assert got is not None
    got.title = "đã sửa"
    again = await store.get_session("h1", "s1")
    assert again is not None and again.title == "Hợp đồng"


async def test_create_run_if_idle(store: Store) -> None:
    await store.create_session(make_session(), None)
    assert await store.create_run_if_idle(make_run("r1")) is True
    assert await store.create_run_if_idle(make_run("r2")) is False
    await store.finish_run("r1", "done", NOW)
    assert await store.create_run_if_idle(make_run("r2")) is True
    runs = await store.list_runs("s1")
    assert [r.id for r in runs] == ["r1", "r2"]
    assert runs[0].status == "done" and runs[0].finished_at == NOW


async def test_incr_quota_atomic(store: Store) -> None:
    day = date(2026, 12, 6)
    results = await asyncio.gather(*(store.incr_quota("client", "h1", day, 3) for _ in range(5)))
    assert sorted(r for r in results if r is not None) == [1, 2, 3]
    assert sum(r is None for r in results) == 2
    assert await store.quota_used("client", "h1", day) == 3
    assert await store.quota_used("client", "h2", day) == 0


async def test_delete_session_removes_everything(store: Store) -> None:
    await store.create_session(make_session(), make_source())
    await store.create_run_if_idle(make_run())
    await store.append_event(EventRow(run_id="r1", seq=1, event="run_started", data={}))
    await store.save_snapshot("r1", {"a": 1})
    await store.append_traces("r1", [{"k": "v"}])
    assert await store.delete_session("h1", "s1") is True
    assert await store.get_source("s1") is None
    assert await store.list_runs("s1") == []
    assert await store.events_after("r1", 0) == []
    assert await store.latest_snapshot("s1") is None
    await store.append_event(EventRow(run_id="r1", seq=2, event="x", data={}))
    assert await store.events_after("r1", 0) == []


async def test_events_after_and_report_version(store: Store) -> None:
    await store.create_session(make_session(), None)
    await store.create_run_if_idle(make_run())
    assert await store.max_report_version("s1") == 0
    await store.append_event(EventRow(run_id="r1", seq=1, event="run_started", data={}))
    await store.append_event(
        EventRow(run_id="r1", seq=2, event="report_ready", data={"version": 1})
    )
    await store.append_event(
        EventRow(run_id="r1", seq=3, event="report_ready", data={"version": 2})
    )
    assert [e.seq for e in await store.events_after("r1", 1)] == [2, 3]
    assert await store.max_report_version("s1") == 2


async def test_snapshot_latest(store: Store) -> None:
    await store.create_session(make_session(), None)
    assert await store.latest_snapshot("s1") is None
    await store.create_run_if_idle(make_run("r1"))
    await store.save_snapshot("r1", {"n": 1})
    await store.finish_run("r1", "done", NOW)
    await store.create_run_if_idle(make_run("r2"))
    await store.save_snapshot("r2", {"n": 2})
    assert await store.latest_snapshot("s1") == {"n": 2}


async def test_delete_inactive(store: Store) -> None:
    await store.create_session(make_session("gone", last_active=NOW - timedelta(days=8)), None)
    await store.create_session(make_session("fresh", last_active=NOW - timedelta(days=6)), None)
    await store.create_session(make_session("busy", last_active=NOW - timedelta(days=8)), None)
    await store.create_run_if_idle(make_run("rb", "busy"))
    assert await store.delete_inactive(NOW - timedelta(days=7)) == 1
    ids = {s.id for s in await store.list_sessions("h1")}
    assert ids == {"fresh", "busy"}
    assert [r.id for r in await store.running_runs()] == ["rb"]


async def test_rename_locks_title(store: Store) -> None:
    await store.create_session(make_session(), None)
    assert await store.rename_session("h1", "s1", "Tên tôi") is True
    await store.set_auto_title("s1", "Tên tự động")
    got = await store.get_session("h1", "s1")
    assert got is not None and got.title == "Tên tôi" and got.title_locked


async def test_auto_title_and_touch(store: Store) -> None:
    await store.create_session(make_session(), None)
    await store.set_auto_title("s1", "Tên tự động")
    later = NOW + timedelta(hours=1)
    await store.touch("s1", later)
    got = await store.get_session("h1", "s1")
    assert got is not None and got.title == "Tên tự động" and got.last_active_at == later


async def test_delete_usage_before(store: Store) -> None:
    await store.incr_quota("client", "h1", date(2026, 12, 3), 5)
    await store.incr_quota("client", "h1", date(2026, 12, 5), 5)
    await store.delete_usage_before(date(2026, 12, 5))
    assert await store.quota_used("client", "h1", date(2026, 12, 3)) == 0
    assert await store.quota_used("client", "h1", date(2026, 12, 5)) == 1


async def test_set_role_updates_and_ignores_unknown_session(store: Store) -> None:
    await store.create_session(make_session(), None)
    await store.set_role("s1", "ben_mua")
    got = await store.get_session("h1", "s1")
    assert got is not None and got.role == "ben_mua"
    await store.set_role("khong-co", "ben_ban")  # không raise, như `touch`
    assert await store.get_session("h1", "khong-co") is None
