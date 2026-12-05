"""Tests cho vòng lặp tool use `run_tool_loop` (plan agent Task 12). Không gọi mạng."""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel

from src.agent.budget import Budget, BudgetConfig, BudgetExhausted
from src.agent.events import Emitter, ListSink
from src.agent.loop import run_tool_loop
from src.agent.trace import MemoryTraceSink
from src.llm.client import LLMBadOutput, LLMUnavailable
from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse, Message, ToolCallRequest, ToolDef
from src.prompts.loader import RenderedPrompt
from src.tools.registry import ToolContext, ToolRunner, ToolSpec

PURPOSE = "b3.loop"
SYSTEM = RenderedPrompt(text="Bạn là trợ lý rà soát hợp đồng.", versions={"base": 1, "b3_loop": 1})
USER = "Kiểm tra điều khoản sau."
STEP = "B3"
ORIGIN = "sample"
ALLOWED = frozenset({"echo"})


class LoopOut(BaseModel):
    ok: bool


class EchoIn(BaseModel):
    text: str


class EchoOut(BaseModel):
    echoed: str


async def _echo_fn(ctx: ToolContext, inp: BaseModel) -> BaseModel:
    assert isinstance(inp, EchoIn)
    return EchoOut(echoed=inp.text)


ECHO_SPEC = ToolSpec(
    name="echo",
    description="Trả lại nguyên văn.",
    input_model=EchoIn,
    llm_input_model=None,
    output_model=EchoOut,
    fn=_echo_fn,
    llm_callable=True,
    summarize_args=lambda inp, ctx, by: "echo",
    summarize_result=lambda out: "echoed",
)


def make_runner() -> ToolRunner:
    budget = Budget(BudgetConfig(), clock=time.monotonic)
    ctx = ToolContext(
        signed_date=None,
        contract_text="",
        clauses=[],
        topics={},
        metadata=None,
        provenance={},
    )
    return ToolRunner(
        specs=[ECHO_SPEC],
        ctx=ctx,
        emitter=Emitter("run-test", ListSink()),
        budget=budget,
        trace=MemoryTraceSink(),
    )


def run(llm: Any, *, cfg: BudgetConfig | None = None, allowed: frozenset[str] = ALLOWED) -> Any:
    return run_tool_loop(
        llm=llm,
        purpose=PURPOSE,
        system=SYSTEM,
        user=USER,
        runner=make_runner(),
        step=STEP,
        allowed=allowed,
        result_model=LoopOut,
        cfg=cfg or BudgetConfig(),
        origin=ORIGIN,
    )


def raw_response(
    content: str | None, tool_calls: list[ToolCallRequest] | None = None
) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=tool_calls or [],
        tokens_in=0,
        tokens_out=0,
        provider="fake",
        model="fake",
        latency_ms=0,
    )


async def test_tool_call_then_final_result() -> None:
    llm = FakeLLM(
        {
            PURPOSE: [
                FakeLLM.tool("echo", text="xin chào"),
                FakeLLM.json({"ok": True}),
            ]
        }
    )
    result = await run(llm)

    assert result.stopped == "final"
    assert result.tool_calls == 1
    assert result.result == LoopOut(ok=True)

    # message `tool` thứ hai (lần gọi thứ 2 của LLM) chứa output của tool
    second_call_messages = llm.calls[1][1]
    tool_messages = [m for m in second_call_messages if m.role == "tool"]
    assert len(tool_messages) == 1
    assert json.loads(tool_messages[0].content or "") == {"echoed": "xin chào"}


async def test_tool_not_allowed_returns_error_and_loop_continues() -> None:
    llm = FakeLLM({PURPOSE: [FakeLLM.tool("echo", text="x"), FakeLLM.json({"ok": True})]})
    # allowed rỗng: tool `echo` không được phép ở bước này
    result = await run(llm, allowed=frozenset())

    assert result.stopped == "final"
    second_call_messages = llm.calls[1][1]
    tool_messages = [m for m in second_call_messages if m.role == "tool"]
    assert len(tool_messages) == 1
    assert json.loads(tool_messages[0].content or "") == {
        "error": "Tool không được phép ở bước này"
    }


