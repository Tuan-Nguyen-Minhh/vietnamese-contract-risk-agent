"""OpenAI-compatible chat completion adapter."""

import os
from typing import Any

import httpx
import openai
from openai import AsyncOpenAI

from src.llm.adapters.base import ProviderError
from src.llm.config import ProviderConfig
from src.llm.types import LLMResponse, Message, ToolCallRequest, ToolDef


class OpenAICompatAdapter:
    """Adapter for OpenAI-compatible Chat Completions API using the openai SDK."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._http_client = http_client
        self._owned_client = http_client is None

    def _create_client(self, provider: ProviderConfig, timeout_s: float) -> AsyncOpenAI:
        """Create an AsyncOpenAI client configured for the provider."""
        api_key = os.environ.get(provider.api_key_env)
        if not api_key:
            raise ProviderError(
                status=None,
                retryable=False,
                message=f"API key not found in environment: {provider.api_key_env}",
            )

        return AsyncOpenAI(
            base_url=provider.base_url,
            api_key=api_key,
            http_client=self._http_client,  # type: ignore[arg-type]
            timeout=timeout_s,
            max_retries=0,  # LLMClient handles retries; avoid double retries
        )

    async def complete(
        self,
        provider: ProviderConfig,
        messages: list[Message],
        tools: list[ToolDef] | None,
        json_mode: bool,
        timeout_s: float,
    ) -> LLMResponse:
        """Call the OpenAI-compatible chat completions endpoint."""
        client = self._create_client(provider, timeout_s)

        try:
            # Convert messages to OpenAI format
            openai_messages = []
            for msg in messages:
                openai_msg: dict[str, Any] = {"role": msg.role}
                if msg.content is not None:
                    openai_msg["content"] = msg.content
                if msg.tool_calls:
                    openai_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": tc.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                if msg.tool_call_id:
                    openai_msg["tool_call_id"] = msg.tool_call_id
                openai_messages.append(openai_msg)

            # Build request
            request_data: dict[str, Any] = {
                "model": provider.model,
                "messages": openai_messages,
            }

            if tools:
                request_data["tools"] = [
                    {
                        "type": "function",
                        "function": {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters,
                        },
                    }
                    for t in tools
                ]

            if json_mode:
                request_data["response_format"] = {"type": "json_object"}

            # Make request
            response = await client.chat.completions.create(
                **request_data,
                timeout=timeout_s,
            )

            # Parse response
            choice = response.choices[0]
            message = choice.message

            content = message.content
            tool_calls = []

            if message.tool_calls:
                for tc in message.tool_calls:
                    tool_calls.append(
                        ToolCallRequest(
                            id=tc.id,
                            name=tc.function.name,
                            arguments=tc.function.arguments,
                        )
                    )

            usage = response.usage
            tokens_in = usage.prompt_tokens if usage else 0
            tokens_out = usage.completion_tokens if usage else 0

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                provider=provider.name,
                model=response.model,
                latency_ms=0,  # Will be set by caller
            )

        except openai.RateLimitError as e:
            raise ProviderError(
                status=429,
                retryable=True,
                message=f"Rate limited: {e}",
            ) from e
        except openai.APIStatusError as e:
            retryable = e.status_code == 429 or e.status_code >= 500
            raise ProviderError(
                status=e.status_code,
                retryable=retryable,
                message=f"HTTP {e.status_code}: {e.message}",
            ) from e
        except openai.APIConnectionError as e:
            raise ProviderError(
                status=None,
                retryable=True,
                message=f"Connection error: {e}",
            ) from e
        except Exception as e:
            raise ProviderError(
                status=None,
                retryable=False,
                message=f"Unexpected error: {e}",
            ) from e
        finally:
            if self._owned_client:
                await client.close()

    async def aclose(self) -> None:
        """Close the underlying HTTP client if we own it."""
        # The openai SDK manages its own client lifecycle
        pass


# Re-export for convenience
__all__ = ["OpenAICompatAdapter", "ProviderError"]
