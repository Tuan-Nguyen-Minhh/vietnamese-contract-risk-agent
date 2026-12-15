"""Task 10 (plan kho luật): `build_services` dựng kho luật đúng chế độ, `/api/health`
báo trạng thái kho luật, `lifespan` gọi `law_store.start()` (spec kho luật §9.3, §14)."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from httpx import ASGITransport

from src.agent.trace import MemoryTraceSink
from src.api.app import create_app
from src.api.services import Services, build_services, load_llm_config_with_fallback
from src.api.settings import Settings
from src.llm.embeddings import FakeEmbeddingClient, OpenAICompatEmbeddingClient
from src.llm.ratelimit import InMemoryUsageStore
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.repo import MemoryLawRepo
from src.retrieval.store import InMemoryLawStore
from src.retrieval.sync import sync_corpus
from src.storage.memory import InMemoryStore
from src.storage.postgres import make_engine
from src.storage.tables import metadata
from tests.pg_helpers import create_all
from tests.retrieval.test_hybrid import make_repo

FAKE_DB_URL = "postgresql+asyncpg://user:pass@localhost:5432/fake"


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, ip_hash_secret="test-secret", **overrides)  # type: ignore[call-arg]


FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"


def _write_config(
    path: Path, *, embeddings: bool, env_ref: bool = False, embedding_model: str = "@cf/baai/bge-m3"
) -> Path:
    """Cấu hình LLM tối thiểu; `embeddings` bật/tắt khối `embeddings` như file thật."""
    base_url = (
        "https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/v1"
        if env_ref
        else "https://example.invalid/v1"
    )
    text = """providers:
  - name: fake
    family: fake
    base_url: "https://example.invalid/v1"
    model: "fake-model"
    api_key_env: "FAKE_KEY"
    supports_tools: true
    supports_json: true
    rpm: 60
    rpd: 1000
    trains_on_data: false
routes:
  b1.metadata: ["fake"]
"""
    if embeddings:
        text += f"""embeddings:
  providers:
    - name: cloudflare
      base_url: "{base_url}"
      api_key_env: "CLOUDFLARE_API_TOKEN"
      model: "{embedding_model}"
      trains_on_data: false
      rpm: 3000
      tokens_per_day: 8000000
  routes:
    retrieval.index: ["cloudflare"]
    retrieval.query: ["cloudflare"]
"""
    path.write_text(text, encoding="utf-8")
    return path


def test_build_services_without_database_uses_inmemory_law_store() -> None:
    services = build_services(_settings())
    assert isinstance(services.store, InMemoryStore)
    assert isinstance(services.law_store, InMemoryLawStore)
    assert services.engine is None


async def test_build_services_with_database_and_embeddings_uses_hybrid_with_embedder(
    tmp_path: Path,
) -> None:
    cfg = _write_config(tmp_path / "llm.yaml", embeddings=True)
    services = build_services(_settings(database_url=FAKE_DB_URL, llm_config_path=cfg))
    try:
        store = cast(HybridLawStore, services.law_store)
        assert isinstance(store, HybridLawStore)
        embedder = store._embedder  # noqa: SLF001
        assert isinstance(embedder, OpenAICompatEmbeddingClient)
        assert embedder.model == "@cf/baai/bge-m3"
    finally:
        assert services.engine is not None
        await services.engine.dispose()


async def test_build_services_with_database_without_embeddings_is_bm25_only(
    tmp_path: Path,
) -> None:
    cfg = _write_config(tmp_path / "llm.yaml", embeddings=False)
    services = build_services(_settings(database_url=FAKE_DB_URL, llm_config_path=cfg))
    try:
        store = cast(HybridLawStore, services.law_store)
        assert isinstance(store, HybridLawStore)
        assert store._embedder is None  # noqa: SLF001  # thiếu `embeddings` thì chỉ BM25
    finally:
        assert services.engine is not None
        await services.engine.dispose()


async def test_build_services_missing_embedding_env_var_degrades_to_no_embedder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Thiếu biến môi trường trong `base_url` embedding thì kho luật hạ `bm25_only`,
    không làm sập khởi động API (hướng hạ chế độ ở spec §9.3)."""
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    cfg = _write_config(tmp_path / "llm.yaml", embeddings=True, env_ref=True)
    services = build_services(_settings(database_url=FAKE_DB_URL, llm_config_path=cfg))
    try:
        store = cast(HybridLawStore, services.law_store)
        assert isinstance(store, HybridLawStore)
        assert store._embedder is None  # noqa: SLF001
    finally:
        assert services.engine is not None
        await services.engine.dispose()


