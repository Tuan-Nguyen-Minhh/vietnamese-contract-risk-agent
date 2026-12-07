"""Tool `run_rules`, `get_checklist` (spec agent §9, §9.3; plan agent Task 8).

Không cho LLM gọi. Kết quả định lượng do rules engine quyết định, LLM chỉ giải thích
(CLAUDE.md §7). `run_rules` `category="illegal"`: `prepare_facts` → (nếu có yêu cầu) một lời gọi
LLM `b3.extract` chỉ ra đoạn → `accept_llm_facts` (code đọc lại con số) → `run`, lưu `FactSet`
vào `ctx.facts` cho B4. `b3.extract` lỗi hoặc hết ngân sách thì chỉ dùng dữ kiện code và
báo `facts_partial`. `category="unfavorable"` dùng lại `ctx.facts`, không gọi LLM.
`args_summary`/`summary`/trace không chứa nội dung hợp đồng.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from src.agent.budget import BudgetExhausted
from src.domain.types import Clause, RoleCode
from src.guardrails.wrap import wrap_clauses
from src.llm.client import LLMBadOutput, LLMLike, LLMUnavailable
from src.llm.types import Message
from src.rules_engine.checklists import ChecklistItem, Checklists
from src.rules_engine.engine import RulesEngine
from src.rules_engine.models import (
    FactAnswer,
    FactPrep,
    FactRequest,
    FactSet,
    FactStats,
    RuleCategory,
    RuleHit,
)
from src.tools.registry import CallerKind, ToolContext, ToolSpec

# ---------------------------------------------------------------------------
# `run_rules`
# ---------------------------------------------------------------------------


class RunRulesInput(BaseModel):
    """`category="illegal"` (Sai luật) hoặc `"unfavorable"` (Bất lợi)."""

    category: RuleCategory


class RunRulesOutput(BaseModel):
    """Kết quả `run_rules`; `facts_partial` khi `b3.extract` không dùng được."""

    hits: list[RuleHit]
    facts_partial: bool = False
    stats: FactStats | None = None


class ExtractLLMOut(BaseModel):
    """Đầu ra LLM `b3.extract`: một câu trả lời cho mỗi `FactRequest`."""

    answers: list[FactAnswer]


EXTRACT_PURPOSE = "b3.extract"
EXTRACT_PROMPT_ID = "b3_extract"
DEFAULT_EXTRACT_MAX_REQUESTS = 12


def _rules_engine(ctx: ToolContext) -> RulesEngine:
    deps: Any = ctx.deps
    engine: Any = getattr(deps, "rules_engine", deps)
    return cast(RulesEngine, engine)


def _checklists(ctx: ToolContext) -> Checklists:
    deps: Any = ctx.deps
    checklists: Any = getattr(deps, "checklists", deps)
    return cast(Checklists, checklists)


def _summarize_run_rules_args(args: BaseModel, ctx: ToolContext, by: CallerKind) -> str:
    assert isinstance(args, RunRulesInput)
    label = "Sai luật" if args.category == "illegal" else "Bất lợi"
    return f"kiểm tra {label}"


def _summarize_run_rules_result(output: BaseModel) -> str:
    assert isinstance(output, RunRulesOutput)
    summary = f"{len(output.hits)} vi phạm"
    stats = output.stats
    if stats is None:
        return summary
    summary += f" · {stats.code} dữ kiện do code đọc"
    llm_total = stats.llm_accepted + stats.llm_rejected
    if llm_total:
        summary += f" · {llm_total} do LLM chỉ ra, {stats.llm_rejected} bị loại"
    return summary


def _extract_max_requests(ctx: ToolContext) -> int:
    cfg: Any = getattr(ctx.deps, "config", None)
    value: Any = getattr(cfg, "extract_max_requests", DEFAULT_EXTRACT_MAX_REQUESTS)
    try:
        n = int(value)
    except (TypeError, ValueError):
        return DEFAULT_EXTRACT_MAX_REQUESTS
    return n if n >= 0 else DEFAULT_EXTRACT_MAX_REQUESTS


def _trace(ctx: ToolContext, kind: str, **fields: object) -> None:
    sink: Any = getattr(ctx.deps, "trace", None)
    if sink is not None:
        sink.record(kind, **fields)


def _build_extract_user(prep_requests: list[FactRequest], clauses: list[Clause]) -> str:
    """Chỉ các clause được hỏi, bọc `wrap_clauses`; kèm danh sách yêu cầu."""
    by_id = {c.id: c for c in clauses}
    asked: list[Clause] = []
    seen: set[str] = set()
    for request in prep_requests:
        clause = by_id.get(request.clause_id)
        if clause is not None and clause.id not in seen:
            seen.add(clause.id)
            asked.append(clause)
    rows = [
        {
            "request_id": r.request_id,
            "clause_id": r.clause_id,
            "kind": r.kind,
            "hint": r.hint,
        }
        for r in prep_requests
    ]
    return (
        "## Nội dung điều khoản\n"
        + wrap_clauses(asked)
        + "\n\n## Yêu cầu\n"
        + json.dumps(rows, ensure_ascii=False)
    )


async def _ask_llm_for_facts(
    ctx: ToolContext, prep: FactPrep, clauses: list[Clause], contract_type: str
) -> tuple[list[FactAnswer], bool, FactPrep]:
    """Một lời gọi `b3.extract`; trả `(answers, facts_partial, prep_đã_gửi)`.

    `prep_đã_gửi` chỉ giữ các yêu cầu thật sự gửi cho LLM (sau khi cắt), để câu trả lời cho
    yêu cầu bị bỏ bị loại `unknown_request`. Số câu trả lời được xử lý tối đa bằng số yêu cầu
    đã gửi; phần thừa bị bỏ (trace `extract_excess_answers`). Lỗi LLM không ném ra ngoài.
    """
    requests = list(prep.requests)
    limit = _extract_max_requests(ctx)
    if len(requests) > limit:
        _trace(ctx, "extract_truncated", dropped=len(requests) - limit, kept=limit)
        requests = requests[:limit]
        kept_ids = {r.request_id for r in requests}
        prep = prep.model_copy(
            update={
                "requests": requests,
                "pending": {k: v for k, v in prep.pending.items() if k in kept_ids},
            }
        )
    if not requests:
        return [], False, prep
    deps: Any = ctx.deps
    llm = cast(LLMLike, deps.llm)
    rendered = deps.prompts.system_for(EXTRACT_PROMPT_ID, contract_type)
    messages = [
        Message(role="system", content=rendered.text),
        Message(role="user", content=_build_extract_user(requests, clauses)),
    ]
    try:
        response = await llm.call(
            EXTRACT_PURPOSE,
            messages,
            tools=None,
            response_model=ExtractLLMOut,
            content_origin=ctx.content_origin,
            prompt_versions=dict(rendered.versions),
        )
        out = ExtractLLMOut.model_validate_json(response.content or "")
    except (LLMUnavailable, LLMBadOutput, BudgetExhausted, ValidationError) as exc:
        _trace(ctx, "extract_failed", error_type=type(exc).__name__)
        return [], True, prep
    answers = out.answers
    if len(answers) > len(requests):
        _trace(ctx, "extract_excess_answers", dropped=len(answers) - len(requests))
        answers = answers[: len(requests)]
    return answers, False, prep


def _trace_rejections(ctx: ToolContext, prep: FactPrep, facts: FactSet) -> None:
    requests = {r.request_id: r for r in prep.requests}
    for request_id, reason in facts.rejections:
        request = requests.get(request_id)
        # `request_id` do LLM sinh; chỉ ghi khi là id code đã gửi (chống chèn nội dung vào trace).
        rule_id, _name = prep.pending.get(request_id, ("", ""))
        _trace(
            ctx,
            "fact_rejected",
            rule_id=rule_id or None,
            clause_id=request.clause_id if request is not None else None,
            request_id=request_id if request is not None else None,
            reason=reason,
        )


async def _run_rules_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    assert isinstance(args, RunRulesInput)
    engine = _rules_engine(ctx)
    clauses = ctx.clauses
    topics = ctx.topics
    contract_type = ctx.metadata.contract_type if ctx.metadata is not None else "khac"
    on_date = ctx.signed_date or date.today()

    facts: FactSet
    facts_partial = False
    if args.category == "unfavorable" and isinstance(ctx.facts, FactSet):
        # B4 dùng lại dữ kiện B3 đã trích (`ctx.facts`), không gọi LLM.
        facts = ctx.facts
    else:
        prep = engine.prepare_facts(clauses, topics, contract_type, on_date)
        answers: list[FactAnswer] = []
        if args.category == "illegal" and prep.requests:
            answers, facts_partial, prep = await _ask_llm_for_facts(
                ctx, prep, clauses, contract_type
            )
        facts = engine.accept_llm_facts(prep, clauses, answers)
        _trace_rejections(ctx, prep, facts)

    hits = await engine.run(clauses, topics, contract_type, on_date, args.category, facts)

    if args.category == "illegal":
        ctx.facts = facts
    return RunRulesOutput(hits=hits, facts_partial=facts_partial, stats=facts.stats)


RUN_RULES: ToolSpec = ToolSpec(
    name="run_rules",
    description=(
        "Chạy các quy tắc cứng trên mọi điều khoản; kết quả định lượng do engine quyết định. "
        "category='illegal' cho Sai luật, 'unfavorable' cho Bất lợi."
    ),
    input_model=RunRulesInput,
    llm_input_model=None,
    output_model=RunRulesOutput,
    fn=_run_rules_fn,
    llm_callable=False,
    summarize_args=_summarize_run_rules_args,
    summarize_result=_summarize_run_rules_result,
    timeout_s=90,
)

# ---------------------------------------------------------------------------
# `get_checklist`
# ---------------------------------------------------------------------------


class GetChecklistInput(BaseModel):
    """Vai trò bên cần checklist (mã `RoleCode` trong `rules/codes.yaml`)."""

    role_code: RoleCode


class GetChecklistOutput(BaseModel):
    """Kết quả `get_checklist`."""

    items: list[ChecklistItem]


def _summarize_checklist_args(args: BaseModel, ctx: ToolContext, by: CallerKind) -> str:
    assert isinstance(args, GetChecklistInput)
    return f"vai trò {args.role_code}"


def _summarize_checklist_result(output: BaseModel) -> str:
    assert isinstance(output, GetChecklistOutput)
    return f"{len(output.items)} mục"


async def _get_checklist_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    assert isinstance(args, GetChecklistInput)
    checklists = _checklists(ctx)
    contract_type = ctx.metadata.contract_type if ctx.metadata is not None else "khac"
    on_date = ctx.signed_date or date.today()
    items = checklists.get(contract_type, args.role_code, on_date)
    return GetChecklistOutput(items=items)


GET_CHECKLIST: ToolSpec = ToolSpec(
    name="get_checklist",
    description=(
        "Trả các điều khoản cần có theo loại hợp đồng và vai trò, để phát hiện điều khoản thiếu."
    ),
    input_model=GetChecklistInput,
    llm_input_model=None,
    output_model=GetChecklistOutput,
    fn=_get_checklist_fn,
    llm_callable=False,
    summarize_args=_summarize_checklist_args,
    summarize_result=_summarize_checklist_result,
)
