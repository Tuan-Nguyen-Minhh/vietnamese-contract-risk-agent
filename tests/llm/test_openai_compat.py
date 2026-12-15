"""Tests for OpenAICompatAdapter."""

import os
from unittest.mock import AsyncMock, MagicMock, patch

import openai
import pytest

from src.llm.adapters.base import ProviderError
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.config import ProviderConfig
from src.llm.types import Message, ToolDef


def make_provider_config() -> ProviderConfig:
    return ProviderConfig(
        name="test_provider",
        base_url="https://api.test.com/v1",
        model="test-model",
        api_key_env="TEST_KEY",
        supports_tools=True,
        supports_json=True,
        rpm=30,
        rpd=1000,
        trains_on_data=False,
        price_in_per_mtok=0.0,
        price_out_per_mtok=0.0,
        family="fam_test",
    )


class TestOpenAICompatAdapter:
    """Tests for OpenAICompatAdapter using mocked openai SDK."""

    @pytest.fixture(autouse=True)
    def set_env(self):
        """Set TEST_KEY environment variable for tests."""
        os.environ["TEST_KEY"] = "test-key"
        yield
        os.environ.pop("TEST_KEY", None)

    @pytest.mark.asyncio
    async def test_complete_with_tool_calls(self):
        """Adapter should parse tool_calls from response."""
        provider = make_provider_config()

        # Mock the openai client
        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            # Create mock response
            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[0].message.content = None
            
            # Create a proper mock for tool_calls with string attributes
            mock_tool_call = MagicMock()
            mock_tool_call.id = "call_123"
            mock_tool_call.function = MagicMock()
            mock_tool_call.function.name = "search_law"
            mock_tool_call.function.arguments = '{"query": "test", "k": 5}'
            
            mock_response.choices[0].message.tool_calls = [mock_tool_call]
            mock_response.usage = MagicMock(prompt_tokens=100, completion_tokens=50)
            mock_response.model = "test-model"

            mock_client.chat.completions.create.return_value = mock_response

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]
            tools = [
                ToolDef(
                    name="search_law",
                    description="Search law",
                    parameters={"type": "object", "properties": {"query": {"type": "string"}}},
                )
            ]

            resp = await adapter.complete(
                provider, messages, tools, json_mode=False, timeout_s=60.0
            )

            assert resp.tool_calls is not None
            assert len(resp.tool_calls) == 1
            assert resp.tool_calls[0].id == "call_123"
            assert resp.tool_calls[0].name == "search_law"
            assert resp.tool_calls[0].arguments == '{"query": "test", "k": 5}'
            assert resp.tokens_in == 100
            assert resp.tokens_out == 50
            assert resp.provider == "test_provider"
            assert resp.model == "test-model"

    @pytest.mark.asyncio
    async def test_complete_with_content(self):
        """Adapter should parse content from response."""
        provider = make_provider_config()

        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[0].message.content = "Hello, world!"
            mock_response.choices[0].message.tool_calls = None
            mock_response.usage = MagicMock(prompt_tokens=10, completion_tokens=20)
            mock_response.model = "test-model"

            mock_client.chat.completions.create.return_value = mock_response

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]

            resp = await adapter.complete(provider, messages, None, json_mode=False, timeout_s=60.0)

            assert resp.content == "Hello, world!"
            assert resp.tool_calls == []
            assert resp.tokens_in == 10
            assert resp.tokens_out == 20

    @pytest.mark.asyncio
    async def test_complete_json_mode(self):
        """Adapter should use response_format for json_mode."""
        provider = make_provider_config()

        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[0].message.content = '{"result": "ok"}'
            mock_response.choices[0].message.tool_calls = None
            mock_response.usage = MagicMock(prompt_tokens=15, completion_tokens=25)
            mock_response.model = "test-model"

            mock_client.chat.completions.create.return_value = mock_response

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]

            resp = await adapter.complete(provider, messages, None, json_mode=True, timeout_s=60.0)

            # Verify the call was made with response_format
            call_args = mock_client.chat.completions.create.call_args
            assert call_args is not None
            kwargs = call_args.kwargs
            assert kwargs.get("response_format") == {"type": "json_object"}

            assert resp.content == '{"result": "ok"}'

    @pytest.mark.asyncio
    async def test_complete_429_raises_provider_error_retryable(self):
        """429 error should raise ProviderError with retryable=True."""
        provider = make_provider_config()

        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            # Simulate RateLimitError
            mock_client.chat.completions.create.side_effect = openai.RateLimitError(
                "Rate limited",
                response=MagicMock(status_code=429),
                body={},
            )

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]

            with pytest.raises(ProviderError) as exc_info:
                await adapter.complete(provider, messages, None, json_mode=False, timeout_s=60.0)

            assert exc_info.value.status == 429
            assert exc_info.value.retryable is True

    @pytest.mark.asyncio
    async def test_complete_500_raises_provider_error_retryable(self):
        """5xx error should raise ProviderError with retryable=True."""
        provider = make_provider_config()

        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            # Simulate APIStatusError with 500
            mock_client.chat.completions.create.side_effect = openai.APIStatusError(
                "Server error",
                response=MagicMock(status_code=500),
                body={},
            )

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]

            with pytest.raises(ProviderError) as exc_info:
                await adapter.complete(provider, messages, None, json_mode=False, timeout_s=60.0)

            assert exc_info.value.status == 500
            assert exc_info.value.retryable is True

    @pytest.mark.asyncio
    async def test_complete_400_raises_provider_error_not_retryable(self):
        """4xx error (non-429) should raise ProviderError with retryable=False."""
        provider = make_provider_config()

        with patch("src.llm.adapters.openai_compat.AsyncOpenAI") as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value = mock_client

            # Simulate APIStatusError with 400
            mock_client.chat.completions.create.side_effect = openai.APIStatusError(
                "Bad request",
                response=MagicMock(status_code=400),
                body={},
            )

            adapter = OpenAICompatAdapter()

            messages = [Message(role="user", content="test")]

            with pytest.raises(ProviderError) as exc_info:
                await adapter.complete(provider, messages, None, json_mode=False, timeout_s=60.0)

            assert exc_info.value.status == 400
            assert exc_info.value.retryable is False


