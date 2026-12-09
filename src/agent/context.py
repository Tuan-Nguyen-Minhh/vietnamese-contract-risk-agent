"""Ngữ cảnh lượt chạy agent (spec agent §6.1, plan agent Task 13).

`RunContext` gom mọi thứ một bước B1..B5/QA cần: đầu vào `inp`, phụ thuộc thay
được `deps`, `emitter`, `budget`, `runner`, `tool_ctx`, `findings`, `fallbacks`,
`incomplete_reasons`. `step(...)` là async context manager phát `step_started` /
`step_finished`; `summary` đưa vào `step_finished` là `self.step_summary`.

Không bao giờ đưa nội dung hợp đồng vào `summary`, `args_summary`, trace hay log.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.events import (
    STEP_TITLES,
    Emitter,
    RunStats,
    StepData,
    StepFinishedData,
)
from src.agent.trace import TraceSink
from src.domain.codes import Codes
from src.domain.types import (
    AgentStep,
    Assumption,
    Clause,
    ContentOrigin,
    Metadata,
    RoleCode,
    RunKind,
    UnfavorableGroup,
)
from src.llm.client import LLMLike
from src.prompts.loader import PromptSet
from src.report.schema import Finding, Report
from src.retrieval.store import LawStore
from src.rules_engine.checklists import Checklists
from src.rules_engine.engine import RulesEngine
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner

# ---------------------------------------------------------------------------
# Đầu vào lượt chạy (spec §6.1)
# ---------------------------------------------------------------------------


class ContractSource(BaseModel):
    """Nguồn hợp đồng: đường dẫn file + MIME, hoặc văn bản dán. Chính xác một trong hai."""

    path: str | None = None
    text: str | None = None


class AssumptionEdit(BaseModel):
    """Sửa một giả định: `assumption_id` + giá trị mới (chuỗi, code tự phân tích)."""

    assumption_id: str
    value: str


class PreviousRun(BaseModel):
    """Snapshot của lượt chạy trước (để `followup`/`rerun`); lưu dạng jsonb ở backend."""

    contract: ContractText
    clauses: list[Clause]
    metadata: Metadata
    assumptions: list[Assumption]
    topics: dict[str, list[str]]
    report: Report | None = None


class RunInput(BaseModel):
    """Đầu vào `run_agent` (spec §6.1)."""

    run_id: str
    kind: RunKind = "initial"
    contract: ContractSource
    content_origin: ContentOrigin = "upload"
    role: RoleCode = "auto"
    upload_date: date
    report_version: int | None = None
    previous: PreviousRun | None = None
    edits: list[AssumptionEdit] = Field(default_factory=list)
    question: str | None = None


class RunResult(BaseModel):
    """Kết quả `run_agent` (spec §6.1)."""

    status: Literal["done", "incomplete", "error"]
    report: Report | None
    stats: RunStats
    snapshot: PreviousRun | None = None


# ---------------------------------------------------------------------------
# Cấu hình và phụ thuộc
# ---------------------------------------------------------------------------


class AgentConfig(BaseModel):
    """Ngân sách + ngưỡng của agent (Global Constraints; spec §14)."""

    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    metadata_max_chars: int = 40000
    topic_batch_size: int = 25
    critique_batch_size: int = 5
    search_k: int = 5
    extract_max_requests: int = 12
    """Số `FactRequest` tối đa gửi LLM `b3.extract` trong một lượt (plan quy tắc Task 9)."""


@dataclass
class AgentDeps:
    """Mọi phụ thuộc đều thay được trong test."""

    llm: LLMLike
    law_store: LawStore
    rules_engine: RulesEngine
    checklists: Checklists
    trace: TraceSink
    clock: Callable[[], float]
    cancel: CancelToken
    config: AgentConfig
    prompts: PromptSet
    codes: Codes


# ---------------------------------------------------------------------------
# Lỗi và hạ cấp
# ---------------------------------------------------------------------------


class AgentError(Exception):
    """Lỗi agent có kiểu; `code`, `message` tiếng Việt, `retryable`."""

    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message
        self.retryable: bool = retryable


@dataclass
class Fallback:
    """Phương án hạ cấp một finding Sai luật xuống Bất lợi (dùng ở B3, B5)."""

    group: UnfavorableGroup
    disadvantaged_parties: list[str]
    severity: Literal["medium", "low"]


# ---------------------------------------------------------------------------
# RunContext
# ---------------------------------------------------------------------------


@dataclass
class RunContext:
    """Ngữ cảnh một lượt chạy; truyền qua các bước B1..B5/QA."""

    inp: RunInput
    deps: AgentDeps
    emitter: Emitter
    budget: Budget
    runner: ToolRunner
    tool_ctx: ToolContext
    findings: dict[str, Finding]
    fallbacks: dict[str, Fallback]
    incomplete_reasons: list[str]
    _finding_counter: int = 0
    step_summary: str = field(default="")

    def next_finding_id(self) -> str:
        """`f1`, `f2`, ... theo thứ tự gọi."""
        self._finding_counter += 1
        return f"f{self._finding_counter}"

    @asynccontextmanager
    async def step(self, step: AgentStep) -> AsyncIterator[None]:
        """Phát `step_started`, rồi khi ra khỏi phát `step_finished` với `self.step_summary`.

        Ghi thêm cặp trace `step` start/end quanh thân bước (plan eval Task 5):
        đây là điểm trung tâm duy nhất của mọi ranh giới bước, kể cả B1 phát lại
        của `rerun` trong runner.
        """
        self.step_summary = ""
        self.emitter.emit("step_started", StepData(step=step, title=STEP_TITLES[step]))
        self.deps.trace.record("step", step=step, phase="start")
        try:
            yield
        finally:
            self.deps.trace.record("step", step=step, phase="end")
            self.emitter.emit(
                "step_finished", StepFinishedData(step=step, summary=self.step_summary)
            )


__all__ = [
    "AgentConfig",
    "AgentDeps",
    "AgentError",
    "AssumptionEdit",
    "ContractSource",
    "Fallback",
    "PreviousRun",
    "RunContext",
    "RunInput",
    "RunResult",
]
