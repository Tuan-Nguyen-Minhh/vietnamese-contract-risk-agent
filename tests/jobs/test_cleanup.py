from datetime import UTC, datetime, timedelta

from src.jobs.cleanup import cleanup
from src.storage.memory import InMemoryStore
from tests.storage.test_store_contract import make_run, make_session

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
