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

    async def incr(
        self, provider: str, window: Literal["minute", "day"], start: int, amount: int = 1
    ) -> int:
        async with self._engine.begin() as conn:
            res = await conn.execute(incr_stmt(provider, window, start, amount))
            return int(res.scalar_one())

    async def get(self, provider: str, window: Literal["minute", "day"], start: int) -> int:
        stmt = select(llm_usage.c.count).where(
            llm_usage.c.provider == provider,
            llm_usage.c.window == window,
            llm_usage.c.window_start == start,
        )
        async with self._engine.connect() as conn:
            return int((await conn.execute(stmt)).scalar_one_or_none() or 0)

    async def delete_before(self, window_start: int) -> None:
        """Dọn bản ghi cũ (spec mục 11: giữ 2 ngày)."""
        async with self._engine.begin() as conn:
            await conn.execute(delete(llm_usage).where(llm_usage.c.window_start < window_start))
