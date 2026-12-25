import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from httpx import ASGITransport

from src.api.sse import stream_run
from src.quota.daily import DailyQuota
from src.storage.models import SessionRow, SourceRow
from tests.api.conftest import CLIENT_ID, Gate

H = {"X-Client-Id": CLIENT_ID}


def parse(text: str) -> list[dict[str, Any]]:
    out = []
    for block in text.split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        ev = json.loads(lines["data"])
        assert lines["id"] == str(ev["seq"]) and lines["event"] == ev["event"]
        out.append(ev)
    return out


async def new_client(app) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


async def make_session(c: httpx.AsyncClient) -> str:
    r = await c.post("/api/sessions", headers=H, data={"sample_id": "mb-01"})
    assert r.status_code == 201, r.text
    return str(r.json()["session_id"])


async def run(c: httpx.AsyncClient, sid: str, body: dict[str, Any]) -> httpx.Response:
    return await asyncio.wait_for(c.post(f"/api/sessions/{sid}/runs", headers=H, json=body), 60)


async def test_initial_stream_then_invalid_and_rerun(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app()
    async with await new_client(app) as c:
        sid = await make_session(c)
        r = await run(c, sid, {"kind": "followup", "text": "hỏi gì đó"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_run_kind"
        r = await run(c, sid, {"kind": "initial"})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = parse(r.text)
        assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
        assert events[0]["event"] == "run_started" and events[-1]["event"] == "run_finished"
        # chi tiết session = đúng chuỗi đã stream
        d = (await c.get(f"/api/sessions/{sid}", headers=H)).json()
        assert d["runs"][0]["events"] == events
        assert d["runs"][0]["request"] == {"kind": "initial"}
        assert d["role"] == "ben_mua" and d["source_name"]

        r = await run(c, sid, {"kind": "initial"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_run_kind"

        r = await run(c, sid, {"kind": "rerun"})
        assert r.status_code == 200
        ready = [e for e in parse(r.text) if e["event"] == "report_ready"]
        assert ready and ready[0]["data"]["version"] == 2


async def test_rerun_with_role_updates_session(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app()
    async with await new_client(app) as c:
        sid = await make_session(c)
        await run(c, sid, {"kind": "initial"})
        r = await run(c, sid, {"kind": "rerun", "role": "ben_ban"})
        assert r.status_code == 200
        assert (await c.get(f"/api/sessions/{sid}", headers=H)).json()["role"] == "ben_ban"


async def test_invalid_body_is_400(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, _ = make_run_app()
    async with await new_client(app) as c:
        sid = await make_session(c)
        for body in ({"kind": "nope"}, {"kind": "followup"}, {"kind": "initial", "text": "x"}):
            r = await run(c, sid, body)
            assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
        r = await c.post("/api/sessions/nope/runs", headers=H, json={"kind": "initial"})
        assert r.status_code == 404 and r.json()["error"]["code"] == "session_not_found"


async def test_concurrent_posts_one_wins_quota_once(make_run_app, gate: Gate) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app(gate=gate)
    async with await new_client(app) as c:
        sid = await make_session(c)

        async def post() -> httpx.Response:
            return await c.post(f"/api/sessions/{sid}/runs", headers=H, json={"kind": "initial"})

        t1, t2 = asyncio.create_task(post()), asyncio.create_task(post())
        await asyncio.wait_for(gate.reached.wait(), 30)
        done, _ = await asyncio.wait({t1, t2}, timeout=30, return_when=asyncio.FIRST_COMPLETED)
        loser = next(iter(done)).result()
        assert loser.status_code == 409 and loser.json()["error"]["code"] == "run_in_progress"
        gate.release()
        winner = await asyncio.wait_for(next(t for t in (t1, t2) if t not in done), 60)
        assert winner.status_code == 200
        h = hashlib.sha256(CLIENT_ID.encode()).hexdigest()
        day = DailyQuota(services.store, app.state.settings, clock=services.clock).today()
        assert await services.store.quota_used("client", h, day) == 1


async def test_disconnect_midstream_run_completes_and_resume(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app()
    async with await new_client(app) as c:
        sid = await make_session(c)
        full = await run(c, sid, {"kind": "initial"})
        all_events = parse(full.text)
    # Mô phỏng ngắt giữa chừng ở lớp generator (ASGITransport không stream từng phần).
    app2, services2 = make_run_app()
    async with await new_client(app2) as c:
        sid = await make_session(c)
        # POST ở nền, nhưng đọc bằng generator riêng để đóng sau 3 sự kiện.
        post = asyncio.create_task(
            c.post(f"/api/sessions/{sid}/runs", headers=H, json={"kind": "initial"})
        )
        resp = await asyncio.wait_for(post, 60)  # run đã xong tại đây
        assert resp.status_code == 200
        runs = await services2.store.list_runs(sid)
        run_id = runs[0].id
        assert runs[0].status == "done"
        gen = stream_run(services2.store, None, run_id, 0)
        got = [await gen.__anext__() for _ in range(3)]
        await gen.aclose()
        assert len(got) == 3
        r1 = await c.get(f"/api/sessions/{sid}/runs/{run_id}/events?after_seq=3", headers=H)
        r2 = await c.get(
            f"/api/sessions/{sid}/runs/{run_id}/events", headers={**H, "Last-Event-ID": "3"}
        )
        e1, e2 = parse(r1.text), parse(r2.text)
        assert e1 == e2
        assert [e["seq"] for e in e1] == list(range(4, len(all_events) + 1))
        assert e1[-1]["event"] == "run_finished"
        bad = await c.get(f"/api/sessions/{sid}/runs/xxx/events", headers=H)
        assert bad.status_code == 404 and bad.json()["error"]["code"] == "run_not_found"


async def test_resume_while_running(make_run_app, gate: Gate) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app(gate=gate)
    async with await new_client(app) as c:
        sid = await make_session(c)
        post = asyncio.create_task(
            c.post(f"/api/sessions/{sid}/runs", headers=H, json={"kind": "initial"})
        )
        await asyncio.wait_for(gate.reached.wait(), 30)
        run_id = (await services.store.list_runs(sid))[0].id
        old = await services.store.events_after(run_id, 0)
        assert old
        resume = asyncio.create_task(
            c.get(f"/api/sessions/{sid}/runs/{run_id}/events?after_seq=0", headers=H)
        )
        await asyncio.sleep(0.2)
        assert not resume.done()
        gate.release()
        r = await asyncio.wait_for(resume, 60)
        seqs = [e["seq"] for e in parse(r.text)]
        assert seqs == list(range(1, len(seqs) + 1))
        assert parse(r.text)[-1]["event"] == "run_finished"
        assert (await asyncio.wait_for(post, 60)).status_code == 200


async def test_capacity_exhausted_takes_quota_creates_no_run(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app(capacity=5)
    async with await new_client(app) as c:
        sid = await make_session(c)
        r = await run(c, sid, {"kind": "initial"})
        assert r.status_code == 429
        err = r.json()["error"]
        assert err["code"] == "quota_exhausted" and "LLM" in err["message"]
        assert await services.store.list_runs(sid) == []
        quota = (await c.get("/api/config", headers=H)).json()["quota"]
        assert quota["runs_left_today"] == 9


async def test_eleventh_run_of_day_is_429(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app()
    async with await new_client(app) as c:
        for _ in range(10):
            sid = await make_session(c)
            assert (await run(c, sid, {"kind": "initial"})).status_code == 200
        sid = await make_session(c)
        r = await run(c, sid, {"kind": "initial"})
        assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exhausted"


async def test_delete_while_running_cleans_everything(make_run_app, gate: Gate) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app(gate=gate)
    store = services.store
    async with await new_client(app) as c:
        sid = await make_session(c)
        post = asyncio.create_task(
            c.post(f"/api/sessions/{sid}/runs", headers=H, json={"kind": "initial"})
        )
        await asyncio.wait_for(gate.reached.wait(), 30)
        run_id = (await store.list_runs(sid))[0].id
        r = await asyncio.wait_for(c.delete(f"/api/sessions/{sid}", headers=H), 90)
        assert r.status_code == 204
        await asyncio.wait_for(post, 30)
        await asyncio.sleep(0.1)
        assert await store.list_runs(sid) == []
        assert await store.events_after(run_id, 0) == []
        assert await store.latest_snapshot(sid) is None
        assert await store.get_source(sid) is None
        assert store._traces.get(run_id) is None  # type: ignore[attr-defined]
        assert store._events.get(run_id) is None  # type: ignore[attr-defined]
        assert store._snapshots.get(run_id) is None  # type: ignore[attr-defined]
        assert (await c.get(f"/api/sessions/{sid}", headers=H)).status_code == 404


async def test_file_session_temp_file_lifecycle(make_run_app, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from src.agent.context import RunInput

    app, services = make_run_app(gate=None, upload_enabled=True)
    seen: dict[str, Any] = {}
    real_start = services.run_manager.start  # type: ignore[union-attr]

    async def spy(run, inp: RunInput, temp: Path | None):  # type: ignore[no-untyped-def]
        seen["inp"] = inp
        seen["temp"] = temp
        seen["existed"] = temp is not None and temp.exists()
        return await real_start(run, inp, temp)

    monkeypatch.setattr(services.run_manager, "start", spy)
    async with await new_client(app) as c:
        # Session file: chèn trực tiếp vào store (docx giả; FakeLLM không đọc file).
        now = datetime.now(UTC)
        sid = "11111111-1111-4111-8111-111111111111"
        await services.store.create_session(
            SessionRow(id=sid, client_hash=hashlib.sha256(CLIENT_ID.encode()).hexdigest(),
                       title="f", title_locked=False, role="auto", source_kind="file",
                       sample_id=None, source_name="f.pdf", created_at=now, last_active_at=now),
            SourceRow(session_id=sid, mime="application/pdf", size=5, data=b"%PDF-", text=None),
        )
        r = await run(c, sid, {"kind": "initial"})
        assert r.status_code == 200
        assert seen["inp"].content_origin == "upload"
        assert seen["inp"].contract.path == str(seen["temp"])
        assert seen["existed"] is True
        for _ in range(100):
            if not seen["temp"].exists():
                break
            await asyncio.sleep(0.02)
        assert not seen["temp"].exists()
