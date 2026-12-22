"""Tests for the provider smoke script (no network)."""

from pathlib import Path

import pytest

from scripts.llm.smoke import CheckResult, probe_provider
from src.llm.adapters.base import ProviderError
from src.llm.config import ProviderConfig, load_llm_config
from src.llm.types import LLMResponse, Message, ToolCallRequest, ToolDef

REPO = Path(__file__).resolve().parents[2]


def make_provider(key_env: str = "SMOKE_TEST_KEY") -> ProviderConfig:
    return ProviderConfig(
        name="p",
        base_url="https://api.test/v1",
        model="m",
        api_key_env=key_env,
        supports_tools=True,
        supports_json=True,
        rpm=1,
        rpd=1,
        trains_on_data=True,
        family="fam_p",
    )


class ScriptedAdapter:
    def __init__(self, fail_tools: bool = False) -> None:
        self.fail_tools = fail_tools
        self.calls: list[tuple[bool, bool]] = []

    async def complete(
        self,
        provider: ProviderConfig,
        messages: list[Message],
        tools: list[ToolDef] | None,
        json_mode: bool,
        timeout_s: float,
    ) -> LLMResponse:
        self.calls.append((tools is not None, json_mode))
        if tools is not None:
            if self.fail_tools:
                raise ProviderError(status=400, retryable=False, message="HTTP 400: tools")
            return LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallRequest(id="1", name="get_weather", arguments='{"city":"Hà Nội"}')
                ],
                tokens_in=5, tokens_out=3, provider=provider.name, model="m", latency_ms=0,
            )
        content = '{"ok": true}' if json_mode else "pong"
        return LLMResponse(
            content=content, tool_calls=[], tokens_in=5, tokens_out=1,
            provider=provider.name, model="m", latency_ms=0,
        )


def test_example_config_loads() -> None:
    cfg = load_llm_config(REPO / "config" / "llm.example.yaml")
    names = {p.name for p in cfg.providers}
    assert names == {
        "groq", "groq-oss20", "zai", "gemini", "gemini-25",
        "openrouter", "openrouter-glm5", "cohere", "paid_example",
    }
    assert {p.name for p in cfg.providers if p.paid} == {"paid_example"}
    assert all(p.family for p in cfg.providers)
    assert cfg.allow_training_providers_for_upload is False
    assert cfg.embeddings is not None
    assert cfg.embeddings.routes["retrieval.query"] == ["cloudflare"]


async def test_probe_skips_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMOKE_TEST_KEY", raising=False)
    adapter = ScriptedAdapter()
    results = await probe_provider(make_provider(), adapter)
    assert [r.status for r in results] == ["skip"]
    assert adapter.calls == []


async def test_probe_all_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMOKE_TEST_KEY", "x")
    results = await probe_provider(make_provider(), ScriptedAdapter())
    assert [(r.check, r.status) for r in results] == [
        ("chat", "ok"), ("tools", "ok"), ("json", "ok"),
    ]


async def test_probe_reports_tool_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMOKE_TEST_KEY", "x")
    results = await probe_provider(make_provider(), ScriptedAdapter(fail_tools=True))
    tools = next(r for r in results if r.check == "tools")
    assert isinstance(tools, CheckResult)
    assert tools.status == "fail"
    assert "400" in tools.detail
