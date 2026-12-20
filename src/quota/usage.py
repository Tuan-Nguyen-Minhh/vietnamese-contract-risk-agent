"""`UsageStore` bền vững trên bảng `llm_usage` (sống qua lần máy ngủ/khởi động lại)."""

from typing import Any, Literal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine

from src.storage.tables import llm_usage


def incr_stmt(provider: str, window: str, start: int, amount: int) -> Any:
    """Upsert cộng `amount`: chèn `count = amount`, trùng khóa thì `count = count + amount`."""
    ins = pg_insert(llm_usage).values(
        provider=provider, window=window, window_start=start, count=amount
    )
    return ins.on_conflict_do_update(
        index_elements=["provider", "window", "window_start"],
        set_={"count": llm_usage.c.count + amount},
    ).returning(llm_usage.c.count)


class PostgresUsageStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        # Backend/CLI chạy 1 worker (CLAUDE.md §9): cache đọc/ghi xuyên thấu giúp giảm RTT Neon.
        self._ac = engine.execution_options(isolation_level="AUTOCOMMIT")
        self._cache: dict[tuple[str, str, int], int] = {}

    def _cache_set(self, key: tuple[str, str, int], value: int) -> None:
        if len(self._cache) >= 1024 and key not in self._cache:
            # Cắt bớt bản ghi cũ nhất theo window_start để tránh phình RAM.
            oldest = sorted(self._cache, key=lambda k: k[2])[: len(self._cache) - 511]
            for k in oldest:
                self._cache.pop(k, None)
        self._cache[key] = value

    async def incr(
        self, provider: str, window: Literal["minute", "day"], start: int, amount: int = 1
    ) -> int:
        async with self._ac.connect() as conn:
            res = await conn.execute(incr_stmt(provider, window, start, amount))
            val = int(res.scalar_one())
        self._cache_set((provider, window, start), val)
        return val

    async def get(self, provider: str, window: Literal["minute", "day"], start: int) -> int:
        key = (provider, window, start)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        stmt = select(llm_usage.c.count).where(
            llm_usage.c.provider == provider,
            llm_usage.c.window == window,
            llm_usage.c.window_start == start,
        )
        async with self._ac.connect() as conn:
            val = int((await conn.execute(stmt)).scalar_one_or_none() or 0)
        self._cache_set(key, val)
        return val

    async def delete_before(self, window_start: int) -> None:
        """Dọn bản ghi cũ (spec mục 11: giữ 2 ngày)."""
        async with self._ac.connect() as conn:
            await conn.execute(delete(llm_usage).where(llm_usage.c.window_start < window_start))
        stale = [k for k in self._cache if k[2] < window_start]
        for k in stale:
            self._cache.pop(k, None)
