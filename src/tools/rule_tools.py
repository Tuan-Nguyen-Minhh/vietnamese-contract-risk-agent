"""Tool `run_rules`, `get_checklist` (spec agent §9, §9.3; plan agent Task 8).

Không cho LLM gọi. Kết quả định lượng do rules engine quyết định, LLM chỉ giải thích
(CLAUDE.md §7). `run_rules` `category="illegal"`: `prepare_facts` → `accept_llm_facts(…, [])`
→ `run`, lưu `FactSet` vào `ctx.facts` cho B4. `category="unfavorable"` dùng lại `ctx.facts`
khi đã có. `args_summary`/`summary` không chứa nội dung hợp đồng.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

from pydantic import BaseModel

from src.domain.types import RoleCode
from src.rules_engine.checklists import ChecklistItem, Checklists
from src.rules_engine.engine import RulesEngine
from src.rules_engine.models import FactSet, RuleCategory, RuleHit
from src.tools.registry import CallerKind, ToolContext, ToolSpec

# ---------------------------------------------------------------------------
# `run_rules`
# ---------------------------------------------------------------------------


class RunRulesInput(BaseModel):
    """`category="illegal"` (Sai luật) hoặc `"unfavorable"` (Bất lợi)."""

    category: RuleCategory


class RunRulesOutput(BaseModel):
    """Kết quả `run_rules`."""

    hits: list[RuleHit]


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
    return f"{len(output.hits)} vi phạm"


async def _run_rules_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    assert isinstance(args, RunRulesInput)
    engine = _rules_engine(ctx)
    clauses = ctx.clauses
    topics = ctx.topics
    contract_type = ctx.metadata.contract_type if ctx.metadata is not None else "khac"
    on_date = ctx.signed_date or date.today()

    facts: FactSet
    if args.category == "unfavorable" and isinstance(ctx.facts, FactSet):
        # B4 dùng lại dữ kiện B3 đã trích (`ctx.facts`).
        facts = ctx.facts
    else:
        prep = engine.prepare_facts(clauses, topics, contract_type, on_date)
        # Task 8 không có LLM trong tool; plan quy tắc Task 9 chèn `b3.extract` giữa hai bước.
        facts = engine.accept_llm_facts(prep, clauses, [])

    hits = await engine.run(clauses, topics, contract_type, on_date, args.category, facts)

    if args.category == "illegal":
        ctx.facts = facts
    return RunRulesOutput(hits=hits)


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
