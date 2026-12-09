"""Các thành phần dùng chung của API, dựng một lần khi khởi động."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncEngine

from src.agent.langfuse_sink import make_langfuse_factory
from src.agent.trace import LangfuseFactory, TraceSink, check_trace_fields
from src.api.samples import SampleCatalog
from src.api.settings import Settings
from src.domain.types import ContentOrigin
from src.llm.config import LLMConfig, load_llm_config
from src.llm.embeddings import EmbeddingClient, OpenAICompatEmbeddingClient
from src.llm.langfuse_client import langfuse_from_env
from src.llm.ratelimit import InMemoryUsageStore, UsageStore
from src.quota.usage import PostgresUsageStore
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.repo import PgLawRepo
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
    # Factory sink Langfuse (metadata) cho mỗi run; `None` khi chưa cấu hình khóa.
    langfuse_factory: LangfuseFactory | None = None
    clock: Callable[[], datetime] = field(default=_utcnow)
    engine: AsyncEngine | None = None  # đóng khi tắt app


def load_llm_config_with_fallback(path: Path) -> LLMConfig:
    """Dùng `config/llm.yaml`; chưa có thì dùng `config/llm.example.yaml` (chạy local, test)."""
    if path.exists():
        return load_llm_config(path)
    logger.warning("llm config %s không tồn tại, dùng %s", path, LLM_EXAMPLE_PATH)
    return load_llm_config(LLM_EXAMPLE_PATH)


class LogTraceSink:
    """Trace của kho luật dùng chung nhiều lượt chạy: chỉ log metadata, không giữ trong RAM."""

    wants_content = False

    def __init__(self) -> None:
        self._log = logging.getLogger("api.law_trace")

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        self._log.info(json.dumps({"kind": kind, **fields}, ensure_ascii=False, default=str))

    def record_content(self, kind: str, **fields: Any) -> None:
        """Sink không nhận nội dung: bỏ qua mọi lời gọi (không ghi gì)."""
        return None


def build_embedder(
    llm_cfg: LLMConfig, usage: UsageStore, trace: TraceSink
) -> EmbeddingClient | None:
    """Thiếu khối `embeddings` hoặc biến `${...}` trong `base_url` thì `None` (kho
    luật chạy `bm25_only`), không ném. Chỉ các biến dạng `${...}` này được phát hiện
    eager khi dựng client; thiếu khóa API theo `api_key_env` là lỗi lazy theo thiết
    kế (Task 6): client dựng được, lỗi chỉ lộ khi embed và kho luật hạ chế độ từng
    search, nên `/api/health` vẫn có thể báo `ok`."""
    if llm_cfg.embeddings is None:
        return None
    try:
        return OpenAICompatEmbeddingClient(llm_cfg.embeddings, usage, trace)
    except (KeyError, ValueError) as exc:
        logger.error("embedding client unavailable, law store bm25_only: %s", exc)
        return None


def build_services(settings: Settings) -> Services:
    """Có `database_url` thì Postgres; không thì bộ nhớ (chạy local không cần DB)."""
    store: Store
    usage: UsageStore
    law_store: LawStore
    engine: AsyncEngine | None = None
    llm_cfg = load_llm_config_with_fallback(settings.llm_config_path)
    if settings.database_url:
        engine = make_engine(settings.database_url)  # không kết nối cho tới lần dùng đầu
        store = PostgresStore(engine)
        usage = PostgresUsageStore(engine)
        trace = LogTraceSink()
        law_store = HybridLawStore(
            PgLawRepo(engine), build_embedder(llm_cfg, usage, trace), trace
        )
    else:
        store = InMemoryStore()
        usage = InMemoryUsageStore()
        law_store = InMemoryLawStore.load(settings.laws_path)
    # Backend không bao giờ bật nội dung trace (spec eval 9.4): factory chỉ dựng
    # sink metadata; tham số bật nội dung không tồn tại ở đây.
    lf_client = langfuse_from_env()
    lf_factory = (
        make_langfuse_factory(lf_client, sample_rate=settings.langfuse_sample_rate)
        if lf_client is not None
        else None
    )
    return Services(
        store=store,
        usage=usage,
        law_store=law_store,
        llm_cfg=llm_cfg,
        samples=SampleCatalog.load(settings.samples_path),
        langfuse_factory=lf_factory,
        engine=engine,
    )
