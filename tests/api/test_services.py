from pathlib import Path

from src.api.services import build_services
from src.api.settings import Settings
from src.llm.ratelimit import InMemoryUsageStore
from src.quota.usage import PostgresUsageStore
from src.storage.memory import InMemoryStore
from src.storage.postgres import PostgresStore


def _settings(**kw: object) -> Settings:
    return Settings(_env_file=None, **kw)  # type: ignore[call-arg]


def test_build_services_memory_without_database_url() -> None:
    s = build_services(_settings(llm_config_path=Path("config/does-not-exist.yaml")))
    assert isinstance(s.store, InMemoryStore)
    assert isinstance(s.usage, InMemoryUsageStore)
    assert s.llm_cfg.providers  # rơi về config/llm.example.yaml
    assert s.run_manager is None
    assert s.samples is not None
    for sample_id in ("mb-01", "ld-01", "tt-01"):
        assert s.samples.get(sample_id) is not None
    assert s.clock().tzinfo is not None


def test_build_services_postgres_with_plain_url_no_connection() -> None:
    s = build_services(_settings(database_url="postgresql://u:p@localhost:1/db"))
    assert isinstance(s.store, PostgresStore)
    assert isinstance(s.usage, PostgresUsageStore)
