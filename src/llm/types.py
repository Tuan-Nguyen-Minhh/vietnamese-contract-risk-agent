"""LLM-related type definitions."""

from typing import Any, Literal

from pydantic import BaseModel


class ToolCallRequest(BaseModel):
    """A tool call request from the LLM."""

    id: str
    name: str
    arguments: str


class Message(BaseModel):
    """A message in the chat conversation."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCallRequest] | None = None
    tool_call_id: str | None = None


class ToolDef(BaseModel):
    """A tool definition for the LLM."""

    name: str
    description: str
    parameters: dict[str, Any]


class LLMResponse(BaseModel):
    """Response from an LLM call."""

    content: str | None
    tool_calls: list[ToolCallRequest]
    tokens_in: int
    tokens_out: int
    provider: str
    model: str
    latency_ms: int
    parsed: BaseModel | None = None
