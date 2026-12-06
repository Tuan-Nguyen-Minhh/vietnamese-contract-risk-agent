"""Dòng dữ liệu của lớp lưu trữ (spec backend mục 10). Thời gian là UTC có múi giờ."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from src.domain.types import RoleCode, RunKind

SourceKind = Literal["sample", "file", "text"]
RunStatus = Literal["running", "done", "incomplete", "error", "interrupted"]


class SessionRow(BaseModel):
    id: str
    client_hash: str
    title: str
    title_locked: bool
    role: RoleCode
    source_kind: SourceKind
    sample_id: str | None
    source_name: str
    created_at: datetime
    last_active_at: datetime


class SourceRow(BaseModel):
    session_id: str
    mime: str | None
    size: int
    data: bytes | None
    text: str | None


class RunRow(BaseModel):
    id: str
    session_id: str
    kind: RunKind
    request: dict[str, Any]
    status: RunStatus
    report_version: int | None
    started_at: datetime
    finished_at: datetime | None


class EventRow(BaseModel):
    run_id: str
    seq: int
    event: str
    data: dict[str, Any]
