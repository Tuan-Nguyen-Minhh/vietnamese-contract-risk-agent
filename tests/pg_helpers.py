"""Tiện ích test Postgres dùng chung: `metadata` có bảng `law_*` (cột vector) nên cần extension."""

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

from src.storage.tables import metadata


async def create_all(conn: AsyncConnection) -> None:
    await conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
    await conn.run_sync(metadata.create_all)
