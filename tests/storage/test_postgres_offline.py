"""Kiểm tra không cần DB: SQL biên dịch cho Postgres, migration khớp `tables.metadata`."""

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql

from src.storage.postgres import incr_quota_stmt, make_engine, normalize_url
from src.storage.tables import metadata

MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0001_initial.py"


def _load_migration() -> Any:
    spec = importlib.util.spec_from_file_location("m0001", MIGRATION)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_incr_quota_sql() -> None:
    sql = str(
        incr_quota_stmt("client", "h", date(2026, 12, 6), 3).compile(dialect=postgresql.dialect())
    )
    assert "ON CONFLICT (scope, key, day) DO UPDATE" in sql
    assert "SET count = (quota_usage.count + %(count_1)s" in sql
    assert "WHERE quota_usage.count < %(count_2)s" in sql
    assert "RETURNING quota_usage.count" in sql


def test_normalize_url_and_engine() -> None:
    assert normalize_url("postgresql://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert normalize_url("postgres://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert normalize_url("postgresql+asyncpg://u@h/db") == "postgresql+asyncpg://u@h/db"
    eng = make_engine("postgresql://u:p@h/db")
    assert eng.url.drivername == "postgresql+asyncpg"
    assert eng.sync_engine.pool._pre_ping is False
    assert eng.sync_engine.pool._recycle == 240


def test_migration_matches_metadata() -> None:
    mod = _load_migration()
    assert mod.revision == "0001" and mod.down_revision is None
    # Chạy upgrade() ở chế độ offline (SQL), rồi so với metadata bằng cách ghi nhận bảng/cột.
    created: dict[str, set[str]] = {}
    indexes: set[str] = set()
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": _Sink()}
    )
    with Operations.context(ctx) as ops:
        recorder = _Recorder(ops, created, indexes)
        mod.op = recorder
        mod.upgrade()
    # Bảng `law_*` thuộc migration 0002 (kho luật), không nằm trong 0001.
    base = [t for t in metadata.tables.values() if not t.name.startswith("law_")]
    assert created == {t.name: {c.name for c in t.columns} for t in base}
    assert indexes == {i.name for t in base for i in t.indexes}


class _Sink:
    def write(self, _: str) -> int:
        return 0

    def flush(self) -> None:
        return None


class _Recorder:
    def __init__(self, ops: Operations, created: dict[str, set[str]], indexes: set[str]) -> None:
        self._ops = ops
        self._created = created
        self._indexes = indexes

    def create_table(self, name: str, *items: Any, **kw: Any) -> None:
        self._created[name] = {c.name for c in items if hasattr(c, "type") and hasattr(c, "name")}
        self._ops.create_table(name, *items, **kw)

    def create_index(self, name: str, *a: Any, **kw: Any) -> None:
        self._indexes.add(name)
        self._ops.create_index(name, *a, **kw)