async def test_unknown_tool_returns_error_and_loop_continues() -> None:
    llm = FakeLLM({PURPOSE: [FakeLLM.tool("khong_ton_tai"), FakeLLM.json({"ok": True})]})
    result = await run(llm)

    assert result.stopped == "final"
    tool_messages = [m for m in llm.calls[1][1] if m.role == "tool"]
    assert json.loads(tool_messages[0].content or "").get("error")


async def test_invalid_json_arguments_returns_error_to_llm() -> None:
    bad_call = raw_response(
        None, [ToolCallRequest(id="c1", name="echo", arguments="{khong phai json")]
    )
    llm = FakeLLM({PURPOSE: [bad_call, FakeLLM.json({"ok": True})]})
    result = await run(llm)

    assert result.stopped == "final"
    tool_messages = [m for m in llm.calls[1][1] if m.role == "tool"]
    assert len(tool_messages) == 1
    payload = json.loads(tool_messages[0].content or "")
    assert "error" in payload
    # không lộ nội dung tham số gốc
    assert "khong phai json" not in (tool_messages[0].content or "")


async def test_max_iterations_makes_final_call_without_tools() -> None:
    def always_tool(messages: list[Message]) -> LLMResponse:
        return FakeLLM.tool("echo", text="x")

    class RecordingLLM:
        def __init__(self, inner: FakeLLM) -> None:
            self.inner = inner
            self.tools_seen: list[list[ToolDef] | None] = []

        async def call(
            self,
            purpose: str,
            messages: list[Message],
            tools: list[ToolDef] | None = None,
            response_model: type[BaseModel] | None = None,
            content_origin: Any = "upload",
            prompt_versions: dict[str, int] | None = None,
        ) -> LLMResponse:
            self.tools_seen.append(tools)
            return await self.inner.call(
                purpose,
                messages,
                tools=tools,
                response_model=response_model,
                content_origin=content_origin,
                prompt_versions=prompt_versions,
            )

    inner = FakeLLM({PURPOSE: [always_tool] * 10})
    llm = RecordingLLM(inner)
    cfg = BudgetConfig(loop_max_iterations=6)
    result = await run(llm, cfg=cfg)

    assert result.stopped == "max_iterations"
    # LLM gọi tool 6 lần trong vòng lặp + 1 lần gọi cuối không kèm tools
    assert len(inner.calls) == 7
    assert llm.tools_seen[-1] is None
    assert len(llm.tools_seen[-1] or []) == 0


async def test_max_tool_calls_makes_final_call() -> None:
    def always_tool(messages: list[Message]) -> LLMResponse:
        return FakeLLM.tool("echo", text="x")

    llm = FakeLLM({PURPOSE: [always_tool] * 10})
    cfg = BudgetConfig(loop_max_tool_calls=2)
    result = await run(llm, cfg=cfg)

    assert result.stopped == "max_tool_calls"
    assert result.tool_calls == 2


