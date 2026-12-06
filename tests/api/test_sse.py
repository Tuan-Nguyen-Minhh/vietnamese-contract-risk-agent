import asyncio
import json
from datetime import UTC, datetime

from src.api.sse import PING, format_event, stream_run
from src.runs.broadcast import Broadcaster
from src.storage.memory import InMemoryStore
from src.storage.models import EventRow


def test_format_event_shape() -> None:
    ev = EventRow(run_id="r", seq=7, event="step_started", data={"title": "Đọc hợp đồng"})
    raw = format_event(ev, "r").decode()
    assert raw.endswith("\n\n")
    lines = raw.split("\n")
    assert lines[0] == "event: step_started" and lines[1] == "id: 7"
    assert lines[2].startswith("data: ") and "Đọc hợp đồng" in lines[2]
    assert json.loads(lines[2][6:]) == {
        "event": "step_started", "run_id": "r", "seq": 7, "data": {"title": "Đọc hợp đồng"},
    }


async def _read(gen, n: int):  # type: ignore[no-untyped-def]
    return [await asyncio.wait_for(gen.__anext__(), 5) for _ in range(n)]


async def test_ping_when_idle() -> None:
    store = InMemoryStore()
    gen = stream_run(store, Broadcaster(), "r", 0, ping_s=0.01)
    assert (await _read(gen, 1)) == [PING]
    await gen.aclose()


async def test_replay_then_live_without_duplicates() -> None:
    store = InMemoryStore()
    b = Broadcaster()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    from src.storage.models import RunRow, SessionRow

    await store.create_session(
        SessionRow(id="s", client_hash="h", title="t", title_locked=False, role="auto",
                   source_kind="sample", sample_id="x", source_name="x",
                   created_at=now, last_active_at=now), None)
    await store.create_run_if_idle(RunRow(id="r", session_id="s", kind="initial", request={},
                                          status="running", report_version=1,
                                          started_at=now, finished_at=None))
    for i in (1, 2):
        await store.append_event(EventRow(run_id="r", seq=i, event="step_started", data={}))
    gen = stream_run(store, b, "r", 0, ping_s=5)
    got = await _read(gen, 2)
    assert [json.loads(c.decode().split("data: ")[1])["seq"] for c in got] == [1, 2]
    for i, name in ((3, "step_started"), (4, "run_finished")):
        row = EventRow(run_id="r", seq=i, event=name, data={})
        await store.append_event(row)
        b.publish(row)
    b.publish(EventRow(run_id="r", seq=2, event="step_started", data={}))  # trùng: bị bỏ
    rest = [c async for c in gen]
    assert [json.loads(c.decode().split("data: ")[1])["seq"] for c in rest] == [3, 4]
