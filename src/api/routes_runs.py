"""Bắt đầu lượt chạy, luồng SSE, nối lại (spec backend mục 8.1, 8.3, 8.4)."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse

from src.agent.budget import BudgetConfig
from src.api.errors import ApiError
from src.api.locks import session_locks
from src.api.routes_sessions import CurrentClient, _daily, _not_found, _services
from src.api.sse import stream_run
from src.runs.inputs import RUN_PURPOSES, RunRequest, build_run_input, content_origin
from src.runs.manager import RunManager
from src.storage.models import RunRow

router = APIRouter(prefix="/api")

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _manager(request: Request) -> RunManager:
    manager = _services(request).run_manager
    if manager is None:
        raise ApiError(503, "unavailable", "Máy chủ chưa sẵn sàng")
    return manager


@router.post("/sessions/{session_id}/runs")
async def start_run(
    session_id: str, body: RunRequest, request: Request, client: CurrentClient
) -> StreamingResponse:
    services = _services(request)
    store = services.store
    manager = _manager(request)
    daily = _daily(request)

    # 1. session thuộc client
    session = await store.get_session(client.hash, session_id)
    if session is None:
        raise _not_found()

    # Giữ khóa từ bước 2 tới `create_run_if_idle`: request thứ hai thua ở bước 2 và
    # không bao giờ trừ quota. `create_run_if_idle` vẫn là chốt nguyên tử cuối cùng.
    with session_locks(request).hold(session_id) as lock:
        async with lock:
            # 2. đang có run chạy
            runs = await store.list_runs(session_id)
            if any(r.status == "running" for r in runs):
                raise ApiError(409, "run_in_progress", "Đang có lượt chạy khác")
            # 3. loại run phù hợp trạng thái session
            has_snapshot = await store.latest_snapshot(session_id) is not None
            if (body.kind == "initial") == has_snapshot:
                raise ApiError(409, "invalid_run_kind", "Loại lượt chạy không phù hợp phiên này")
            # 4. quota ngày (trừ ngay cả khi bước 5 từ chối: spec §8.1)
            await daily.take_run(client)
            # 5. hạn mức LLM còn lại
            origin = content_origin(session)
            budget = BudgetConfig()
            need = (
                budget.loop_max_iterations
                if body.kind == "followup"
                else budget.max_llm_calls_per_run
            )
            capacity_fn = services.capacity_fn
            assert capacity_fn is not None
            if await capacity_fn(RUN_PURPOSES[body.kind], origin) < need:
                raise ApiError(
                    429, "quota_exhausted", "Demo đã hết lượt gọi LLM hôm nay", daily.resets_at()
                )

            now = services.clock()
            run_id = str(uuid.uuid4())
            version = (
                None if body.kind == "followup" else await store.max_report_version(session_id) + 1
            )
            inp, temp = await build_run_input(
                store, session, run_id, body, version, daily.today(), services.samples
            )
            row = RunRow(
                id=run_id,
                session_id=session_id,
                kind=body.kind,
                request=body.stored(),
                status="running",
                report_version=version,
                started_at=now,
                finished_at=None,
            )
            if not await store.create_run_if_idle(row):
                if temp is not None:
                    temp.unlink(missing_ok=True)
                raise ApiError(409, "run_in_progress", "Đang có lượt chạy khác")
            if body.kind == "rerun" and body.role is not None:
                await store.set_role(session_id, body.role)
            broadcaster = await manager.start(row, inp, temp)
            await store.touch(session_id, now)

    return StreamingResponse(
        stream_run(store, broadcaster, run_id, 0),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/sessions/{session_id}/runs/{run_id}/events")
async def resume_run(
    session_id: str,
    run_id: str,
    request: Request,
    client: CurrentClient,
    after_seq: Annotated[int | None, Query(ge=0)] = None,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    services = _services(request)
    store = services.store
    if await store.get_session(client.hash, session_id) is None:
        raise _not_found()
    runs = await store.list_runs(session_id)
    if not any(r.id == run_id for r in runs):
        raise ApiError(404, "run_not_found", "Không tìm thấy lượt chạy")
    seq = after_seq
    if seq is None and last_event_id is not None and last_event_id.isdigit():
        seq = int(last_event_id)
    manager = services.run_manager
    broadcaster = manager.broadcaster(run_id) if manager else None
    await store.touch(session_id, services.clock())

    async def gen() -> AsyncIterator[bytes]:
        async for chunk in stream_run(store, broadcaster, run_id, seq or 0):
            yield chunk

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)
