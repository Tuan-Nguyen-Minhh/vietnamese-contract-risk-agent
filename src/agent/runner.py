"""Điểm vào agent: `run_agent` (spec agent §6.1, §8, §14; plan agent Task 18).

Chạy B1→B5 (`initial`), QA (`followup`), hoặc B2→B5 với edits (`rerun`).
Phát sự kiện qua `EventSink`, trả `RunResult`.

- Phát `run_started {kind}` đầu tiên; kết thúc bình thường phát `run_finished {stats}`.
- `deps.cancel.raise_if_cancelled()` và `budget.check_time()` gọi trước mỗi bước.
- `stats` lấy từ `Budget` + token/model đếm qua mọi lời gọi LLM; `models` là các cặp
  `provider/model` khác nhau.
- `snapshot` khác `None` khi lượt chạy đã qua B1 (kể cả khi lỗi sau đó); `followup` -> `None`.
- Lỗi (spec §14): `AgentError` -> `error {code, message, retryable}`;
  `Cancelled` -> `error {code:"cancelled", message:"Đã dừng lượt chạy", retryable:true}`;
  lỗi khác -> `error {code:"internal", message:"Lỗi hệ thống", retryable:true}` và trace
  chỉ ghi tên lớp lỗi. Sau `error` KHÔNG phát `run_finished`. `RunResult.status="error"`.
- Nội dung hợp đồng không bao giờ vào event `args_summary`/`summary`, trace hay log.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Literal, cast

from pydantic import BaseModel

from src.agent.budget import Budget, BudgetExhausted
from src.agent.cancel import Cancelled
from src.agent.context import (
    AgentDeps,
    AgentError,
    AssumptionEdit,
    ContractSource,
    PreviousRun,
    RunContext,
    RunInput,
    RunResult,
)
from src.agent.edits import parse_edit
from src.agent.events import AgentEvent, Emitter, ErrorData, EventSink, RunStats
from src.agent.steps.b1 import B1Result, run_b1
from src.agent.steps.b2 import run_b2
from src.agent.steps.b3 import run_b3
from src.agent.steps.b4 import run_b4
from src.agent.steps.b5 import run_b5
from src.agent.steps.qa import run_qa
from src.domain.codes import Codes
from src.domain.types import (
    Assumption,
    AssumptionField,
    ContentOrigin,
    Metadata,
    RoleCode,
)
from src.guardrails.text import nfc
from src.llm.client import LLMLike
from src.llm.types import LLMResponse, Message, ToolDef
from src.report.schema import Report
from src.tools.extract_metadata import EXTRACT_METADATA
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.read_contract import READ_CONTRACT
from src.tools.registry import ToolContext, ToolRunner, ToolSpec
from src.tools.rule_tools import GET_CHECKLIST, RUN_RULES
from src.tools.segment_clauses import SEGMENT_CLAUSES
from src.tools.write_report import WRITE_REPORT

ERROR_CANCELLED_MESSAGE = "Đã dừng lượt chạy"
ERROR_INTERNAL_MESSAGE = "Lỗi hệ thống"
INVALID_EDIT_MESSAGE = "Không hiểu giá trị sửa"

CANCELLED_CODE = "cancelled"
INTERNAL_CODE = "internal"
INVALID_EDIT_CODE = "invalid_edit"

RunStatus = Literal["done", "incomplete", "error"]

_TOOL_SPECS: tuple[ToolSpec, ...] = (
    READ_CONTRACT,
    SEGMENT_CLAUSES,
    EXTRACT_METADATA,
    SEARCH_LAW,
    GET_ARTICLE,
    RUN_RULES,
    GET_CHECKLIST,
    WRITE_REPORT,
)


# ---------------------------------------------------------------------------
# Thống kê lượt chạy (stats) — không lộ nội dung hợp đồng
# ---------------------------------------------------------------------------


@dataclass
class _LLMStats:
    """Đếm mọi lời gọi LLM + token + `provider/model` đã dùng."""

    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    models: set[str] = field(default_factory=set)


class _StatsLLM:
    """Bao quanh `LLMLike`; đếm lời gọi/token/model và tính vào `Budget`. Không đổi hành vi."""

    def __init__(self, inner: LLMLike, budget: Budget, stats: _LLMStats) -> None:
        self._inner = inner
        self._budget = budget
        self._stats = stats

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
        response = await self._inner.call(
            purpose,
            messages,
            tools=tools,
            response_model=response_model,
            content_origin=content_origin,
            prompt_versions=prompt_versions,
            exclude_families=exclude_families,
        )
        self._stats.llm_calls += 1
        self._stats.tokens_in += response.tokens_in
        self._stats.tokens_out += response.tokens_out
        self._budget.llm_calls += 1
        if response.provider or response.model:
            self._stats.models.add(f"{response.provider}/{response.model}")
        return response


class _CountingSink:
    """`EventSink` bọc ngoài; đếm `step_started` cho `RunStats.steps`."""

    def __init__(self, inner: EventSink) -> None:
        self.inner = inner
        self.steps = 0

    def put(self, ev: AgentEvent) -> None:
        if ev.event == "step_started":
            self.steps += 1
        self.inner.put(ev)


@dataclass
class _RunState:
    """Trạng thái dựng snapshot trong lượt chạy."""

    snapshot: PreviousRun | None = None


# ---------------------------------------------------------------------------
# Dựng RunContext
# ---------------------------------------------------------------------------


def _make_run_context(
    inp: RunInput,
    deps: AgentDeps,
    emitter: Emitter,
    budget: Budget,
) -> RunContext:
    """Tạo `RunContext`; `deps.llm` đã được bao bởi `_StatsLLM`. `tool_ctx` khởi tạo tối thiểu."""
    tool_ctx = ToolContext(
        signed_date=None,
        contract_text="",
        clauses=[],
        topics={},
        metadata=None,
        provenance={},
        facts=None,
        deps=deps,
        content_origin=inp.content_origin,
    )
    runner = ToolRunner(
        specs=list(_TOOL_SPECS),
        ctx=tool_ctx,
        emitter=emitter,
        budget=budget,
        trace=deps.trace,
    )
    ctx = RunContext(
        inp=inp,
        deps=deps,
        emitter=emitter,
        budget=budget,
        runner=runner,
        tool_ctx=tool_ctx,
        findings={},
        fallbacks={},
        incomplete_reasons=[],
    )
    if inp.previous is not None:
        _populate_tool_ctx_from_previous(ctx, inp.previous)
    return ctx


def _populate_tool_ctx_from_previous(ctx: RunContext, previous: PreviousRun) -> None:
    """`followup`/`rerun`: `tool_ctx` lấy từ `previous` (không chạy lại B1)."""
    tc = ctx.tool_ctx
    tc.signed_date = previous.metadata.signed_date
    tc.metadata = previous.metadata
    tc.clauses = list(previous.clauses)
    tc.topics = {key: list(value) for key, value in previous.topics.items()}
    tc.contract_text = nfc(previous.contract.text)
    tc.provenance.clear()
    tc.facts = None


async def _checkpoint(ctx: RunContext) -> None:
    """`cancel.raise_if_cancelled()` + `budget.check_time()` trước mỗi bước/lô."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()


