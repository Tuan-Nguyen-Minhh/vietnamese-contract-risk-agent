"""`Store` trên Postgres (SQLAlchemy 2 async + asyncpg). Hành vi phải giống `InMemoryStore`."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import Integer, and_, cast, delete, exists, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from src.domain.types import RoleCode
from src.storage.models import EventRow, RunRow, RunStatus, SessionRow, SourceRow
from src.storage.tables import (
    quota_usage,
    run_events,
    run_snapshots,
    runs,
    session_sources,
    sessions,
    traces,
)

_FK_VIOLATION_SQLSTATE = "23503"


def normalize_url(url: str) -> str:
    """Neon trả `postgresql://...`; asyncpg cần `postgresql+asyncpg://`."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


def make_engine(url: str) -> AsyncEngine:
    # statement_cache_size=0: an toàn với pooler PgBouncer (chế độ transaction) của Neon.
    # Tắt pool_pre_ping (tốn ~1 RTT mỗi lần checkout trên Neon); pool_recycle=240
    # giữ kết nối dưới ngưỡng idle timeout 5 phút của Neon.
    return create_async_engine(
        normalize_url(url),
        connect_args={"statement_cache_size": 0},
        pool_pre_ping=False,
        pool_recycle=240,
    )


def is_fk_violation(exc: IntegrityError) -> bool:
    """Đúng khi lỗi gốc là asyncpg `ForeignKeyViolationError` (SQLSTATE 23503)."""
    seen: list[BaseException] = []
    cur: BaseException | None = exc.orig
    while cur is not None and cur not in seen:
        seen.append(cur)
        if getattr(cur, "sqlstate", None) == _FK_VIOLATION_SQLSTATE:
            return True
        cur = cur.__cause__
    return False


def incr_quota_stmt(scope: str, key: str, day: date, limit: int) -> Any:
    """Upsert nguyên tử: chỉ tăng khi `count < limit`; không trả dòng nào nghĩa là hết lượt."""
    ins = pg_insert(quota_usage).values(scope=scope, key=key, day=day, count=1)
    return ins.on_conflict_do_update(
        index_elements=["scope", "key", "day"],
        set_={"count": quota_usage.c.count + 1},
        where=quota_usage.c.count < limit,
    ).returning(quota_usage.c.count)


def _session_row(m: Any) -> SessionRow:
    return SessionRow.model_validate(dict(m))


def _run_row(m: Any) -> RunRow:
    d = {k: v for k, v in dict(m).items() if k != "ord"}
    return RunRow.model_validate(d)


class PostgresStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create_session(self, row: SessionRow, source: SourceRow | None) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(insert(sessions).values(**row.model_dump()))
            if source is not None:
                await conn.execute(
                    insert(session_sources).values(
                        session_id=source.session_id,
                        mime=source.mime,
                        size=source.size,
                        bytes=source.data,
                        text=source.text,
                    )
                )

    async def get_session(self, client_hash: str, session_id: str) -> SessionRow | None:
        stmt = select(sessions).where(
            sessions.c.id == session_id, sessions.c.client_hash == client_hash
        )
        async with self._engine.connect() as conn:
            m = (await conn.execute(stmt)).mappings().first()
        return _session_row(m) if m is not None else None

    async def list_sessions(self, client_hash: str) -> list[SessionRow]:
        stmt = (
            select(sessions)
            .where(sessions.c.client_hash == client_hash)
            .order_by(sessions.c.last_active_at.desc())
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [_session_row(m) for m in rows]

    async def rename_session(self, client_hash: str, session_id: str, title: str) -> bool:
        stmt = (
            update(sessions)
            .where(sessions.c.id == session_id, sessions.c.client_hash == client_hash)
            .values(title=title, title_locked=True)
        )
        async with self._engine.begin() as conn:
            res = await conn.execute(stmt)
        return res.rowcount > 0

    async def set_auto_title(self, session_id: str, title: str) -> None:
        stmt = (
            update(sessions)
            .where(sessions.c.id == session_id, sessions.c.title_locked.is_(False))
            .values(title=title)
        )
        async with self._engine.begin() as conn:
            await conn.execute(stmt)

    async def set_role(self, session_id: str, role: RoleCode) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(sessions).where(sessions.c.id == session_id).values(role=role)
            )

    async def touch(self, session_id: str, now: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(sessions).where(sessions.c.id == session_id).values(last_active_at=now)
            )

    async def delete_session(self, client_hash: str, session_id: str) -> bool:
        stmt = delete(sessions).where(
            sessions.c.id == session_id, sessions.c.client_hash == client_hash
        )
        async with self._engine.begin() as conn:
            res = await conn.execute(stmt)
        return res.rowcount > 0

    async def get_source(self, session_id: str) -> SourceRow | None:
        stmt = select(session_sources).where(session_sources.c.session_id == session_id)
        async with self._engine.connect() as conn:
            m = (await conn.execute(stmt)).mappings().first()
        if m is None:
            return None
        return SourceRow(
            session_id=m["session_id"],
            mime=m["mime"],
            size=m["size"],
            data=bytes(m["bytes"]) if m["bytes"] is not None else None,
            text=m["text"],
        )

    async def create_run_if_idle(self, row: RunRow) -> bool:
        async with self._engine.begin() as conn:
            locked = await conn.execute(
                select(sessions.c.id).where(sessions.c.id == row.session_id).with_for_update()
            )
            if locked.first() is None:
                return False
            busy = await conn.execute(
                select(runs.c.id)
                .where(runs.c.session_id == row.session_id, runs.c.status == "running")
                .limit(1)
            )
            if busy.first() is not None:
                return False
            await conn.execute(insert(runs).values(**row.model_dump()))
            return True

    async def finish_run(self, run_id: str, status: RunStatus, finished_at: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(runs)
                .where(runs.c.id == run_id)
                .values(status=status, finished_at=finished_at)
            )

    async def list_runs(self, session_id: str) -> list[RunRow]:
        stmt = select(runs).where(runs.c.session_id == session_id).order_by(runs.c.ord)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [_run_row(m) for m in rows]

    async def append_event(self, ev: EventRow) -> None:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(insert(run_events).values(**ev.model_dump()))
        except IntegrityError as exc:
            if not is_fk_violation(exc):
                raise  # trùng (run_id, seq) và lỗi khác không được nuốt
            # lượt chạy (hoặc session) đã bị xóa: bỏ qua như InMemoryStore

    async def events_after(self, run_id: str, after_seq: int) -> list[EventRow]:
        stmt = (
            select(run_events.c.run_id, run_events.c.seq, run_events.c.event, run_events.c.data)
            .where(run_events.c.run_id == run_id, run_events.c.seq > after_seq)
            .order_by(run_events.c.seq)
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [EventRow.model_validate(dict(m)) for m in rows]

    async def max_report_version(self, session_id: str) -> int:
        version = cast(run_events.c.data["version"].astext, Integer)
        stmt = (
            select(func.coalesce(func.max(version), 0))
            .select_from(run_events.join(runs, runs.c.id == run_events.c.run_id))
            .where(runs.c.session_id == session_id, run_events.c.event == "report_ready")
        )
        async with self._engine.connect() as conn:
            return int((await conn.execute(stmt)).scalar_one())

    async def save_snapshot(self, run_id: str, data: dict[str, Any]) -> None:
        stmt = pg_insert(run_snapshots).values(run_id=run_id, data=data)
        stmt = stmt.on_conflict_do_update(
            index_elements=["run_id"], set_={"data": stmt.excluded.data}
        )
        try:
            async with self._engine.begin() as conn:
                await conn.execute(stmt)
        except IntegrityError as exc:
            if not is_fk_violation(exc):
                raise

    async def latest_snapshot(self, session_id: str) -> dict[str, Any] | None:
        stmt = (
            select(run_snapshots.c.data)
            .select_from(run_snapshots.join(runs, runs.c.id == run_snapshots.c.run_id))
            .where(runs.c.session_id == session_id)
            .order_by(runs.c.ord.desc())
            .limit(1)
        )
        async with self._engine.connect() as conn:
            data = (await conn.execute(stmt)).scalar_one_or_none()
        return dict(data) if data is not None else None

    async def append_traces(self, run_id: str, lines: list[dict[str, Any]]) -> None:
        if not lines:
            return
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    insert(traces), [{"run_id": run_id, "line": line} for line in lines]
                )
        except IntegrityError as exc:
            if not is_fk_violation(exc):
                raise

    async def incr_quota(self, scope: str, key: str, day: date, limit: int) -> int | None:
        if limit < 1:
            return None
        async with self._engine.begin() as conn:
            res = await conn.execute(incr_quota_stmt(scope, key, day, limit))
            count: int | None = res.scalar_one_or_none()
            return count

    async def quota_used(self, scope: str, key: str, day: date) -> int:
        stmt = select(quota_usage.c.count).where(
            quota_usage.c.scope == scope, quota_usage.c.key == key, quota_usage.c.day == day
        )
        async with self._engine.connect() as conn:
            return int((await conn.execute(stmt)).scalar_one_or_none() or 0)

    async def running_runs(self) -> list[RunRow]:
        stmt = select(runs).where(runs.c.status == "running").order_by(runs.c.ord)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [_run_row(m) for m in rows]

    async def delete_inactive(self, before: datetime) -> int:
        running = exists().where(
            and_(runs.c.session_id == sessions.c.id, runs.c.status == "running")
        )
        stmt = (
            delete(sessions)
            .where(sessions.c.last_active_at < before, ~running)
            .returning(sessions.c.id)
        )
        async with self._engine.begin() as conn:
            return len((await conn.execute(stmt)).all())

    async def delete_usage_before(self, day: date) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(delete(quota_usage).where(quota_usage.c.day < day))
