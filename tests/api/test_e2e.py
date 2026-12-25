import io
import json
import logging
from typing import Any

import httpx
from docx import Document
from httpx import ASGITransport

from tests.api.conftest import CLIENT_ID

H = {"X-Client-Id": CLIENT_ID}
OTHER = {"X-Client-Id": "223e4567-e89b-42d3-a456-426614174999"}
MARKER = "MARKER-7f3a Điều 99 phạt 77%"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def parse(text: str) -> list[dict[str, Any]]:
    out = []
    for block in text.split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append(json.loads(lines["data"]))
    return out


def client_for(app) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


async def post_run(c: httpx.AsyncClient, sid: str, body: dict[str, Any], headers=H):  # type: ignore[no-untyped-def]
    return await c.post(f"/api/sessions/{sid}/runs", headers=headers, json=body)


async def test_full_flow(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, _ = make_run_app()
    async with client_for(app) as c:
        cfg = (await c.get("/api/config", headers=H)).json()
        assert cfg["quota"]["runs_left_today"] == 10
        r = await c.post("/api/sessions", headers=H, data={"sample_id": "mb-01"})
        assert r.status_code == 201
        sid = r.json()["session_id"]

        r = await post_run(c, sid, {"kind": "initial"})
        assert r.status_code == 200
        events = parse(r.text)
        assert events[-1]["event"] == "run_finished"
        found = [e for e in events if e["event"] == "finding"]
        retracted = [e for e in events if e["event"] == "finding_retracted"]
        listing = (await c.get("/api/sessions", headers=H)).json()
        item = next(s for s in listing if s["id"] == sid)
        assert item["counts"]["illegal"] + item["counts"]["unfavorable"] == len(found) - len(
            retracted
        )

        r = await post_run(c, sid, {"kind": "followup", "text": "Viết lại Điều 8 giúp tôi"})
        assert r.status_code == 200
        assert parse(r.text)[-1]["event"] == "run_finished"

        r = await post_run(c, sid, {"kind": "rerun", "role": "ben_ban"})
        assert r.status_code == 200
        ready = [e for e in parse(r.text) if e["event"] == "report_ready"]
        assert ready and ready[0]["data"]["version"] == 2

        assert (await c.delete(f"/api/sessions/{sid}", headers=H)).status_code == 204
        assert (await c.get(f"/api/sessions/{sid}", headers=H)).status_code == 404


async def test_upload_content_never_leaks(make_run_app, caplog) -> None:  # type: ignore[no-untyped-def]
    app, services = make_run_app(upload_enabled=True, upload_allow_training_providers=True)
    d = Document()
    d.add_paragraph("HỢP ĐỒNG MUA BÁN")
    d.add_paragraph(MARKER)
    buf = io.BytesIO()
    d.save(buf)
    caplog.set_level(logging.DEBUG)
    async with client_for(app) as c:
        r = await c.post(
            "/api/sessions", headers=H, files={"file": ("hd.docx", buf.getvalue(), DOCX)}
        )
        assert r.status_code == 201, r.text
        sid = r.json()["session_id"]
        r = await post_run(c, sid, {"kind": "initial"})
        assert r.status_code == 200
        events = parse(r.text)
    assert events[-1]["event"] == "run_finished"

    assert "MARKER-7f3a" not in caplog.text
    for record in caplog.records:
        assert "MARKER-7f3a" not in record.getMessage()
    run_id = (await services.store.list_runs(sid))[0].id
    traces = services.store._traces.get(run_id, [])  # type: ignore[attr-defined]
    assert traces
    assert "MARKER-7f3a" not in json.dumps(traces, ensure_ascii=False)
    for e in events:
        if e["event"] in ("tool_call", "tool_result", "step_finished"):
            data = e["data"]
            for key in ("args_summary", "summary"):
                assert "MARKER-7f3a" not in str(data.get(key, ""))


async def test_other_client_sees_nothing(make_run_app) -> None:  # type: ignore[no-untyped-def]
    app, _ = make_run_app()
    async with client_for(app) as c:
        sid = (await c.post("/api/sessions", headers=H, data={"sample_id": "mb-01"})).json()[
            "session_id"
        ]
        r = await post_run(c, sid, {"kind": "initial"})
        run_id = parse(r.text)[0]["run_id"]
        listing = (await c.get("/api/sessions", headers=OTHER)).json()
        assert all(s["id"] != sid for s in listing)
        assert (await c.get(f"/api/sessions/{sid}", headers=OTHER)).status_code == 404
        r = await c.get(f"/api/sessions/{sid}/runs/{run_id}/events", headers=OTHER)
        assert r.status_code == 404
        assert (await post_run(c, sid, {"kind": "rerun"}, OTHER)).status_code == 404
        assert (await c.delete(f"/api/sessions/{sid}", headers=OTHER)).status_code == 404
        assert (await c.get(f"/api/sessions/{sid}", headers=H)).status_code == 200