def _mark_budget_exhausted(ctx: RunContext) -> None:
    """Ghi lý do `budget_exhausted` một lần (spec agent §14: bỏ lô còn lại, B5 vẫn chạy)."""
    if "budget_exhausted" not in ctx.incomplete_reasons:
        ctx.incomplete_reasons.append("budget_exhausted")


# ---------------------------------------------------------------------------
# `initial`
# ---------------------------------------------------------------------------


def _snapshot_from_b1(b1: B1Result, report: Report | None) -> PreviousRun:
    return PreviousRun(
        contract=b1.contract,
        clauses=list(b1.clauses),
        metadata=b1.metadata.model_copy(deep=True),
        assumptions=[a.model_copy(deep=True) for a in b1.assumptions],
        topics={key: list(value) for key, value in b1.topics.items()},
        report=report,
    )


async def _run_initial(ctx: RunContext, state: _RunState) -> Report:
    """B1→B5; `snapshot` set sau B1 (kể cả khi lỗi sau đó).

    Hết ngân sách ở checkpoint/đầu bước B2–B4: bỏ các bước còn lại, ghi lý do
    `budget_exhausted`, vẫn chạy B5 để có báo cáo incomplete (spec §14).
    """
    await _checkpoint(ctx)
    b1 = await run_b1(ctx)
    state.snapshot = _snapshot_from_b1(b1, report=None)

    plan = None
    try:
        await _checkpoint(ctx)
        plan = await run_b2(ctx, b1)
    except BudgetExhausted:
        _mark_budget_exhausted(ctx)

    if plan is not None:
        try:
            await _checkpoint(ctx)
            await run_b3(ctx, b1, plan)
        except BudgetExhausted:
            _mark_budget_exhausted(ctx)
            plan = None

    if plan is not None:
        try:
            await _checkpoint(ctx)
            await run_b4(ctx, b1, plan)
        except BudgetExhausted:
            _mark_budget_exhausted(ctx)

    report = await run_b5(ctx, b1)

    state.snapshot = _snapshot_from_b1(b1, report=report)
    return report


