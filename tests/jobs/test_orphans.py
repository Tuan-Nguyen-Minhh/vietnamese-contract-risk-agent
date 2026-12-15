import hashlib
from datetime import UTC, datetime

import httpx
from httpx import ASGITransport

from src.api.app import create_app
from src.api.services import build_services
from src.api.settings import Settings
from src.jobs.orphans import mark_orphans
from src.storage.memory import InMemoryStore
from src.storage.models import EventRow
from tests.api.conftest import CLIENT_ID
from tests.storage.test_store_contract import make_run, make_session

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


async def _seed(store: InMemoryStore, client_hash: str = "h1", events: int = 7) -> None:
    await store.create_session(make_session("s1", client_hash), None)
    await store.create_run_if_idle(make_run("r1", "s1", "running"))
    for seq in range(1, events + 1):
        await store.append_event(EventRow(run_id="r1", seq=seq, event="tool_call", data={}))


async def test_mark_orphans_appends_error_and_is_idempotent() -> None:
    store = InMemoryStore()
    await _seed(store)
    assert await mark_orphans(store, NOW) == 1
    evs = await store.events_after("r1", 0)
    assert len(evs) == 8
    last = evs[-1]
    assert last.seq == 8 and last.event == "error"
    assert last.data["code"] == "interrupted"
    assert last.data["retryable"] is True
    runs = await store.list_runs("s1")
    assert runs[0].status == "interrupted" and runs[0].finished_at == NOW
    assert await mark_orphans(store, NOW) == 0
    assert len(await store.events_after("r1", 0)) == 8


async def test_mark_orphans_run_without_events_starts_at_seq_1() -> None:
    store = InMemoryStore()
    await _seed(store, events=0)
    assert await mark_orphans(store, NOW) == 1
    assert [e.seq for e in await store.events_after("r1", 0)] == [1]


async def test_session_listing_shows_interrupted() -> None:
    settings = Settings(_env_file=None, ip_hash_secret="test-secret")  # type: ignore[call-arg]
    services = build_services(settings)
    assert isinstance(services.store, InMemoryStore)
    await _seed(services.store, client_hash=hashlib.sha256(CLIENT_ID.encode()).hexdigest())
    await mark_orphans(services.store, NOW)
    app = create_app(settings, services)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.get("/api/sessions", headers={"X-Client-Id": CLIENT_ID})
    assert r.status_code == 200
    assert r.json()[0]["status"] == "interrupted"


async def test_startup_marks_orphans_before_serving() -> None:
    settings = Settings(_env_file=None, ip_hash_secret="test-secret")  # type: ignore[call-arg]
    services = build_services(settings)
    assert isinstance(services.store, InMemoryStore)
    await _seed(services.store)
    services.clock = lambda: NOW  # đồng hồ cố định để cleanup không xóa session vừa tạo
    app = create_app(settings, services)
    async with app.router.lifespan_context(app):
        runs = await services.store.list_runs("s1")
        assert runs[0].status == "interrupted"
