"""Vòng lặp tool use dùng chung cho B3, B4, QA (spec agent §5, §14; plan agent Task 12).

Mỗi vòng gọi `llm.call` với `tools=runner.llm_tool_defs(allowed)`; có `tool_calls` thì
chạy `runner.run(..., by="llm")` và thêm message `tool` (output JSON hoặc `{"error": ...}`
tiếng Việt); không có `tool_calls` thì parse `content` bằng `result_model`. Sai JSON thì
gửi đúng một message sửa kiểu Task 10; vẫn sai thì `stopped="llm_error"`.

Vòng lặp luôn dừng: tối đa `cfg.loop_max_iterations` vòng và `cfg.loop_max_tool_calls`
lần gọi tool; chạm giới hạn thì gọi thêm một lần không kèm tools với
`response_model=result_model` và message `FINAL_MESSAGE`, `stopped` theo giới hạn đã chạm.
`BudgetExhausted` -> `stopped="budget"`; `LLMUnavailable`/`LLMBadOutput` ->
`stopped="llm_error"`. Không ném các lỗi này ra ngoài.

Không bao giờ đưa nội dung hợp đồng vào message lỗi, log hay trace.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from src.agent.budget import BudgetConfig, BudgetExhausted
from src.domain.types import AgentStep, ContentOrigin
from src.llm.client import LLMBadOutput, LLMLike, LLMUnavailable
from src.llm.types import LLMResponse, Message, ToolCallRequest
from src.prompts.loader import RenderedPrompt
from src.tools.registry import INVALID_ARGS_PREFIX, TOOL_ERROR_MESSAGE, ToolRunner

StoppedReason = Literal["final", "max_iterations", "max_tool_calls", "budget", "llm_error"]

FINAL_MESSAGE = "Đã hết lượt tra cứu. Trả kết quả cuối ngay theo schema."

INVALID_JSON_ARGS_MESSAGE = f"{INVALID_ARGS_PREFIX}: không phân tích được JSON"

TOOL_LIMIT_MESSAGE = "Đã hết lượt gọi tool"


@dataclass
class LoopResult[T: BaseModel]:
    """Kết quả vòng lặp; `result=None` khi không đạt kết quả hợp lệ."""

    result: T | None
    iterations: int
    tool_calls: int
    stopped: StoppedReason


def _json_payload(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


async def run_tool_loop[T: BaseModel](
    *,
    llm: LLMLike,
    purpose: str,
    system: RenderedPrompt,
    user: str,
    runner: ToolRunner,
    step: AgentStep,
    allowed: frozenset[str],
    result_model: type[T],
    cfg: BudgetConfig,
    origin: ContentOrigin,
) -> LoopResult[T]:
    """Chạy vòng lặp tool use có giới hạn cho một bước agent."""
    messages: list[Message] = [
        Message(role="system", content=system.text),
        Message(role="user", content=user),
    ]
    tools = runner.llm_tool_defs(allowed)
    prompt_versions = system.versions

    iterations = 0
    tool_calls = 0
    repaired = False

    async def run_one_tool(call: ToolCallRequest) -> Message:
        """Chạy một tool call; mọi lỗi thành message `tool` `{"error": ...}` tiếng Việt."""
        try:
            args: Any = json.loads(call.arguments or "{}")
        except ValueError:
            return Message(
                role="tool",
                content=_json_payload({"error": INVALID_JSON_ARGS_MESSAGE}),
                tool_call_id=call.id,
            )
        outcome = await runner.run(call.name, args, step=step, by="llm", allowed=allowed)
        if outcome.ok and outcome.output is not None:
            content = outcome.output.model_dump_json()
        else:
            content = _json_payload({"error": outcome.error or TOOL_ERROR_MESSAGE})
        return Message(role="tool", content=content, tool_call_id=call.id)

    async def request_final(stopped: StoppedReason) -> LoopResult[T]:
        """Gọi thêm một lần không kèm tools để lấy kết quả cuối theo schema."""
        final_messages = [*messages, Message(role="user", content=FINAL_MESSAGE)]
        try:
            response: LLMResponse = await llm.call(
                purpose,
                list(final_messages),
                tools=None,
                response_model=result_model,
                content_origin=origin,
                prompt_versions=prompt_versions,
            )
            result = result_model.model_validate_json(response.content or "")
        except BudgetExhausted:
            return LoopResult(
                result=None, iterations=iterations, tool_calls=tool_calls, stopped="budget"
            )
        except (LLMUnavailable, LLMBadOutput, ValidationError):
            return LoopResult(
                result=None, iterations=iterations, tool_calls=tool_calls, stopped=stopped
            )
        return LoopResult(
            result=result, iterations=iterations, tool_calls=tool_calls, stopped=stopped
        )

    try:
        while iterations < cfg.loop_max_iterations:
            response = await llm.call(
                purpose,
                list(messages),
                tools=list(tools),
                response_model=None,
                content_origin=origin,
                prompt_versions=prompt_versions,
            )
            iterations += 1

            if response.tool_calls:
                messages.append(
                    Message(
                        role="assistant",
                        content=response.content,
                        tool_calls=list(response.tool_calls),
                    )
                )
                for call in response.tool_calls:
                    if tool_calls >= cfg.loop_max_tool_calls:
                        # Đã hết lượt gọi tool: không chạy tool, vẫn trả lời mọi `tool_call_id`.
                        messages.append(
                            Message(
                                role="tool",
                                content=_json_payload({"error": TOOL_LIMIT_MESSAGE}),
                                tool_call_id=call.id,
                            )
                        )
                        continue
                    tool_calls += 1
                    messages.append(await run_one_tool(call))
                if tool_calls >= cfg.loop_max_tool_calls:
                    return await request_final("max_tool_calls")
                continue

            try:
                result = result_model.model_validate_json(response.content or "")
            except ValidationError as e:
                if repaired:
                    return LoopResult(
                        result=None,
                        iterations=iterations,
                        tool_calls=tool_calls,
                        stopped="llm_error",
                    )
                repaired = True
                messages.append(Message(role="assistant", content=response.content or ""))
                messages.append(
                    Message(role="user", content=f"JSON không hợp lệ: {e}. Trả lại đúng schema.")
                )
                continue

            return LoopResult(
                result=result, iterations=iterations, tool_calls=tool_calls, stopped="final"
            )
    except BudgetExhausted:
        return LoopResult(
            result=None, iterations=iterations, tool_calls=tool_calls, stopped="budget"
        )
    except (LLMUnavailable, LLMBadOutput):
        return LoopResult(
            result=None, iterations=iterations, tool_calls=tool_calls, stopped="llm_error"
        )

    return await request_final("max_iterations")


__all__ = ["LoopResult", "StoppedReason", "run_tool_loop", "FINAL_MESSAGE"]