# ---------------------------------------------------------------------------
# `rerun`: áp edits + role, B1 phát lại, B2→B5
# ---------------------------------------------------------------------------


def _assumption_text(field_name: AssumptionField, value: str, codes: Codes) -> str:
    if field_name == "signed_date":
        return f"Ngày ký được sửa thành {value}."
    if field_name == "contract_type":
        label = codes.contract_types.get(value, value)
        return f"Loại hợp đồng được sửa thành {label}."
    return f"Vai trò được sửa thành {value}."


def _recompute_is_user(metadata: Metadata) -> None:
    for party in metadata.parties:
        party.is_user = party.role_code == metadata.user_party


def _apply_edits(
    previous: PreviousRun, edits: list[AssumptionEdit], codes: Codes
) -> tuple[list[Assumption], Metadata]:
    """Áp `edits` lên `assumptions` (`parse_edit`); cập nhật `metadata`. Lỗi -> `invalid_edit`."""
    assumptions = [a.model_copy(deep=True) for a in previous.assumptions]
    metadata = previous.metadata.model_copy(deep=True)
    by_id = {a.id: a for a in assumptions}

    for edit in edits:
        target = by_id.get(edit.assumption_id)
        if target is None:
            raise AgentError(
                INVALID_EDIT_CODE, f"{INVALID_EDIT_MESSAGE}: {edit.assumption_id}", False
            )
        field_name = target.field
        new_value = parse_edit(field_name, edit.value, codes)
        target.value = new_value
        target.text = _assumption_text(field_name, new_value, codes)

        if field_name == "signed_date":
            metadata.signed_date = date.fromisoformat(new_value)
        elif field_name == "contract_type":
            metadata.contract_type = new_value
            metadata.contract_type_label = codes.contract_types.get(
                new_value, codes.contract_types.get("khac", "Khác")
            )
        elif field_name == "user_party":
            metadata.user_party = cast(RoleCode, new_value)
            _recompute_is_user(metadata)

    return assumptions, metadata


def _apply_role(metadata: Metadata, role: RoleCode) -> None:
    """`role` khác `auto`: `user_party=role`, tính lại `is_user` (spec §8)."""
    if role == "auto":
        return
    metadata.user_party = role
    _recompute_is_user(metadata)


