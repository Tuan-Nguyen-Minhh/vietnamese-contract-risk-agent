"""Fake LLM for testing - returns scripted responses."""

import json
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from src.agent.budget import Budget
from src.agent.trace import TraceSink
from src.domain.types import ContentOrigin
from src.llm.types import LLMResponse, Message, ToolCallRequest, ToolDef


class FakeLLM:
    """Fake LLM that returns scripted responses for testing."""

    def __init__(
        self,
        script: dict[str, list[LLMResponse | Exception | Callable[[list[Message]], LLMResponse]]],
        trace: TraceSink | None = None,
    ) -> None:
        self._script = script
        self._indices: dict[str, int] = {}
        self.calls: list[tuple[str, list[Message]]] = []
        self.exclude_families_calls: list[frozenset[str]] = []
        # Phản chiếu LLMClient thật: ghi `llm_io` khi trace muốn nhận nội dung.
        self._trace = trace

    async def call(
        self,
        purpose: str,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        response_model: type[BaseModel] | None = None,
        content_origin: ContentOrigin = "upload",
        prompt_versions: dict[str, int] | None = None,
        budget: Budget | None = None,
        *,
        exclude_families: frozenset[str] = frozenset(),
    ) -> LLMResponse:
        """Return next scripted response for the given purpose."""
        self.exclude_families_calls.append(frozenset(exclude_families))
        if purpose not in self._script:
            raise IndexError(f"No script for purpose: {purpose}")

        responses = self._script[purpose]
        idx = self._indices.get(purpose, 0)

        if idx >= len(responses):
            raise IndexError(f"Exhausted scripted responses for purpose: {purpose}")

        resp_or_exc = responses[idx]
        self._indices[purpose] = idx + 1
        self.calls.append((purpose, messages))

        if budget is not None:
            budget.charge_llm()

        if isinstance(resp_or_exc, Exception):
            raise resp_or_exc

        if callable(resp_or_exc):
            resp = resp_or_exc(messages)
        else:
            resp = resp_or_exc

        # Auto-populate parsed if response_model provided
        if response_model is not None and resp.content:
            try:
                resp.parsed = response_model.model_validate_json(resp.content)
            except Exception:
                # Leave parsed as None if parsing fails
                pass

        if self._trace is not None and getattr(self._trace, "wants_content", False):
            self._trace.record_content(
                "llm_io",
                purpose=purpose,
                provider=resp.provider,
                model=resp.model,
                messages=[m.model_dump(mode="json") for m in messages],
                output=resp.content,
                tool_calls=[tc.model_dump(mode="json") for tc in resp.tool_calls or []],
            )

        return resp

    @staticmethod
    def json(obj: Any) -> LLMResponse:
        """Create an LLMResponse with JSON content."""
        return LLMResponse(
            content=json.dumps(obj, ensure_ascii=False),
            tool_calls=[],
            tokens_in=0,
            tokens_out=0,
            provider="fake",
            model="fake",
            latency_ms=0,
        )

    @staticmethod
    def tool(name: str, **args: Any) -> LLMResponse:
        """Create an LLMResponse with a tool call."""
        return LLMResponse(
            content=None,
            tool_calls=[
                ToolCallRequest(
                    id=f"call_{name}",
                    name=name,
                    arguments=json.dumps(args, ensure_ascii=False),
                )
            ],
            tokens_in=0,
            tokens_out=0,
            provider="fake",
            model="fake",
            latency_ms=0,
        )


__all__ = ["FakeLLM"]
