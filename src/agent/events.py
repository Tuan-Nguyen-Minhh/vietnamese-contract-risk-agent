"""Sự kiện agent có kiểu và sink ghi sự kiện (spec agent §6.2, plan agent Task 3).

Mỗi sự kiện là một dòng JSONL dạng ``{"event", "run_id", "seq", "data"}``. Agent gán
``seq`` tăng dần từ 1 trong mỗi lượt chạy; sink chỉ nhận và ghi lại.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from src.domain.types import AgentStep

EventName = Literal[
    "run_started",
    "step_started",
    "tool_call",
    "tool_result",
    "step_finished",
    "metadata",
    "assumption",
    "finding",
    "finding_retracted",
    "message_delta",
    "report_ready",
    "run_finished",
    "error",
]

STEP_TITLES: dict[AgentStep, str] = {
    "B1": "Hiểu hợp đồng",
    "B2": "Lập kế hoạch",
    "B3": "Kiểm tra sai luật",
    "B4": "Kiểm tra bất lợi",
    "B5": "Tự kiểm chứng",
    "QA": "Trả lời câu hỏi",
}


class ToolCallData(BaseModel):
    """Payload của ``tool_call``; ``args_summary`` không chứa nội dung hợp đồng."""

    call_id: str
    tool: str
    step: AgentStep
    by: Literal["code", "llm"]
    args_summary: str


class ToolResultData(BaseModel):
    """Payload của ``tool_result``; ``summary`` không chứa nội dung hợp đồng."""

    call_id: str
    ok: bool
    summary: str
    duration_ms: int


class StepData(BaseModel):
    """Payload của ``step_started``."""

    step: AgentStep
    title: str


class StepFinishedData(BaseModel):
    """Payload của ``step_finished``; ``summary`` chỉ ghi số liệu, không chứa nội dung."""

    step: AgentStep
    summary: str


class RetractedData(BaseModel):
    """Payload của ``finding_retracted``; ``reason`` là câu tiếng Việt ngắn."""

    id: str
    reason: str
    replaced_by: str | None


class RunStats(BaseModel):
    """Thống kê của một lượt chạy, phát trong ``run_finished.data["stats"]``."""

    steps: int
    tool_calls: int
    llm_calls: int
    tokens_in: int
    tokens_out: int
    duration_ms: int
    models: list[str]
    incomplete: bool
    trace_export_errors: int = 0


class ErrorData(BaseModel):
    """Payload của ``error``; ``code`` thuộc danh sách cố định ở spec agent §14."""

    code: str
    message: str
    retryable: bool


class AgentEvent(BaseModel):
    """Một sự kiện agent sẵn sàng đưa lên SSE hoặc ghi JSONL."""

    event: EventName
    run_id: str
    seq: int
    data: dict[str, Any]


class EventSink(Protocol):
    """Nơi nhận sự kiện: CLI, eval hoặc backend."""

    def put(self, ev: AgentEvent) -> None:
        """Nhận một sự kiện đã có ``run_id`` và ``seq``."""
        ...


class ListSink:
    """Sink giữ toàn bộ sự kiện trong bộ nhớ (dùng cho test và eval)."""

    def __init__(self) -> None:
        self.events: list[AgentEvent] = []

    def put(self, ev: AgentEvent) -> None:
        self.events.append(ev)


class JsonlSink:
    """Sink ghi mỗi sự kiện thành một dòng JSON, flush sau mỗi dòng."""

    def __init__(self, path: Path) -> None:
        self.path: Path = path

    def put(self, ev: AgentEvent) -> None:
        line = json.dumps(ev.model_dump(mode="json"), ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()


class Emitter:
    """Gán ``seq`` tăng dần từ 1 cho từng sự kiện của một lượt chạy rồi đẩy vào sink."""

    def __init__(self, run_id: str, sink: EventSink) -> None:
        self.run_id: str = run_id
        self.sink: EventSink = sink
        self._seq: int = 0

    def emit(self, event: EventName, data: BaseModel | dict[str, Any]) -> AgentEvent:
        """Dựng sự kiện, gán ``seq`` kế tiếp, đẩy vào sink và trả lại sự kiện."""
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
        self._seq += 1
        ev = AgentEvent(event=event, run_id=self.run_id, seq=self._seq, data=payload)
        self.sink.put(ev)
        return ev
