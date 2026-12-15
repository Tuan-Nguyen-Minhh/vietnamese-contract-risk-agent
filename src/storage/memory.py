"""`Store` trong bộ nhớ: dùng cho test và chạy cục bộ không cần Postgres."""

import asyncio
import copy
from datetime import date, datetime
from typing import Any

from src.domain.types import RoleCode
from src.storage.models import EventRow, RunRow, RunStatus, SessionRow, SourceRow


class InMemoryStore:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._sessions: dict[str, SessionRow] = {}
        self._sources: dict[str, SourceRow] = {}
        self._runs: dict[str, RunRow] = {}  # theo thứ tự tạo
        self._events: dict[str, list[EventRow]] = {}
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._traces: dict[str, list[dict[str, Any]]] = {}
        self._quota: dict[tuple[str, str, date], int] = {}

    def _own(self, client_hash: str, session_id: str) -> SessionRow | None:
        row = self._sessions.get(session_id)
        return row if row is not None and row.client_hash == client_hash else None

    def _runs_of(self, session_id: str) -> list[RunRow]:
        return [r for r in self._runs.values() if r.session_id == session_id]

    def _drop(self, session_id: str) -> None:
        for run in self._runs_of(session_id):
            for table in (self._events, self._snapshots, self._traces):
                table.pop(run.id, None)
            del self._runs[run.id]
        self._sources.pop(session_id, None)
        self._sessions.pop(session_id, None)

    async def create_session(self, row: SessionRow, source: SourceRow | None) -> None:
        async with self._lock:
            self._sessions[row.id] = row.model_copy(deep=True)
            if source is not None:
                self._sources[row.id] = source.model_copy(deep=True)

    async def get_session(self, client_hash: str, session_id: str) -> SessionRow | None:
        row = self._own(client_hash, session_id)
        return row.model_copy(deep=True) if row else None

    async def list_sessions(self, client_hash: str) -> list[SessionRow]:
        rows = [s for s in self._sessions.values() if s.client_hash == client_hash]
        rows.sort(key=lambda s: s.last_active_at, reverse=True)
        return [s.model_copy(deep=True) for s in rows]

    async def rename_session(self, client_hash: str, session_id: str, title: str) -> bool:
        async with self._lock:
            row = self._own(client_hash, session_id)
            if row is None:
                return False
            row.title = title
            row.title_locked = True
            return True

    async def set_auto_title(self, session_id: str, title: str) -> None:
        async with self._lock:
            row = self._sessions.get(session_id)
            if row is not None and not row.title_locked:
                row.title = title

    async def set_role(self, session_id: str, role: RoleCode) -> None:
        async with self._lock:
            row = self._sessions.get(session_id)
            if row is not None:
                row.role = role

    async def touch(self, session_id: str, now: datetime) -> None:
        async with self._lock:
            row = self._sessions.get(session_id)
            if row is not None:
                row.last_active_at = now

    async def delete_session(self, client_hash: str, session_id: str) -> bool:
        async with self._lock:
            if self._own(client_hash, session_id) is None:
                return False
            self._drop(session_id)
            return True

    async def get_source(self, session_id: str) -> SourceRow | None:
        row = self._sources.get(session_id)
        return row.model_copy(deep=True) if row else None

    async def create_run_if_idle(self, row: RunRow) -> bool:
        async with self._lock:
            if row.session_id not in self._sessions:
                return False
            if any(r.status == "running" for r in self._runs_of(row.session_id)):
                return False
            self._runs[row.id] = row.model_copy(deep=True)
            return True

    async def finish_run(self, run_id: str, status: RunStatus, finished_at: datetime) -> None:
        async with self._lock:
            run = self._runs.get(run_id)
            if run is not None:
                run.status = status
                run.finished_at = finished_at

    async def list_runs(self, session_id: str) -> list[RunRow]:
        return [r.model_copy(deep=True) for r in self._runs_of(session_id)]

    async def append_event(self, ev: EventRow) -> None:
        async with self._lock:
            if ev.run_id in self._runs:
                self._events.setdefault(ev.run_id, []).append(ev.model_copy(deep=True))

    async def events_after(self, run_id: str, after_seq: int) -> list[EventRow]:
        evs = [e for e in self._events.get(run_id, []) if e.seq > after_seq]
        return [e.model_copy(deep=True) for e in sorted(evs, key=lambda e: e.seq)]

    async def max_report_version(self, session_id: str) -> int:
        best = 0
        for run in self._runs_of(session_id):
            for ev in self._events.get(run.id, []):
                if ev.event == "report_ready":
                    best = max(best, int(ev.data.get("version", 0)))
        return best

    async def save_snapshot(self, run_id: str, data: dict[str, Any]) -> None:
        async with self._lock:
            if run_id in self._runs:
                self._snapshots[run_id] = copy.deepcopy(data)

    async def latest_snapshot(self, session_id: str) -> dict[str, Any] | None:
        for run in reversed(self._runs_of(session_id)):
            if run.id in self._snapshots:
                return copy.deepcopy(self._snapshots[run.id])
        return None

    async def append_traces(self, run_id: str, lines: list[dict[str, Any]]) -> None:
        async with self._lock:
            if run_id in self._runs:
                self._traces.setdefault(run_id, []).extend(copy.deepcopy(lines))

    async def incr_quota(self, scope: str, key: str, day: date, limit: int) -> int | None:
        async with self._lock:
            used = self._quota.get((scope, key, day), 0)
            if used + 1 > limit:
                return None
            self._quota[(scope, key, day)] = used + 1
            return used + 1

    async def quota_used(self, scope: str, key: str, day: date) -> int:
        return self._quota.get((scope, key, day), 0)

    async def running_runs(self) -> list[RunRow]:
        return [r.model_copy(deep=True) for r in self._runs.values() if r.status == "running"]

    async def delete_inactive(self, before: datetime) -> int:
        async with self._lock:
            stale = [
                s.id
                for s in self._sessions.values()
                if s.last_active_at < before
                and not any(r.status == "running" for r in self._runs_of(s.id))
            ]
            for sid in stale:
                self._drop(sid)
            return len(stale)

    async def delete_usage_before(self, day: date) -> None:
        async with self._lock:
            for k in [k for k in self._quota if k[2] < day]:
                del self._quota[k]
