"""Bảng Postgres (spec backend mục 10). Migration `0001_initial` viết tay khớp file này."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

_TS = DateTime(timezone=True)

sessions = Table(
    "sessions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("client_hash", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("title_locked", Boolean, nullable=False),
    Column("role", Text, nullable=False),
    Column("source_kind", Text, nullable=False),
    Column("sample_id", Text, nullable=True),
    Column("source_name", Text, nullable=False),
    Column("created_at", _TS, nullable=False),
    Column("last_active_at", _TS, nullable=False),
    Index("ix_sessions_client_hash_last_active_at", "client_hash", "last_active_at"),
)

session_sources = Table(
    "session_sources",
    metadata,
    Column("session_id", Text, ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True),
    Column("mime", Text, nullable=True),
    Column("size", Integer, nullable=False),
    Column("bytes", LargeBinary, nullable=True),
    Column("text", Text, nullable=True),
)

runs = Table(
    "runs",
    metadata,
    Column("id", Text, primary_key=True),
    # `ord` giữ thứ tự tạo (started_at có thể trùng).
    Column("ord", BigInteger, Identity(), nullable=False, unique=True),
    Column("session_id", Text, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("request", JSONB, nullable=False),
    Column("status", Text, nullable=False),
    Column("report_version", Integer, nullable=True),
    Column("started_at", _TS, nullable=False),
    Column("finished_at", _TS, nullable=True),
    Index("ix_runs_session_id", "session_id"),
    Index("ix_runs_status", "status"),
)

run_events = Table(
    "run_events",
    metadata,
    Column("run_id", Text, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("seq", Integer, nullable=False),
    Column("event", Text, nullable=False),
    Column("data", JSONB, nullable=False),
    Column("created_at", _TS, nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("run_id", "seq"),
)

run_snapshots = Table(
    "run_snapshots",
    metadata,
    Column("run_id", Text, ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSONB, nullable=False),
)

traces = Table(
    "traces",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Text, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False),
    Column("line", JSONB, nullable=False),
    Index("ix_traces_run_id", "run_id"),
)

quota_usage = Table(
    "quota_usage",
    metadata,
    Column("scope", Text, nullable=False),
    Column("key", Text, nullable=False),
    Column("day", Date, nullable=False),
    Column("count", Integer, nullable=False),
    PrimaryKeyConstraint("scope", "key", "day"),
)

llm_usage = Table(
    "llm_usage",
    metadata,
    Column("provider", Text, nullable=False),
    Column("window", Text, nullable=False),
    Column("window_start", BigInteger, nullable=False),
    Column("count", Integer, nullable=False),
    PrimaryKeyConstraint("provider", "window", "window_start"),
)
