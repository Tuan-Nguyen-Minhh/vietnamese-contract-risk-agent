"""Mẫu, cấu hình UI, tạo và quản lý session (spec backend mục 7, 7.1, 7.2)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, cast, get_args

from fastapi import APIRouter, Depends, Request, Response
from starlette.datastructures import UploadFile

from src.api.errors import ApiError
from src.api.identity import Client, current_client
from src.api.locks import session_locks
from src.api.services import Services
from src.api.settings import Settings
from src.api.uploads import count_pdf_pages, sniff_upload
from src.domain.types import RoleCode
from src.llm.routing import candidates
from src.quota.daily import DailyQuota
from src.storage.models import SessionRow, SourceRow

router = APIRouter(prefix="/api")

CurrentClient = Annotated[Client, Depends(current_client)]
MAX_NAME = 120
ROLES = set(get_args(RoleCode))


def _services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _daily(request: Request) -> DailyQuota:
    s = _services(request)
    return DailyQuota(s.store, _settings(request), clock=s.clock)


def _not_found() -> ApiError:
    return ApiError(404, "session_not_found", "Không tìm thấy phiên rà soát")


def _upload_possible(request: Request) -> bool:
    """Cờ bật và còn provider nhận `origin="upload"` cho mọi bước (spec §13)."""
    settings = _settings(request)
    if not settings.upload_enabled:
        return False
    cfg = _services(request).llm_cfg.model_copy(
        update={"allow_training_providers_for_upload": settings.upload_allow_training_providers}
    )
    return all(
        candidates(cfg, purpose, need_tools=False, need_json=False, origin="upload")
        for purpose in cfg.routes
    )


@router.get("/samples")
async def list_samples(request: Request) -> list[dict[str, str]]:
    catalog = _services(request).samples
    return catalog.list() if catalog else []


@router.get("/config")
async def get_config(request: Request, client: CurrentClient) -> dict[str, Any]:
    settings = _settings(request)
    return {
        "upload_enabled": _upload_possible(request),
        "upload_trains_on_data": settings.upload_allow_training_providers,
        "upload_max_bytes": settings.upload_max_bytes,
        "upload_max_pages": settings.upload_max_pages,
        "quota": await _daily(request).left(client),
    }


async def _summary(services: Services, row: SessionRow) -> dict[str, Any]:
    runs = await services.store.list_runs(row.id)
    counts = {"illegal": 0, "unfavorable": 0}
    status = "done"
    if runs:
        latest = runs[-1]
        status = latest.status
        events: dict[str, list[Any]] = {}
        target = latest
        for run in reversed(runs):
            evs = await services.store.events_after(run.id, 0)
            events[run.id] = evs
            if any(e.event == "report_ready" for e in evs):
                target = run
                break
        found: dict[str, str] = {}
        for ev in events.get(target.id) or await services.store.events_after(target.id, 0):
            if ev.event == "finding":
                found[str(ev.data["id"])] = str(ev.data.get("category"))
            elif ev.event == "finding_retracted":
                found.pop(str(ev.data["id"]), None)
        for category in found.values():
            if category in counts:
                counts[category] += 1
    return {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.last_active_at.isoformat(),
        "counts": counts,
        "status": status,
    }


@router.get("/sessions")
async def list_sessions(request: Request, client: CurrentClient) -> list[dict[str, Any]]:
    services = _services(request)
    rows = await services.store.list_sessions(client.hash)
    return [await _summary(services, r) for r in rows]


@router.get("/sessions/{session_id}")
async def get_session(session_id: str, request: Request, client: CurrentClient) -> dict[str, Any]:
    services = _services(request)
    row = await services.store.get_session(client.hash, session_id)
    if row is None:
        raise _not_found()
    runs = []
    for run in await services.store.list_runs(session_id):
        events = await services.store.events_after(run.id, 0)
        runs.append(
            {
                "run_id": run.id,
                "request": run.request,
                "events": [
                    {"event": e.event, "run_id": run.id, "seq": e.seq, "data": e.data}
                    for e in events
                ],
            }
        )
    await services.store.touch(session_id, services.clock())
    return {
        **await _summary(services, row),
        "role": row.role,
        "source_name": row.source_name,
        "runs": runs,
    }


def _field(form: Any, name: str) -> str | UploadFile | None:
    value: str | UploadFile | None = form.get(name)
    return value


@router.post("/sessions", status_code=201)
async def create_session(request: Request, client: CurrentClient) -> dict[str, str]:
    services = _services(request)
    settings = _settings(request)
    form = await request.form()

    sample_id = _field(form, "sample_id")
    upload = _field(form, "file")
    # Bỏ dán văn bản (spec §7.2): trường `text` luôn là nguồn không hợp lệ.
    present = [n for n, v in (("sample_id", sample_id), ("file", upload)) if v is not None]
    if "text" in form or len(present) != 1:
        raise ApiError(400, "invalid_source", "Chọn đúng một nguồn: hợp đồng mẫu hoặc file")
    raw_role = form.get("role")
    if raw_role is not None and not isinstance(raw_role, str):
        raise ApiError(400, "invalid_role", "Vai trò không hợp lệ")

    source: SourceRow | None = None
    sid = str(uuid.uuid4())
    kind: Any
    daily = _daily(request)
    default_role = "auto"

    if sample_id is not None:
        if not isinstance(sample_id, str):
            raise ApiError(400, "invalid_source", "Chọn đúng một nguồn: hợp đồng mẫu hoặc file")
        sample = services.samples.get(sample_id) if services.samples else None
        if sample is None:
            raise ApiError(404, "sample_not_found", "Không có hợp đồng mẫu này")
        kind, name = "sample", sample.label
        default_role = sample.default_role
    else:
        if not isinstance(upload, UploadFile):
            raise ApiError(400, "invalid_source", "Chọn đúng một nguồn: hợp đồng mẫu hoặc file")
        if not settings.upload_enabled:
            raise ApiError(403, "upload_disabled", "Bản demo hiện chỉ chạy hợp đồng mẫu")
        data = await upload.read(settings.upload_max_bytes + 1)
        filename = upload.filename or ""
        mime = sniff_upload(data, filename)
        if len(data) > settings.upload_max_bytes:
            raise ApiError(413, "too_large", "File quá lớn")
        if mime == "application/pdf" and count_pdf_pages(data) > settings.upload_max_pages:
            raise ApiError(413, "too_large", "File quá nhiều trang")
        kind, name = "file", (filename.replace("\\", "/").rsplit("/", 1)[-1] or "Tệp tải lên")
        source = SourceRow(session_id=sid, mime=mime, size=len(data), data=data, text=None)

    role = raw_role if raw_role is not None else default_role
    if role not in ROLES:
        raise ApiError(400, "invalid_role", "Vai trò không hợp lệ")
    # Trừ lượt sau khi mọi kiểm tra nội dung đã qua, để lỗi thường không mất lượt.
    if kind == "file":
        await daily.take_upload(client)

    name = name[:MAX_NAME]
    now: datetime = services.clock()
    await services.store.create_session(
        SessionRow(
            id=sid,
            client_hash=client.hash,
            title=name,
            title_locked=False,
            role=cast(RoleCode, role),
            source_kind=kind,
            sample_id=sample_id if isinstance(sample_id, str) else None,
            source_name=name,
            created_at=now,
            last_active_at=now,
        ),
        source,
    )
    await services.store.touch(sid, now)
    return {"session_id": sid}


@router.patch("/sessions/{session_id}", status_code=204)
async def rename_session(session_id: str, request: Request, client: CurrentClient) -> Response:
    services = _services(request)
    try:
        body = await request.json()
    except ValueError:
        body = None
    title = body.get("title") if isinstance(body, dict) else None
    if not isinstance(title, str) or not (1 <= len(title.strip()) <= MAX_NAME):
        raise ApiError(400, "invalid_title", "Tên phải từ 1 đến 120 ký tự")
    if not await services.store.rename_session(client.hash, session_id, title.strip()):
        raise _not_found()
    await services.store.touch(session_id, services.clock())
    return Response(status_code=204)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, request: Request, client: CurrentClient) -> Response:
    services = _services(request)
    if await services.store.get_session(client.hash, session_id) is None:
        raise _not_found()
    # Giữ khóa để không có run mới chen vào giữa lúc hủy và xóa.
    with session_locks(request).hold(session_id) as lock:
        async with lock:
            if services.run_manager is not None:
                for run in await services.store.list_runs(session_id):
                    if run.status == "running":
                        await services.run_manager.cancel(run.id)
            if not await services.store.delete_session(client.hash, session_id):
                raise _not_found()
    return Response(status_code=204)