async def test_max_tool_calls_rejects_extra_calls_in_same_response() -> None:
    calls_run = 0

    async def counting_fn(ctx: Any, inp: BaseModel) -> BaseModel:
        nonlocal calls_run
        calls_run += 1
        return EchoOut(echoed="x")

    spec = ToolSpec(
        name="echo",
        description="Trả lại nguyên văn.",
        input_model=EchoIn,
        llm_input_model=None,
        output_model=EchoOut,
        fn=counting_fn,
        llm_callable=True,
        summarize_args=lambda inp, ctx, by: "echo",
        summarize_result=lambda out: "echoed",
    )
    runner = ToolRunner(
        specs=[spec],
        ctx=ToolContext(
            signed_date=None,
            contract_text="",
            clauses=[],
            topics={},
            metadata=None,
            provenance={},
        ),
        emitter=Emitter("run-test", ListSink()),
        budget=Budget(BudgetConfig(), clock=time.monotonic),
        trace=MemoryTraceSink(),
    )

    many_calls = [
        ToolCallRequest(id=f"c{i}", name="echo", arguments=json.dumps({"text": "x"}))
        for i in range(12)
    ]
    llm = FakeLLM({PURPOSE: [raw_response(None, many_calls), FakeLLM.json({"ok": True})]})
    result = await run_tool_loop(
        llm=llm,
        purpose=PURPOSE,
        system=SYSTEM,
        user=USER,
        runner=runner,
        step=STEP,
        allowed=ALLOWED,
        result_model=LoopOut,
        cfg=BudgetConfig(loop_max_tool_calls=10),
        origin=ORIGIN,
    )

    assert result.stopped == "max_tool_calls"
    assert result.tool_calls == 10
    assert calls_run == 10  # tool giả chỉ chạy đúng 10 lần, 2 call còn lại không chạy

    # mọi tool_call_id đều có message `tool` trả lời; đủ 12 message, 2 cái cuối là lỗi
    final_messages = llm.calls[1][1]
    tool_messages = [m for m in final_messages if m.role == "tool"]
    assert len(tool_messages) == 12
    answered_ids = {m.tool_call_id for m in tool_messages}
    assert answered_ids == {f"c{i}" for i in range(12)}
    assert json.loads(tool_messages[-1].content or "") == {"error": "Đã hết lượt gọi tool"}
    assert json.loads(tool_messages[-2].content or "") == {"error": "Đã hết lượt gọi tool"}


async def test_llm_unavailable_stopped_llm_error_not_raised() -> None:
    llm = FakeLLM({PURPOSE: [LLMUnavailable("mọi provider trả 429")]})
    result = await run(llm)

    assert result.stopped == "llm_error"
    assert result.result is None


async def test_llm_bad_output_stopped_llm_error_not_raised() -> None:
    llm = FakeLLM({PURPOSE: [LLMBadOutput("json sai")]})
    result = await run(llm)

    assert result.stopped == "llm_error"
    assert result.result is None


async def test_budget_exhausted_stopped_budget() -> None:
    llm = FakeLLM({PURPOSE: [BudgetExhausted("hết ngân sách")]})
    result = await run(llm)

    assert result.stopped == "budget"
    assert result.result is None


async def test_invalid_result_sends_one_repair_message_then_succeeds() -> None:
    llm = FakeLLM({PURPOSE: [raw_response("đây không phải JSON"), FakeLLM.json({"ok": True})]})
    result = await run(llm)

    assert result.stopped == "final"
    assert result.result == LoopOut(ok=True)
    # message sửa kiểu Task 10 được gửi kèm lần gọi sau
    second_call_messages = llm.calls[1][1]
    repair = [
        m
        for m in second_call_messages
        if m.role == "user" and "JSON không hợp lệ" in (m.content or "")
    ]
    assert len(repair) == 1


async def test_invalid_result_twice_stopped_llm_error() -> None:
    llm = FakeLLM({PURPOSE: [raw_response("sai 1"), raw_response("sai 2")]})
    result = await run(llm)

    assert result.stopped == "llm_error"
    assert result.result is None


async def test_messages_start_with_system_and_user() -> None:
    llm = FakeLLM({PURPOSE: [FakeLLM.json({"ok": True})]})
    await run(llm)

    first_call_messages = llm.calls[0][1]
    assert first_call_messages[0].role == "system"
    assert first_call_messages[0].content == SYSTEM.text
    assert first_call_messages[1].role == "user"
    assert first_call_messages[1].content == USER
    # không để nội dung hợp đồng lọt vào summary/trace — ở đây chỉ kiểm khung message
