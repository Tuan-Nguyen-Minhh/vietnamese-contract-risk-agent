"""Tests for LLMClient."""

import pytest

from src.agent.budget import Budget, BudgetConfig
from src.agent.trace import MemoryTraceSink
from src.llm.client import LLMBadOutput, LLMClient, LLMUnavailable
from src.llm.config import LLMConfig, ProviderConfig
from src.llm.ratelimit import InMemoryUsageStore
from src.llm.types import LLMResponse, Message


class FakeClock:
    """Stateful fake clock; ``sleep`` advances the simulated time."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


class MockAdapter:
    """Mock adapter for testing LLMClient."""

    def __init__(self, responses: list[LLMResponse | Exception], provider_name: str):
        self.responses = responses
        self.provider_name = provider_name
        self.call_count = 0

    async def complete(self, provider, messages, tools, json_mode, timeout_s):
        if self.call_count >= len(self.responses):
            raise IndexError("No more responses")
        resp = self.responses[self.call_count]
        self.call_count += 1
        if isinstance(resp, Exception):
            raise resp
        return resp


def make_test_config() -> LLMConfig:
    return LLMConfig(
        providers=[
            ProviderConfig(
                name="provider_a",
                base_url="https://api.a.com/v1",
                model="model-a",
                api_key_env="PROVIDER_A_KEY",
                supports_tools=True,
                supports_json=True,
                rpm=30,
                rpd=1000,
                trains_on_data=True,
                price_in_per_mtok=0.0,
                price_out_per_mtok=0.0,
                family="fam_a",
            ),
            ProviderConfig(
                name="provider_b",
                base_url="https://api.b.com/v1",
                model="model-b",
                api_key_env="PROVIDER_B_KEY",
                supports_tools=True,
                supports_json=True,
                rpm=20,
                rpd=500,
                trains_on_data=False,
                price_in_per_mtok=0.0,
                price_out_per_mtok=0.0,
                family="fam_b",
            ),
        ],
        routes={
            "b1.metadata": ["provider_a", "provider_b"],
            "b3.loop": ["provider_b", "provider_a"],
        },
        allow_training_providers_for_upload=False,
    )


def make_budget(clock: FakeClock | None = None) -> Budget:
    cfg = BudgetConfig(max_llm_calls_per_run=40, llm_call_timeout_s=60.0)
    return Budget(cfg, clock=clock if clock else (lambda: 0.0))


def make_trace() -> MemoryTraceSink:
    return MemoryTraceSink()


def make_usage_store() -> InMemoryUsageStore:
    return InMemoryUsageStore()


def make_client(
    adapters: dict,
    clock: FakeClock | None = None,
    budget: Budget | None = None,
    trace: MemoryTraceSink | None = None,
    usage: InMemoryUsageStore | None = None,
) -> LLMClient:
    """Create LLMClient with fake sleep for fast tests."""
    return LLMClient(
        cfg=make_test_config(),
        adapters=adapters,
        budget=budget or make_budget(clock),
        trace=trace or make_trace(),
        usage=usage or make_usage_store(),
        sleep=clock.sleep if clock else None,
        clock=clock if clock else (lambda: 0.0),
    )


class TestLLMClient:
    """Tests for LLMClient."""

    @pytest.mark.asyncio
    async def test_fallback_on_429_three_times_then_switch_provider(self):
        """Provider A returns 429 three times, then client should try provider B."""
        from src.llm.adapters.base import ProviderError

        clock = FakeClock(now=0.0)

        # Provider A: 3 retryable errors, then success
        adapter_a_responses = [
            ProviderError(status=429, retryable=True, message="Rate limited"),
            ProviderError(status=429, retryable=True, message="Rate limited"),
            ProviderError(status=429, retryable=True, message="Rate limited"),
            LLMResponse(
                content="success from A",
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="provider_a",
                model="model-a",
                latency_ms=100,
            ),
        ]
        # Provider B: success on first try
        adapter_b_responses = [
            LLMResponse(
                content="success from B",
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="provider_b",
                model="model-b",
                latency_ms=100,
            ),
        ]

        adapters = {
            "provider_a": MockAdapter(adapter_a_responses, "provider_a"),
            "provider_b": MockAdapter(adapter_b_responses, "provider_b"),
        }

        client = make_client(adapters, clock=clock)

        messages = [Message(role="user", content="test")]
        resp = await client.call("b1.metadata", messages, content_origin="sample")

        # Should have succeeded with provider_b after A failed 3 times
        assert resp.content == "success from B"
        assert resp.provider == "provider_b"

        # Trace should have fallback_from
        llm_call_records = [r for r in client.trace.records if r["kind"] == "llm_call"]
        assert len(llm_call_records) >= 1
        # Last successful call should have fallback_from = "provider_a"
        last_call = llm_call_records[-1]
        assert last_call.get("fallback_from") == "provider_a"
        assert last_call.get("retries") == 3

    @pytest.mark.asyncio
    async def test_all_providers_fail_raises_llm_unavailable(self):
        """When all providers fail, should raise LLMUnavailable."""
        from src.llm.adapters.base import ProviderError

        clock = FakeClock(now=0.0)

        adapters = {
            "provider_a": MockAdapter(
                [ProviderError(status=429, retryable=True, message="Rate limited")], "provider_a"
            ),
            "provider_b": MockAdapter(
                [ProviderError(status=500, retryable=True, message="Server error")], "provider_b"
            ),
        }

        client = make_client(adapters, clock=clock)

        messages = [Message(role="user", content="test")]

        with pytest.raises(LLMUnavailable):
            await client.call("b1.metadata", messages, content_origin="sample")

    @pytest.mark.asyncio
    async def test_json_invalid_then_valid_returns_parsed_single_budget_charge(self):
        """JSON parse fails first, then succeeds on retry - should charge budget only once."""
        from pydantic import BaseModel

        class TestModel(BaseModel):
            value: str

        clock = FakeClock(now=0.0)

        # First response: invalid JSON, second: valid JSON
        adapters = {
            "provider_a": MockAdapter([
                LLMResponse(
                    content="not valid json",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                ),
                LLMResponse(
                    content='{"value": "valid"}',
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                ),
            ], "provider_a"),
        }

        budget = make_budget(clock)
        trace = make_trace()
        client = make_client(adapters, clock=clock, budget=budget, trace=trace)

        messages = [Message(role="user", content="test")]
        resp = await client.call(
            "b1.metadata", messages, response_model=TestModel, content_origin="sample"
        )

        assert resp.parsed is not None
        assert resp.parsed.value == "valid"
        # Budget should be charged only once despite two calls
        assert budget.llm_calls == 1

    @pytest.mark.asyncio
    async def test_origin_upload_excludes_trains_on_data_provider(self):
        """content_origin=upload should never call provider with trains_on_data=True."""

        clock = FakeClock(now=0.0)

        # Provider A has trains_on_data=True, should be skipped for upload
        # Provider B should be used instead
        adapters = {
            "provider_a": MockAdapter([], "provider_a"),  # Should never be called
            "provider_b": MockAdapter([
                LLMResponse(
                    content="success from B",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_b",
                    model="model-b",
                    latency_ms=100,
                ),
            ], "provider_b"),
        }

        client = make_client(adapters, clock=clock)

        messages = [Message(role="user", content="test")]
        resp = await client.call("b1.metadata", messages, content_origin="upload")

        assert resp.provider == "provider_b"
        # provider_a should never have been called
        assert adapters["provider_a"].call_count == 0

    @pytest.mark.asyncio
    async def test_capacity_calculates_remaining_today(self):
        """capacity() should sum remaining_today across unique providers in routes."""

        # Use real RateLimiter with InMemoryUsageStore for capacity test
        usage = InMemoryUsageStore()

        def clock() -> float:
            return 0.0  # Day window start

        # Manually set up some usage
        await usage.incr("provider_a", "day", 0)  # provider_a used 1
        await usage.incr("provider_a", "day", 0)  # provider_a used 2
        await usage.incr("provider_b", "day", 0)  # provider_b used 1

        # provider_a: rpd=1000, used=2 -> remaining=998
        # provider_b: rpd=500, used=1 -> remaining=499
        # Total = 1497

        cfg = LLMConfig(
            providers=[
                ProviderConfig(
                    name="provider_a",
                    base_url="https://a.com",
                    model="a",
                    api_key_env="A",
                    supports_tools=True,
                    supports_json=True,
                    rpm=30,
                    rpd=1000,
                    trains_on_data=False,
                    family="fam_a",
                ),
                ProviderConfig(
                    name="provider_b",
                    base_url="https://b.com",
                    model="b",
                    api_key_env="B",
                    supports_tools=True,
                    supports_json=True,
                    rpm=20,
                    rpd=500,
                    trains_on_data=False,
                    family="fam_b",
                ),
            ],
            routes={
                "b1.metadata": ["provider_a", "provider_b"],
                "b3.loop": ["provider_b", "provider_a"],
            },
            allow_training_providers_for_upload=False,
        )

        # Create dummy adapters
        adapters = {
            "provider_a": MockAdapter([], "provider_a"),
            "provider_b": MockAdapter([], "provider_b"),
        }

        budget = make_budget()
        trace = make_trace()

        client = LLMClient(
            cfg=cfg,
            adapters=adapters,
            budget=budget,
            trace=trace,
            usage=usage,
            clock=clock,
        )

        # capacity should sum remaining for unique providers across both purposes
        # provider_a appears in both, provider_b appears in both
        # Should count each provider once: 998 + 499 = 1497
        cap = await client.capacity(["b1.metadata", "b3.loop"], "sample")
        assert cap == 1497

    @pytest.mark.asyncio
    async def test_non_retryable_error_switches_provider_immediately(self):
        """Non-retryable error (4xx) should switch provider immediately without retries."""
        from src.llm.adapters.base import ProviderError

        clock = FakeClock(now=0.0)

        adapters = {
            "provider_a": MockAdapter([
                ProviderError(status=400, retryable=False, message="Bad request"),
            ], "provider_a"),
            "provider_b": MockAdapter([
                LLMResponse(
                    content="success from B",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_b",
                    model="model-b",
                    latency_ms=100,
                ),
            ], "provider_b"),
        }

        client = make_client(adapters, clock=clock)

        messages = [Message(role="user", content="test")]
        resp = await client.call("b1.metadata", messages, content_origin="sample")

        assert resp.provider == "provider_b"
        # provider_a called once, no retries
        assert adapters["provider_a"].call_count == 1

    @pytest.mark.asyncio
    async def test_trace_records_llm_call_details(self):
        """Trace should record llm_call with all required fields."""
        clock = FakeClock(now=0.0)

        adapters = {
            "provider_a": MockAdapter([
                LLMResponse(
                    content="success",
                    tool_calls=[],
                    tokens_in=50,
                    tokens_out=30,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=150,
                ),
            ], "provider_a"),
        }

        client = make_client(adapters, clock=clock)

        messages = [Message(role="user", content="test")]
        await client.call("b1.metadata", messages, content_origin="sample")

        llm_records = [r for r in client.trace.records if r["kind"] == "llm_call"]
        assert len(llm_records) == 1
        record = llm_records[0]
        assert record["purpose"] == "b1.metadata"
        assert record["provider"] == "provider_a"
        assert record["model"] == "model-a"
        assert record["tokens_in"] == 50
        assert record["tokens_out"] == 30
        assert record["latency_ms"] >= 0  # Measured latency
        assert record["ok"] is True
        assert "prompt_versions" in record

    @pytest.mark.asyncio
    async def test_budget_charged_once_when_first_provider_rate_limited(self):
        """Budget charged once even when first provider raises RateLimited at acquire."""
        from src.llm.ratelimit import RateLimited

        clock = FakeClock(now=0.0)

        # Provider A: raises RateLimited at acquire (before any charge)
        # Provider B: succeeds
        adapters = {
            "provider_a": MockAdapter([RateLimited("Daily rate limit exceeded")], "provider_a"),
            "provider_b": MockAdapter([
                LLMResponse(
                    content="success from B",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_b",
                    model="model-b",
                    latency_ms=100,
                ),
            ], "provider_b"),
        }

        budget = make_budget(clock)
        trace = make_trace()
        client = make_client(adapters, clock=clock, budget=budget, trace=trace)

        messages = [Message(role="user", content="test")]
        resp = await client.call("b1.metadata", messages, content_origin="sample")

        assert resp.provider == "provider_b"
        assert budget.llm_calls == 1

    @pytest.mark.asyncio
    async def test_json_repair_after_retryable_error(self):
        """JSON repair should work even after a retryable error (429) on first attempt."""
        from pydantic import BaseModel

        from src.llm.adapters.base import ProviderError

        clock = FakeClock(now=0.0)

        class TestModel(BaseModel):
            value: str

        # Provider A: 429 on first attempt, then invalid JSON, then valid JSON
        adapters = {
            "provider_a": MockAdapter([
                ProviderError(status=429, retryable=True, message="Rate limited"),
                LLMResponse(
                    content="not valid json",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                ),
                LLMResponse(
                    content='{"value": "valid"}',
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                ),
            ], "provider_a"),
        }

        budget = make_budget(clock)
        trace = make_trace()
        client = make_client(adapters, clock=clock, budget=budget, trace=trace)

        messages = [Message(role="user", content="test")]
        resp = await client.call(
            "b1.metadata", messages, response_model=TestModel, content_origin="sample"
        )

        assert resp.parsed is not None
        assert resp.parsed.value == "valid"
        # Budget charged once
        assert budget.llm_calls == 1
        # Should have 3 calls to provider_a (429, invalid JSON, valid JSON)
        assert adapters["provider_a"].call_count == 3

    @pytest.mark.asyncio
    async def test_trace_no_contract_content_in_error(self):
        """Trace should not contain contract content in error fields."""
        from src.llm.adapters.base import ProviderError

        clock = FakeClock(now=0.0)

        # Provider error message contains contract-like content
        adapters = {
            "provider_a": MockAdapter([
                ProviderError(
                    status=500,
                    retryable=True,
                    message="Error processing 'Bên A thanh toán 100 triệu' for clause 5",
                ),
                LLMResponse(
                    content="success",
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=20,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                ),
            ], "provider_a"),
        }

        trace = make_trace()
        client = make_client(adapters, clock=clock, trace=trace)

        messages = [Message(role="user", content="test")]
        await client.call("b1.metadata", messages, content_origin="sample")

        # Check trace records don't contain the contract content
        llm_records = [r for r in trace.records if r["kind"] == "llm_call"]
        # First record should be the failed attempt
        failed_record = llm_records[0]
        # error field should not exist, should use error_type/status
        assert "error" not in failed_record, f"Trace should not have 'error' field: {failed_record}"
        assert "error_type" in failed_record, f"Trace should have 'error_type': {failed_record}"
        assert "status" in failed_record, f"Trace should have 'status': {failed_record}"
        # Check no contract content leaked
        record_str = str(failed_record)
        assert "Bên A" not in record_str, f"Contract content leaked in trace: {record_str}"
        assert "thanh toán" not in record_str, f"Contract content leaked in trace: {record_str}"
        
        # Second record should be the successful attempt
        success_record = llm_records[1]
        assert success_record["ok"] is True
        assert "error" not in success_record
        assert "error_type" not in success_record


class TestLLMClientJSONRetry:
    """Tests for JSON validation retry logic."""

    @pytest.mark.asyncio
    async def test_json_invalid_twice_raises_llm_bad_output(self):
        """Two consecutive JSON validation failures should raise LLMBadOutput."""
        from pydantic import BaseModel

        clock = FakeClock(now=0.0)

        class TestModel(BaseModel):
            value: str

        adapters = {
            "provider_a": MockAdapter(
                [
                    LLMResponse(
                        content="invalid1",
                        tool_calls=[],
                        tokens_in=10,
                        tokens_out=10,
                        provider="provider_a",
                        model="model-a",
                        latency_ms=100,
                    ),
                    LLMResponse(
                        content="invalid2",
                        tool_calls=[],
                        tokens_in=10,
                        tokens_out=10,
                        provider="provider_a",
                        model="model-a",
                        latency_ms=100,
                    ),
                ],
                "provider_a",
            ),
        }

        budget = make_budget(clock)
        trace = make_trace()
        client = make_client(adapters, clock=clock, budget=budget, trace=trace)

        messages = [Message(role="user", content="test")]

        with pytest.raises(LLMBadOutput):
            await client.call(
                "b1.metadata", messages, response_model=TestModel, content_origin="sample"
            )

        # Budget charged once
        assert budget.llm_calls == 1

    @pytest.mark.asyncio
    async def test_json_retry_includes_error_message_in_prompt(self):
        """Retry should include validation error in the user message."""
        from pydantic import BaseModel

        clock = FakeClock(now=0.0)

        class TestModel(BaseModel):
            value: str

        # Capture the messages sent to the adapter
        captured_messages = []

        class CapturingAdapter:
            def __init__(self):
                self.call_count = 0

            async def complete(self, provider, messages, tools, json_mode, timeout_s):
                captured_messages.append(messages)
                self.call_count += 1
                if self.call_count == 1:
                    return LLMResponse(
                        content="invalid",
                        tool_calls=[],
                        tokens_in=10,
                        tokens_out=10,
                        provider="provider_a",
                        model="model-a",
                        latency_ms=100,
                    )
                return LLMResponse(
                    content='{"value": "valid"}',
                    tool_calls=[],
                    tokens_in=10,
                    tokens_out=10,
                    provider="provider_a",
                    model="model-a",
                    latency_ms=100,
                )

        adapters = {"provider_a": CapturingAdapter()}

        budget = make_budget(clock)
        trace = make_trace()
        client = make_client(adapters, clock=clock, budget=budget, trace=trace)

        messages = [Message(role="user", content="original prompt")]
        await client.call(
            "b1.metadata", messages, response_model=TestModel, content_origin="sample"
        )

        # Should have been called twice
        assert len(captured_messages) == 2
        # Second call should have the error message
        second_call_messages = captured_messages[1]
        # Should have user(original), assistant(invalid), user(error) = 3 messages
        assert len(second_call_messages) == 3
        assert second_call_messages[0].role == "user"
        assert second_call_messages[0].content == "original prompt"
        assert second_call_messages[1].role == "assistant"
        assert second_call_messages[1].content == "invalid"
        assert second_call_messages[2].role == "user"
        assert "JSON không hợp lệ" in second_call_messages[2].content


class TestLLMClientTimeout:
    """Tests for timeout handling."""

    @pytest.mark.asyncio
    async def test_timeout_passes_to_adapter(self):
        """llm_call_timeout_s from budget config should be passed to adapter."""
        captured_timeouts = []

        class TimeoutCapturingAdapter:
            async def complete(self, provider, messages, tools, json_mode, timeout_s):
                captured_timeouts.append(timeout_s)
                return LLMResponse(content="ok", tool_calls=[], tokens_in=10, tokens_out=10,
                                   provider="provider_a", model="model-a", latency_ms=100)

        clock = FakeClock(now=0.0)

        adapters = {"provider_a": TimeoutCapturingAdapter()}

        cfg = make_test_config()

        def clock_func() -> float:
            return 0.0

        budget = Budget(
            BudgetConfig(max_llm_calls_per_run=40, llm_call_timeout_s=45.0), clock=clock_func
        )
        trace = make_trace()
        usage = make_usage_store()

        client = LLMClient(
            cfg=cfg,
            adapters=adapters,
            budget=budget,
            trace=trace,
            usage=usage,
            sleep=clock.sleep,
            clock=clock_func,
        )

        messages = [Message(role="user", content="test")]
        await client.call("b1.metadata", messages, content_origin="sample")

        assert len(captured_timeouts) == 1
        assert captured_timeouts[0] == 45.0
