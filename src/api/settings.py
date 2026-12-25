from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    database_url: str | None = None
    frontend_origin: str = "http://localhost:5173"
    ip_hash_secret: str = "dev-only-change-me"
    upload_enabled: bool = False
    upload_allow_training_providers: bool = False
    trust_proxy: bool = False
    upload_max_bytes: int = 2_097_152
    upload_max_pages: int = 30
    runs_per_client_per_day: int = 10
    uploads_per_client_per_day: int = 3
    uploads_per_ip_per_day: int = 10
    uploads_global_per_day: int = 50
    runs_per_ip_per_day: int = 30
    runs_global_per_day: int = 150
    requests_per_client_per_minute: int = 60
    requests_per_ip_per_minute: int = 180
    langfuse_sample_rate: float = 1.0
    samples_path: Path = Path("samples/samples.yaml")
    llm_config_path: Path = Path("config/llm.yaml")
    laws_path: Path = Path("tests/fixtures/laws/fake_laws.yaml")
    rules_path: Path = Path("tests/fixtures/rules/fake_rules.yaml")
    checklists_path: Path = Path("tests/fixtures/checklists/fake_checklists.yaml")
