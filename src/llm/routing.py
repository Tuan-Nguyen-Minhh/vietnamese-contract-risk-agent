"""LLM provider routing logic."""

from src.domain.types import ContentOrigin
from src.llm.config import LLMConfig, ProviderConfig


def candidates(
    cfg: LLMConfig,
    purpose: str,
    *,
    need_tools: bool,
    need_json: bool,
    origin: ContentOrigin,
) -> list[ProviderConfig]:
    """Get candidate providers for a purpose, filtered by capabilities and origin."""
    route = cfg.routes.get(purpose, [])
    provider_map = {p.name: p for p in cfg.providers}

    result: list[ProviderConfig] = []
    for provider_name in route:
        provider = provider_map[provider_name]

        # Filter by tools capability
        if need_tools and not provider.supports_tools:
            continue

        # Filter by JSON capability
        if need_json and not provider.supports_json:
            continue

        # Filter by trains_on_data for upload origin
        if origin == "upload" and provider.trains_on_data:
            if not cfg.allow_training_providers_for_upload:
                continue

        result.append(provider)

    return result


__all__ = ["candidates", "LLMConfig", "ProviderConfig"]
