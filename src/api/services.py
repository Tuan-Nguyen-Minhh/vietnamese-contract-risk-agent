"""Các thành phần dùng chung của API, dựng một lần khi khởi động."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncEngine

from src.api.samples import SampleCatalog
from src.api.settings import Settings
from src.domain.types import ContentOrigin
from src.llm.config import LLMConfig, load_llm_config
from src.llm.ratelimit import InMemoryUsageStore, UsageStore
from src.quota.usage import PostgresUsageStore
from src.retrieval.store import InMemoryLawStore, LawStore
from src.storage.memory import InMemoryStore
from src.storage.postgres import PostgresStore, make_engine
from src.storage.store import Store

if TYPE_CHECKING:
    from src.runs.manager import RunManager

CapacityFn = Callable[[list[str], ContentOrigin], Awaitable[int]]

logger = logging.getLogger("api.services")

LLM_EXAMPLE_PATH = Path("config/llm.example.yaml")


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Services:
    store: Store
    usage: UsageStore
    law_store: LawStore
    llm_cfg: LLMConfig
    run_manager: RunManager | None = None
    samples: SampleCatalog | None = None
    # Số lời gọi LLM còn lại hôm nay cho các `purpose`; `None` = dùng `LLMClient.capacity` thật.
    capacity_fn: CapacityFn | None = None
    clock: Callable[[], datetime] = field(default=_utcnow)
    engine: AsyncEngine | None = None  # đóng khi tắt app


def load_llm_config_with_fallback(path: Path) -> LLMConfig:
    """Dùng `config/llm.yaml`; chưa có thì dùng `config/llm.example.yaml` (chạy local, test)."""
    if path.exists():
        return load_llm_config(path)
    logger.warning("llm config %s không tồn tại, dùng %s", path, LLM_EXAMPLE_PATH)
    return load_llm_config(LLM_EXAMPLE_PATH)


def build_services(settings: Settings) -> Services:
    """Có `database_url` thì Postgres; không thì bộ nhớ (chạy local không cần DB)."""
    store: Store
    usage: UsageStore
    engine: AsyncEngine | None = None
    if settings.database_url:
        engine = make_engine(settings.database_url)  # không kết nối cho tới lần dùng đầu
        store = PostgresStore(engine)
        usage = PostgresUsageStore(engine)
    else:
        store = InMemoryStore()
        usage = InMemoryUsageStore()
    return Services(
        store=store,
        usage=usage,
        law_store=InMemoryLawStore.load(settings.laws_path),
        llm_cfg=load_llm_config_with_fallback(settings.llm_config_path),
        samples=SampleCatalog.load(settings.samples_path),
        engine=engine,
    )
