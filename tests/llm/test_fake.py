"""Tests for FakeLLM."""

import pytest
from pydantic import BaseModel

from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse, Message


class SampleModel(BaseModel):
    value: str


@pytest.mark.asyncio
async def test_fake_llm_returns_scripted_responses():
    """FakeLLM should return responses in order for each purpose."""
    responses = {
        "b1.metadata": [
            LLMResponse(
                content='{"contract_type": "mua_ban_hang_hoa"}',
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="fake",
                model="fake-model",
                latency_ms=100,
            ),
            LLMResponse(
                content='{"contract_type": "dich_vu"}',
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="fake",
                model="fake-model",
                latency_ms=100,
            ),
        ]
    }
    fake = FakeLLM(script=responses)

    # First call
    resp1 = await fake.call("b1.metadata", [])
    assert resp1.content == '{"contract_type": "mua_ban_hang_hoa"}'

    # Second call
    resp2 = await fake.call("b1.metadata", [])
    assert resp2.content == '{"contract_type": "dich_vu"}'

    # Third call should raise (no more scripted responses)
    with pytest.raises(IndexError):
        await fake.call("b1.metadata", [])


@pytest.mark.asyncio
async def test_fake_llm_records_calls():
    """FakeLLM should record all calls with purpose and messages."""
    responses = {
        "b1.metadata": [
            LLMResponse(
                content='{"contract_type": "mua_ban_hang_hoa"}',
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="fake",
                model="fake-model",
                latency_ms=100,
            )
        ]
    }
    fake = FakeLLM(script=responses)

    messages = [Message(role="user", content="test")]
    await fake.call("b1.metadata", messages)

    assert len(fake.calls) == 1
    assert fake.calls[0][0] == "b1.metadata"
    assert fake.calls[0][1] == messages


@pytest.mark.asyncio
async def test_fake_llm_with_response_model_parses_json():
    """FakeLLM should populate parsed field when response_model provided."""
    responses = {
        "b1.metadata": [
            LLMResponse(
                content='{"value": "hello"}',
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="fake",
                model="fake-model",
                latency_ms=100,
            )
        ]
    }
    fake = FakeLLM(script=responses)

    resp = await fake.call("b1.metadata", [], response_model=SampleModel)

    assert resp.parsed is not None
    assert isinstance(resp.parsed, SampleModel)
    assert resp.parsed.value == "hello"


@pytest.mark.asyncio
async def test_fake_llm_charges_budget_when_provided():
    """FakeLLM should call budget.charge_llm() when budget is provided."""
    from src.agent.budget import Budget, BudgetConfig

    responses = {
        "b1.metadata": [
            LLMResponse(
                content='{"contract_type": "mua_ban_hang_hoa"}',
                tool_calls=[],
                tokens_in=10,
                tokens_out=20,
                provider="fake",
                model="fake-model",
                latency_ms=100,
            )
        ]
    }
    fake = FakeLLM(script=responses)

    cfg = BudgetConfig(max_llm_calls_per_run=10)
    budget = Budget(cfg, clock=lambda: 0.0)

    await fake.call("b1.metadata", [], budget=budget)

    assert budget.llm_calls == 1


@pytest.mark.asyncio
async def test_fake_llm_json_helper():
    """FakeLLM.json() should create a valid LLMResponse with JSON content."""
    import json

    obj = {"key": "value", "number": 42}
    resp = FakeLLM.json(obj)

    assert isinstance(resp, LLMResponse)
    assert resp.content == json.dumps(obj, ensure_ascii=False)
    assert resp.tool_calls == []
    assert resp.tokens_in == 0
    assert resp.tokens_out == 0
    assert resp.provider == "fake"
    assert resp.model == "fake"


@pytest.mark.asyncio
async def test_fake_llm_tool_helper():
    """FakeLLM.tool() should create a valid LLMResponse with tool_calls."""
    resp = FakeLLM.tool("search_law", query="test", k=5)

    assert isinstance(resp, LLMResponse)
    assert resp.content is None
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "search_law"
    import json
    assert json.loads(resp.tool_calls[0].arguments) == {"query": "test", "k": 5}
    assert resp.provider == "fake"
    assert resp.model == "fake"


@pytest.mark.asyncio
async def test_fake_llm_callable_response():
    """FakeLLM should support callable responses that receive messages."""
    def dynamic_response(messages: list[Message]) -> LLMResponse:
        return LLMResponse(
            content=f"Received {len(messages)} messages",
            tool_calls=[],
            tokens_in=5,
            tokens_out=10,
            provider="fake",
            model="fake-model",
            latency_ms=50,
        )

    responses = {"b1.metadata": [dynamic_response]}
    fake = FakeLLM(script=responses)

    messages = [Message(role="user", content="test1"), Message(role="user", content="test2")]
    resp = await fake.call("b1.metadata", messages)

    assert resp.content == "Received 2 messages"


@pytest.mark.asyncio
async def test_fake_llm_exception_in_script():
    """FakeLLM should raise exceptions from script."""
    responses = {"b1.metadata": [ValueError("simulated error")]}
    fake = FakeLLM(script=responses)

    with pytest.raises(ValueError, match="simulated error"):
        await fake.call("b1.metadata", [])


@pytest.mark.asyncio
async def test_fake_llm_different_purposes_independent():
    """Different purposes should have independent response sequences."""
    responses = {
        "b1.metadata": [
            LLMResponse(
                content="meta1",
                tool_calls=[],
                tokens_in=1,
                tokens_out=1,
                provider="f",
                model="m",
                latency_ms=10,
            ),
            LLMResponse(
                content="meta2",
                tool_calls=[],
                tokens_in=1,
                tokens_out=1,
                provider="f",
                model="m",
                latency_ms=10,
            ),
        ],
        "b3.loop": [
            LLMResponse(
                content="loop1",
                tool_calls=[],
                tokens_in=1,
                tokens_out=1,
                provider="f",
                model="m",
                latency_ms=10,
            ),
        ],
    }
    fake = FakeLLM(script=responses)

    # Call b1.metadata twice
    r1 = await fake.call("b1.metadata", [])
    r2 = await fake.call("b1.metadata", [])
    assert r1.content == "meta1"
    assert r2.content == "meta2"

    # Call b3.loop once
    r3 = await fake.call("b3.loop", [])
    assert r3.content == "loop1"

    # Call b3.loop again - should raise
    with pytest.raises(IndexError):
        await fake.call("b3.loop", [])
