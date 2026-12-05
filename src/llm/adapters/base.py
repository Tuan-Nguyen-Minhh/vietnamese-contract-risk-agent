"""Base adapter protocol and error types for LLM providers."""

from typing import Protocol, runtime_checkable

from src.llm.config import ProviderConfig
from src.llm.types import LLMResponse, Message, ToolDef


class ProviderError(Exception):
    """Error from an LLM provider with retryability info."""

    def __init__(self, status: int | None, retryable: bool, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@runtime_checkable
class ChatAdapter(Protocol):
    """Protocol for LLM chat completion adapters."""

    async def complete(
        self,
        provider: ProviderConfig,
        messages: list[Message],
        tools: list[ToolDef] | None,
        json_mode: bool,
        timeout_s: float,
    ) -> LLMResponse:
        """Call the provider's chat completion endpoint."""
        ...