async def _run_rerun(ctx: RunContext, state: _RunState) -> Report:
    """Dựng `B1Result` từ `previous`, áp `edits` + `role`, phát lại metadata/assumption, B2→B5."""
    inp = ctx.inp
    previous = inp.previous
    if previous is None:
        raise AgentError(INVALID_EDIT_CODE, "Thiếu previous cho rerun", False)

    codes = ctx.deps.codes
    assumptions, metadata = _apply_edits(previous, inp.edits, codes)
    _apply_role(metadata, inp.role)

    topics = {key: list(value) for key, value in previous.topics.items()}
    clauses = list(previous.clauses)
    contract = previous.contract

    await _checkpoint(ctx)

    # B1 chỉ phát lại `metadata` + `assumption`, không có tool call.
    async with ctx.step("B1"):
        ctx.emitter.emit("metadata", metadata)
        for assumption in assumptions:
            ctx.emitter.emit("assumption", assumption)
        ctx.step_summary = (
            f"{len(clauses)} điều khoản, {len(metadata.parties)} bên, {len(assumptions)} giả định"
        )

    # `tool_ctx` cho B2→B5 (dữ kiện quy tắc tính lại trong run_rules).
    tc = ctx.tool_ctx
    tc.signed_date = metadata.signed_date
    tc.metadata = metadata
    tc.clauses = clauses
    tc.topics = topics
    tc.contract_text = nfc(contract.text)
    tc.provenance.clear()
    tc.facts = None

    b1 = B1Result(
        contract=contract,
        clauses=clauses,
        metadata=metadata,
        assumptions=assumptions,
        topics=topics,
    )

    state.snapshot = PreviousRun(
        contract=contract,
        clauses=clauses,
        metadata=metadata.model_copy(deep=True),
        assumptions=[a.model_copy(deep=True) for a in assumptions],
        topics={key: list(value) for key, value in topics.items()},
        report=None,
    )

    plan = None
    try:
        await _checkpoint(ctx)
        plan = await run_b2(ctx, b1)
    except BudgetExhausted:
        _mark_budget_exhausted(ctx)

    if plan is not None:
        try:
            await _checkpoint(ctx)
            await run_b3(ctx, b1, plan)
        except BudgetExhausted:
            _mark_budget_exhausted(ctx)
            plan = None

    if plan is not None:
        try:
            await _checkpoint(ctx)
            await run_b4(ctx, b1, plan)
        except BudgetExhausted:
            _mark_budget_exhausted(ctx)

    report = await run_b5(ctx, b1)

    state.snapshot = PreviousRun(
        contract=contract,
        clauses=clauses,
        metadata=metadata.model_copy(deep=True),
        assumptions=[a.model_copy(deep=True) for a in assumptions],
        topics={key: list(value) for key, value in topics.items()},
        report=report,
    )
    return report


# ---------------------------------------------------------------------------
# `followup`
# ---------------------------------------------------------------------------


async def _run_followup(ctx: RunContext) -> None:
    inp = ctx.inp
    previous = inp.previous
    if previous is None or inp.question is None:
        raise AgentError(INVALID_EDIT_CODE, "Thiếu previous hoặc question cho followup", False)
    await _checkpoint(ctx)
    await run_qa(ctx, previous, inp.question)


# ---------------------------------------------------------------------------
# Stats + lỗi
# ---------------------------------------------------------------------------


def _trace_export_errors(trace: object) -> int:
    """Số lỗi ghi trace: `errors` của composite cộng `errors` từng sink con (nếu có).

    Sink Langfuse ghi nền không ném lỗi ra ngoài nên lỗi của nó chỉ nằm ở thuộc
    tính `errors` của chính nó; cộng cả hai nguồn để `stats` phản ánh đủ.
    """
    total = 0
    errors = getattr(trace, "errors", None)
    if isinstance(errors, int):
        total += errors
    for sink in getattr(trace, "sinks", []) or []:
        sink_errors = getattr(sink, "errors", None)
        if isinstance(sink_errors, int):
            total += sink_errors
    return total


def _make_stats(
    ctx: RunContext,
    counting: _CountingSink,
    llm_stats: _LLMStats,
    duration_ms: int,
    incomplete: bool,
) -> RunStats:
    return RunStats(
        steps=counting.steps,
        tool_calls=ctx.budget.tool_calls,
        llm_calls=ctx.budget.llm_calls,
        tokens_in=llm_stats.tokens_in,
        tokens_out=llm_stats.tokens_out,
        duration_ms=duration_ms,
        models=sorted(llm_stats.models),
        incomplete=incomplete,
        trace_export_errors=_trace_export_errors(ctx.deps.trace),
    )


# ---------------------------------------------------------------------------
# run_agent
# ---------------------------------------------------------------------------