async def _health_laws(law_store: Any) -> str:
    settings = _settings()
    services = Services(
        store=InMemoryStore(),
        usage=InMemoryUsageStore(),
        law_store=law_store,
        llm_cfg=load_llm_config_with_fallback(settings.llm_config_path),
    )
    app = create_app(settings, services)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    return str(body["laws"])


async def test_health_reports_fixture_for_inmemory_store() -> None:
    services = build_services(_settings())
    assert await _health_laws(services.law_store) == "fixture"


async def test_health_reports_empty_for_hybrid_on_empty_repo() -> None:
    repo = MemoryLawRepo([], [], [], {}, {}, None)
    store = HybridLawStore(repo, FakeEmbeddingClient(), MemoryTraceSink())
    await store.start()
    assert store.status == "empty"
    assert await _health_laws(store) == "empty"


async def test_health_reports_bm25_only_without_embedder() -> None:
    store = HybridLawStore(await make_repo(), None, MemoryTraceSink())
    await store.start()
    assert store.status == "bm25_only"
    assert await _health_laws(store) == "bm25_only"


async def test_health_reports_ok_for_hybrid_with_data_and_embedder() -> None:
    store = HybridLawStore(await make_repo(), FakeEmbeddingClient(), MemoryTraceSink())
    await store.start()
    assert store.status == "ok"
    assert await _health_laws(store) == "ok"


class _StartRecordingStore:
    """Kho luật giả đủ `LawStore` + `status` + `start` để kiểm `lifespan`."""

    status = "ok"

    def __init__(self) -> None:
        self.started = False

    async def start(self) -> None:
        self.started = True

    async def search(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    async def get(self, *args: Any, **kwargs: Any) -> None:
        return None


async def test_lifespan_calls_law_store_start() -> None:
    settings = _settings()
    services = build_services(settings)
    stub = _StartRecordingStore()
    services.law_store = stub  # type: ignore[assignment]
    app = create_app(settings, services)
    async with app.router.lifespan_context(app):
        assert stub.started is True


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL chưa đặt")
async def test_build_services_real_postgres_after_sync_reports_ok(tmp_path: Path) -> None:
    """Đấu nối thật: đồng bộ fixture vào Postgres rồi `build_services` dựng
    `HybridLawStore` trên cùng DB đó; `start()` xong trạng thái `ok`, `get` được
    điều luật. Embedder chỉ cần khớp model của chỉ mục (`fake-embedding`), không
    gọi mạng trong test này (`get` không embed)."""
    url = os.environ["TEST_DATABASE_URL"]
    sync_engine = make_engine(url)
    try:
        async with sync_engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
            await create_all(conn)
        await sync_corpus(sync_engine, FIXTURE, FakeEmbeddingClient(), "syllable_bigram")
    finally:
        await sync_engine.dispose()

    cfg = _write_config(
        tmp_path / "llm.yaml", embeddings=True, embedding_model=FakeEmbeddingClient.model
    )
    services = build_services(_settings(database_url=url, llm_config_path=cfg))
    assert services.engine is not None
    try:
        store = cast(HybridLawStore, services.law_store)
        assert isinstance(store, HybridLawStore)
        await store.start()
        assert store.status == "ok"
        art = await store.get("01/2026/TEST", "2", date(2026, 3, 15))
        assert art is not None and art.article == "2"
    finally:
        async with services.engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
        await services.engine.dispose()
