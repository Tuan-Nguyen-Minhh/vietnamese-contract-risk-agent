"""Alembic async env. Đọc `DATABASE_URL`; metadata là `src.storage.tables.metadata`."""

import asyncio
import os

from alembic import context
from dotenv import load_dotenv
from sqlalchemy.engine import Connection

import src.retrieval.tables  # noqa: F401  (đăng ký bảng law_* trên metadata)
from src.storage.postgres import make_engine, normalize_url
from src.storage.tables import metadata

load_dotenv()  # đọc .env như Settings; biến môi trường đã đặt vẫn thắng (override=False)

config = context.config
target_metadata = metadata


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Chưa đặt biến môi trường DATABASE_URL")
    return normalize_url(url)


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = make_engine(_database_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
