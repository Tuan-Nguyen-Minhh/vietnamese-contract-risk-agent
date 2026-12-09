"""LLM provider configuration."""

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, model_validator


class ProviderConfig(BaseModel):
    """Configuration for a single LLM provider."""

    name: str
    base_url: str
    model: str
    api_key_env: str
    supports_tools: bool
    supports_json: bool
    rpm: int
    rpd: int
    trains_on_data: bool
    price_in_per_mtok: float = 0.0
    price_out_per_mtok: float = 0.0
    family: str
    paid: bool = False


class EmbeddingProviderConfig(BaseModel):
    """Một provider embedding (API tương thích OpenAI)."""

    name: str
    base_url: str
    api_key_env: str
    model: str
    trains_on_data: bool
    rpm: int
    tokens_per_day: int


class EmbeddingConfig(BaseModel):
    """Cấu hình embedding: provider và route theo purpose (retrieval.index / retrieval.query)."""

    providers: list[EmbeddingProviderConfig]
    routes: dict[str, list[str]]

    @model_validator(mode="after")
    def validate_routes(self) -> "EmbeddingConfig":
        by_name = {p.name: p for p in self.providers}
        for purpose, route in self.routes.items():
            for name in route:
                if name not in by_name:
                    raise ValueError(
                        f"Embedding route '{purpose}' references unknown provider '{name}'"
                    )
                # Truy vấn có thể là nội dung upload: chỉ provider không train trên dữ liệu.
                if purpose == "retrieval.query" and by_name[name].trains_on_data:
                    raise ValueError(
                        f"Provider '{name}' has trains_on_data: true and cannot be in "
                        "embeddings.routes['retrieval.query']"
                    )
        for purpose in ("retrieval.index", "retrieval.query"):
            if not self.routes.get(purpose):
                raise ValueError(f"embeddings.routes must contain '{purpose}'")
        # Vector index và vector truy vấn phải cùng một model, kể cả khi chuyển provider.
        head_model = by_name[self.routes["retrieval.index"][0]].model
        for purpose in ("retrieval.index", "retrieval.query"):
            for name in self.routes[purpose]:
                if by_name[name].model != head_model:
                    raise ValueError(
                        f"Embedding route '{purpose}' provider '{name}' uses model "
                        f"'{by_name[name].model}', expected '{head_model}' "
                        "(head of retrieval.index)"
                    )
        return self


class LLMConfig(BaseModel):
    """Complete LLM configuration with providers and routing."""

    providers: list[ProviderConfig]
    routes: dict[str, list[str]]
    allow_training_providers_for_upload: bool = False
    embeddings: EmbeddingConfig | None = None

    @model_validator(mode="after")
    def validate_routes(self) -> "LLMConfig":
        """Ensure all providers in routes exist in providers list."""
        provider_names = {p.name for p in self.providers}
        by_name = {p.name: p for p in self.providers}
        for purpose, route in self.routes.items():
            for provider_name in route:
                if provider_name not in provider_names:
                    raise ValueError(
                        f"Route '{purpose}' references unknown provider '{provider_name}'"
                    )
                # Provider trả phí chỉ được nằm trong `eval.judge` (plan eval Task 5).
                if purpose != "eval.judge" and by_name[provider_name].paid:
                    raise ValueError(
                        f"Paid provider '{provider_name}' cannot be in route '{purpose}'; "
                        "paid providers are only allowed in 'eval.judge'"
                    )
        return self


_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def substitute_env(value: str) -> str:
    """Thay `${VAR}` bằng biến môi trường; thiếu thì ném ValueError nêu tên biến."""

    def repl(m: re.Match[str]) -> str:
        name = m.group(1)
        found = os.environ.get(name)
        if not found:
            raise ValueError(f"Environment variable {name} is required by embeddings base_url")
        return found

    return _ENV_REF.sub(repl, value)


def load_llm_config(path: Path) -> LLMConfig:
    """Load LLM configuration from a YAML file.

    `${VAR}` trong `embeddings.providers[].base_url` giữ nguyên; client embedding thay
    khi khởi tạo (`substitute_env`), nên cấu hình chỉ dùng LLM không cần các biến đó.
    """
    with path.open(encoding="utf-8") as f:
        data: Any = yaml.safe_load(f)
    return LLMConfig.model_validate(data)
