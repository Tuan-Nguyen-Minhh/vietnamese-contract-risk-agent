"""LLM Client with provider fallback, rate limiting, and structured output."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from pydantic import BaseModel

from src.agent.budget import Budget, BudgetExhausted
from src.agent.trace import TraceSink
from src.domain.types import ContentOrigin
from src.llm.adapters.base import ChatAdapter, ProviderError
from src.llm.config import LLMConfig
from src.llm.ratelimit import InMemoryUsageStore, RateLimited, RateLimiter, UsageStore
from src.llm.routing import candidates
from src.llm.types import LLMResponse, Message, ToolDef


class LLMUnavailable(Exception):
    """Raised when all providers for a purpose are unavailable."""

    pass


class LLMBadOutput(Exception):
    """Raised when LLM output fails validation after retry."""

    pass


class LLMLike(Protocol):
    """Protocol for LLM-like callable (real client or fake)."""

    async def call(
        self,
        purpose: str,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        response_model: type[BaseModel] | None = None,
        content_origin: ContentOrigin = "upload",
        prompt_versions: dict[str, int] | None = None,
        *,
        exclude_families: frozenset[str] = frozenset(),
    ) -> LLMResponse:
        ...


class LLMClient:
    """LLM client with provider routing, fallback, rate limiting, and JSON validation."""

    def __init__(
        self,
        cfg: LLMConfig,
        adapters: dict[str, ChatAdapter],
        budget: Budget,
        trace: TraceSink,
        usage: UsageStore | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cfg = cfg
        self.adapters = adapters
        self.budget = budget
        self.trace = trace
        self.usage = usage or InMemoryUsageStore()
        self.sleep = sleep
        self.clock = clock

        # Create rate limiters for each provider
        self._limiters: dict[str, RateLimiter] = {}
        for provider in cfg.providers:
            self._limiters[provider.name] = RateLimiter(
                provider=provider.name,
                rpm=provider.rpm,
                rpd=provider.rpd,
                store=self.usage,
                clock=self.clock,
                sleep=self.sleep,
            )

    async def capacity(self, purposes: list[str], content_origin: ContentOrigin) -> int:
        """Calculate total remaining daily capacity across unique providers in routes."""
        # Collect unique providers across all purposes
        unique_providers: set[str] = set()
        for purpose in purposes:
            cands = candidates(
                self.cfg,
                purpose,
                need_tools=False,
                need_json=False,
                origin=content_origin,
            )
            unique_providers.update(p.name for p in cands)

        # Sum remaining_today for each unique provider
        total = 0
        for provider_name in unique_providers:
            limiter = self._limiters.get(provider_name)
            if limiter:
                total += await limiter.remaining_today()
        return total

    async def call(
        self,
        purpose: str,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        response_model: type[BaseModel] | None = None,
        content_origin: ContentOrigin = "upload",
        prompt_versions: dict[str, int] | None = None,
        *,
        exclude_families: frozenset[str] = frozenset(),
    ) -> LLMResponse:
        """Call LLM with provider fallback and JSON validation retry."""
        # Get candidate providers
        need_tools = tools is not None and len(tools) > 0
        need_json = response_model is not None
        cands = candidates(
            self.cfg,
            purpose,
            need_tools=need_tools,
            need_json=need_json,
            origin=content_origin,
            exclude_families=exclude_families,
        )

        if not cands:
            raise LLMUnavailable(
                f"No available providers for purpose '{purpose}' with origin '{content_origin}'"
            )

        fallback_from: str | None = None
        retries = 0
        charged = False
        repaired = False

        for provider in cands:
            adapter = self.adapters.get(provider.name)
            if not adapter:
                raise ProviderError(
                    status=None,
                    retryable=False,
                    message=f"No adapter for provider {provider.name}",
                )

            limiter = self._limiters.get(provider.name)
            if not limiter:
                raise ProviderError(
                    status=None,
                    retryable=False,
                    message=f"No rate limiter for provider {provider.name}",
                )

            # Try this provider with up to 3 attempts
            for attempt in range(3):
                try:
                    # Acquire rate limit slot
                    await limiter.acquire()

                    # Charge budget for LLM call exactly once before first real adapter call
                    if not charged:
                        self.budget.charge_llm()
                        charged = True

                    # Make the call
                    start_time = self.clock()
                    response = await adapter.complete(
                        provider=provider,
                        messages=messages,
                        tools=tools,
                        json_mode=need_json,
                        timeout_s=self.budget.cfg.llm_call_timeout_s,
                    )
                    latency_ms = int((self.clock() - start_time) * 1000)
                    response.latency_ms = latency_ms

                    # Validate JSON if response_model provided
                    if response_model is not None:
                        try:
                            parsed = response_model.model_validate_json(response.content or "")
                            response.parsed = parsed
                        except Exception as e:
                            # JSON validation failed - retry once with error message
                            if not repaired:
                                # Add error message and retry (doesn't count as provider retry)
                                error_msg = f"JSON không hợp lệ: {e}. Trả lại đúng schema."
                                new_messages = messages + [
                                    Message(role="assistant", content=response.content or ""),
                                    Message(role="user", content=error_msg),
                                ]
                                messages = new_messages
                                repaired = True
                                continue
                            else:
                                # Already repaired once - raise
                                raise LLMBadOutput("JSON validation failed after retry") from e

                    # Success - record trace
                    cost_usd = (
                        response.tokens_in * provider.price_in_per_mtok / 1e6
                        + response.tokens_out * provider.price_out_per_mtok / 1e6
                    )
                    self.trace.record(
                        "llm_call",
                        purpose=purpose,
                        provider=provider.name,
                        model=provider.model,
                        tokens_in=response.tokens_in,
                        tokens_out=response.tokens_out,
                        latency_ms=latency_ms,
                        ok=True,
                        fallback_from=fallback_from,
                        retries=retries,
                        prompt_versions=prompt_versions or {},
                        cost_usd=cost_usd,
                    )
                    # Nội dung chỉ ghi khi sink thực sự muốn nhận (eval trên hợp đồng mẫu).
                    if getattr(self.trace, "wants_content", False):
                        self.trace.record_content(
                            "llm_io",
                            purpose=purpose,
                            provider=provider.name,
                            model=provider.model,
                            messages=[m.model_dump(mode="json") for m in messages],
                            output=response.content,
                            tool_calls=[
                                tc.model_dump(mode="json") for tc in response.tool_calls or []
                            ],
                        )
                    return response

                except LLMBadOutput:
                    # JSON validation failed after retry - re-raise immediately, don't fallback
                    raise

                except ProviderError as e:
                    retries += 1

                    # Record failed attempt
                    self.trace.record(
                        "llm_call",
                        purpose=purpose,
                        provider=provider.name,
                        model=provider.model,
                        tokens_in=0,
                        tokens_out=0,
                        latency_ms=0,
                        ok=False,
                        fallback_from=fallback_from,
                        retries=retries,
                        prompt_versions=prompt_versions or {},
                        error_type=type(e).__name__,
                        status=e.status,
                    )

                    if not e.retryable:
                        # Non-retryable error - break to next provider immediately
                        break

                    # Retryable error - wait with backoff and retry
                    if attempt < 2:  # Max 3 attempts (0, 1, 2)
                        wait_time = 0.5 if attempt == 0 else 1.0
                        await self.sleep(wait_time)
                        continue
                    # Max retries reached for this provider
                    break

                except RateLimited as e:
                    # RPD exhausted - switch to next provider immediately
                    self.trace.record(
                        "llm_call",
                        purpose=purpose,
                        provider=provider.name,
                        model=provider.model,
                        tokens_in=0,
                        tokens_out=0,
                        latency_ms=0,
                        ok=False,
                        fallback_from=fallback_from,
                        retries=retries,
                        prompt_versions=prompt_versions or {},
                        error_type=type(e).__name__,
                    )
                    break

                except BudgetExhausted as e:
                    # Budget exhausted - record and re-raise
                    self.trace.record(
                        "llm_call",
                        purpose=purpose,
                        provider=provider.name,
                        model=provider.model,
                        tokens_in=0,
                        tokens_out=0,
                        latency_ms=0,
                        ok=False,
                        fallback_from=fallback_from,
                        retries=retries,
                        prompt_versions=prompt_versions or {},
                        error_type=type(e).__name__,
                    )
                    raise

                except Exception as e:
                    retries += 1

                    self.trace.record(
                        "llm_call",
                        purpose=purpose,
                        provider=provider.name,
                        model=provider.model,
                        tokens_in=0,
                        tokens_out=0,
                        latency_ms=0,
                        ok=False,
                        fallback_from=fallback_from,
                        retries=retries,
                        prompt_versions=prompt_versions or {},
                        error_type=type(e).__name__,
                    )

                    if attempt < 2:
                        wait_time = 0.5 if attempt == 0 else 1.0
                        await self.sleep(wait_time)
                        continue
                    break

            # Move to next provider
            fallback_from = provider.name
            # Don't reset retries - keep cumulative count for trace
            # Reset repaired flag for new provider (each provider gets one JSON repair attempt)
            repaired = False

        # All providers exhausted
        raise LLMUnavailable(f"All providers failed for purpose '{purpose}'")


__all__ = ["LLMClient", "LLMUnavailable", "LLMBadOutput", "LLMLike"]
