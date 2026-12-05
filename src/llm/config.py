"""LLM provider configuration."""

from pathlib import Path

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


class LLMConfig(BaseModel):
    """Complete LLM configuration with providers and routing."""

    providers: list[ProviderConfig]
    routes: dict[str, list[str]]
    allow_training_providers_for_upload: bool = False

    @model_validator(mode="after")
    def validate_routes(self) -> "LLMConfig":
        """Ensure all providers in routes exist in providers list."""
        provider_names = {p.name for p in self.providers}
        for purpose, route in self.routes.items():
            for provider_name in route:
                if provider_name not in provider_names:
                    raise ValueError(
                        f"Route '{purpose}' references unknown provider '{provider_name}'"
                    )
        return self


def load_llm_config(path: Path) -> LLMConfig:
    """Load LLM configuration from a YAML file."""
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return LLMConfig.model_validate(data)