async def run_agent(inp: RunInput, sink: EventSink, deps: AgentDeps) -> RunResult:
    """Điểm vào chính của agent (spec §6.1; plan Task 18).

    Args:
        inp: Đầu vào lượt chạy (`run_id`, `kind`, `contract`, `role`, ...).
        sink: Nơi nhận sự kiện (`EventSink`).
        deps: Phụ thuộc (`LLMLike`, `LawStore`, `RulesEngine`, `Checklists`, `TraceSink`, ...).

    Returns:
        `RunResult` (`status`, `report`, `stats`, `snapshot`).
    """
    started = time.monotonic()
    counting = _CountingSink(sink)
    emitter = Emitter(inp.run_id, counting)
    budget = Budget(deps.config.budget, deps.clock)
    llm_stats = _LLMStats()
    wrapped = replace(deps, llm=_StatsLLM(deps.llm, budget, llm_stats))

    ctx = _make_run_context(inp, wrapped, emitter, budget)
    state = _RunState()

    ctx.emitter.emit("run_started", {"kind": inp.kind})

    try:
        report: Report | None
        if inp.kind == "initial":
            report = await _run_initial(ctx, state)
            incomplete = bool(ctx.incomplete_reasons)
            status: RunStatus = "incomplete" if incomplete else "done"
        elif inp.kind == "rerun":
            report = await _run_rerun(ctx, state)
            incomplete = bool(ctx.incomplete_reasons)
            status = "incomplete" if incomplete else "done"
        elif inp.kind == "followup":
            await _run_followup(ctx)
            report = None
            incomplete = False
            status = "done"
        else:  # pragma: no cover - `kind` đã validate bởi Pydantic
            raise AgentError(INVALID_EDIT_CODE, "Loại lượt chạy không hợp lệ", False)

        stats = _make_stats(
            ctx, counting, llm_stats, int((time.monotonic() - started) * 1000), incomplete
        )
        ctx.emitter.emit("run_finished", {"stats": stats.model_dump(mode="json")})
        return RunResult(
            status=status,
            report=report,
            stats=stats,
            snapshot=None if inp.kind == "followup" else state.snapshot,
        )

    except AgentError as e:
        ctx.emitter.emit("error", ErrorData(code=e.code, message=e.message, retryable=e.retryable))
        stats = _make_stats(
            ctx, counting, llm_stats, int((time.monotonic() - started) * 1000), incomplete=True
        )
        return RunResult(status="error", report=None, stats=stats, snapshot=state.snapshot)

    except BudgetExhausted as e:
        # Hết ngân sách trước khi có báo cáo (vd ngay trước B1): mã riêng, không phải `internal`.
        wrapped.trace.record("error", error_type=type(e).__name__, step="agent")
        ctx.emitter.emit(
            "error",
            ErrorData(code="budget_exhausted", message=str(e), retryable=True),
        )
        stats = _make_stats(
            ctx, counting, llm_stats, int((time.monotonic() - started) * 1000), incomplete=True
        )
        return RunResult(status="error", report=None, stats=stats, snapshot=state.snapshot)

    except Cancelled:
        ctx.emitter.emit(
            "error",
            ErrorData(code=CANCELLED_CODE, message=ERROR_CANCELLED_MESSAGE, retryable=True),
        )
        stats = _make_stats(
            ctx, counting, llm_stats, int((time.monotonic() - started) * 1000), incomplete=True
        )
        return RunResult(status="error", report=None, stats=stats, snapshot=state.snapshot)

    except Exception as e:
        # Lỗi không lường trước: KHÔNG lộ nội dung; trace chỉ ghi tên lớp lỗi.
        wrapped.trace.record("error", error_type=type(e).__name__, step="agent")
        ctx.emitter.emit(
            "error",
            ErrorData(code=INTERNAL_CODE, message=ERROR_INTERNAL_MESSAGE, retryable=True),
        )
        stats = _make_stats(
            ctx, counting, llm_stats, int((time.monotonic() - started) * 1000), incomplete=True
        )
        return RunResult(status="error", report=None, stats=stats, snapshot=state.snapshot)


__all__ = [
    "AssumptionEdit",
    "CANCELLED_CODE",
    "ContractSource",
    "ERROR_CANCELLED_MESSAGE",
    "ERROR_INTERNAL_MESSAGE",
    "INTERNAL_CODE",
    "INVALID_EDIT_CODE",
    "PreviousRun",
    "RunInput",
    "RunResult",
    "run_agent",
]