class TestOpenAICompatAdapterWithMockTransport:
    """Tests using httpx.MockTransport via custom http_client."""

    @pytest.fixture(autouse=True)
    def set_env(self):
        """Set TEST_KEY environment variable for tests."""
        os.environ["TEST_KEY"] = "test-key"
        yield
        os.environ.pop("TEST_KEY", None)

    @pytest.mark.asyncio
    async def test_complete_with_mock_transport_tool_calls(self):
        """Test with actual httpx.MockTransport to verify tool call parsing."""
        import json

        import httpx

        # Mock response matching OpenAI Chat Completions format
        mock_response_data = {
            "id": "chatcmpl-123",
            "object": "chat.completion",
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_abc",
                                "type": "function",
                                "function": {
                                    "name": "search_law",
                                    "arguments": json.dumps({"query": "test query", "k": 3}),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 30},
        }

        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json=mock_response_data)
        )

        provider = make_provider_config()
        # Use custom http_client with mock transport
        http_client = httpx.AsyncClient(transport=transport, base_url=provider.base_url)
        adapter = OpenAICompatAdapter(http_client=http_client)

        messages = [Message(role="user", content="test")]
        tools = [
            ToolDef(
                name="search_law",
                description="Search law",
                parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            )
        ]

        resp = await adapter.complete(provider, messages, tools, json_mode=False, timeout_s=60.0)

        assert resp.tool_calls is not None
        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0].name == "search_law"
        assert resp.tool_calls[0].arguments == '{"query": "test query", "k": 3}'
        assert resp.tokens_in == 50
        assert resp.tokens_out == 30
        assert resp.provider == "test_provider"
        assert resp.model == "test-model"

        await adapter.aclose()

    @pytest.mark.asyncio
    async def test_complete_429_with_mock_transport(self):
        """Test 429 handling with MockTransport."""
        import httpx

        transport = httpx.MockTransport(
            lambda request: httpx.Response(429, json={"error": "Rate limited"})
        )

        provider = make_provider_config()
        http_client = httpx.AsyncClient(transport=transport, base_url=provider.base_url)
        adapter = OpenAICompatAdapter(http_client=http_client)

        messages = [Message(role="user", content="test")]

        with pytest.raises(ProviderError) as exc_info:
            await adapter.complete(provider, messages, None, json_mode=False, timeout_s=60.0)

        assert exc_info.value.status == 429
        assert exc_info.value.retryable is True

        await adapter.aclose()
