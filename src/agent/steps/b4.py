"""B4 — Bất lợi (spec agent §7.4, plan agent Task 16).

Thứ tự bắt buộc:

1. **Checklist (code):** với mỗi bên, `get_checklist(role_code)`. Mục có `topic` không
   xuất hiện trong bất kỳ `topics[clause_id]` nào -> `Finding(category="unfavorable",
   group="B2", source="checklist", confidence="medium", clause_id=None, quote=None,
   location="Toàn hợp đồng", title="Thiếu điều khoản: {item.title}",
   disadvantaged_parties=[party.id], severity=item.severity, explanation=item.why,
   suggestion=item.suggestion)`.
2. **Quy tắc (code):** `run_rules(category="unfavorable")` với `facts=ctx.tool_ctx.facts`
   của B3 (không gọi LLM). `disadvantaged_role` -> id bên có vai trò đó; `None` thì mọi
   bên; có vai trò mà không bên nào khớp thì bỏ hit và ghi trace (không kèm nội dung).
   `Finding(source="rule", confidence=hit.confidence, explanation=hit.explanation)`.
   **Kết quả định lượng do code quyết.**
3. **Vòng lặp tool use (LLM):** như B3, `purpose="b4.loop"`,
   `allowed={"search_law","get_article"}`, lô `batch_size` mục kế hoạch có `unfavorable`.
   User message như B3 + danh sách bên (`id`, `name`, `role_code`) + finding Sai luật
   của các clause trong lô (`id`, `title`, không lặp lại vấn đề đã nêu).
4. Candidate -> `Finding(source="llm", confidence="medium")`; bỏ `clause_id` ngoài lô;
   schema sai -> bỏ + trace. Lỗi lô như B3 (`batch_failed`, `budget_exhausted`).

**Bất lợi luôn có `disadvantaged_parties` là id bên (`p1`…), mức `medium`/`low`, không
bao giờ `critical`.** `step_finished.summary`:
`"{n_checklist} điều khoản thiếu, {n_other} điểm bất lợi"` — chỉ số liệu.
**Không bao giờ** đưa `quote`/`explanation`/nội dung hợp đồng vào trace, log, summary
hay `args_summary`. `run_b4` không ném `LLMUnavailable`.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Literal, cast

from pydantic import BaseModel, ValidationError

from src.agent.context import RunContext
from src.agent.loop import run_tool_loop
from src.agent.steps.b1 import B1Result
from src.agent.steps.b2 import Plan, PlanItem
from src.domain.types import Clause, LegalRef, Metadata, Party, UnfavorableGroup
from src.guardrails.wrap import wrap_clauses
from src.prompts.loader import RenderedPrompt
from src.report.schema import Finding
from src.retrieval.store import Article, normalize_article, normalize_law
from src.rules_engine.models import RuleHit
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.rule_tools import GET_CHECKLIST, RUN_RULES, GetChecklistOutput, RunRulesOutput

#: Checklist + quy tắc (code) + tra cứu luật. LLM chỉ được `search_law`/`get_article`.
B4_ALLOWED: frozenset[str] = frozenset(
    {"search_law", "get_article", "run_rules", "get_checklist"}
)
B4_LOOP_ALLOWED: frozenset[str] = frozenset({"search_law", "get_article"})

#: `purpose` LLM (`b4.loop`) và id prompt (`b4_loop`) — hai chuỗi khác nhau.
B4_PURPOSE = "b4.loop"
B4_PROMPT_ID = "b4_loop"

BATCH_FAILED_REASON = "batch_failed"
BUDGET_EXHAUSTED_REASON = "budget_exhausted"

_DEFAULT_LOCATION = "Toàn hợp đồng"
_MISSING_CLAUSE_PREFIX = "Thiếu điều khoản: "
_UNFAVORABLE_GROUPS: frozenset[str] = frozenset({"B1", "B2", "B3", "B4", "B5"})

# không bao giờ ghi các khóa này vào trace (CLAUDE.md §7)
_FORBIDDEN_TRACE_FIELDS = frozenset(
    {"text", "content", "prompt", "quote", "query", "messages", "explanation"}
)

# Tool tiêu thụ (đăng ký trong `ToolRunner` ở nơi dựng `RunContext`; B4 gọi theo tên + type).
_CONSUMES = (SEARCH_LAW.name, GET_ARTICLE.name, RUN_RULES.name, GET_CHECKLIST.name)


class CandidateLegalBasis(BaseModel):
    """Căn cứ pháp lý LLM đưa: số hiệu văn bản + số điều (chưa có `label`; code điền)."""

    law: str
    article: str


class CandidateUnfavorable(BaseModel):
    """Một candidate Bất lợi LLM trả ở cuối vòng lặp (spec §7.4, plan Task 16).

    `group` nhóm Bất lợi B1–B5; `severity` chỉ `medium`/`low`; `disadvantaged_parties`
    là id bên trong metadata (ít nhất một id). Căn cứ luật không bắt buộc.
    """

    clause_id: str
    group: UnfavorableGroup
    severity: Literal["medium", "low"]
    title: str
    quote: str
    disadvantaged_parties: list[str]
    legal_basis: list[CandidateLegalBasis]
    explanation: str
    suggestion: str


class B4Out(BaseModel):
    """Đầu ra cuối vòng lặp B4."""

    findings: list[CandidateUnfavorable]


# ---------------------------------------------------------------------------
# Helpers nội bộ (không lộ nội dung vào trace/log)
# ---------------------------------------------------------------------------


def _trace_guardrail(ctx: RunContext, check: str, **fields: object) -> None:
    """Ghi trace `guardrail`; không bao giờ kèm `quote`/`explanation`/nội dung."""
    safe = {k: v for k, v in fields.items() if k not in _FORBIDDEN_TRACE_FIELDS}
    ctx.deps.trace.record("guardrail", check=check, step="B4", **safe)


def _emit_finding(ctx: RunContext, finding: Finding) -> None:
    ctx.findings[finding.id] = finding
    ctx.emitter.emit("finding", finding)


def _metadata_for_prompt(meta: Metadata) -> dict[str, object]:
    """Metadata cho LLM (không cần `name` của bên; không lộ tên vào trace/log)."""
    return {
        "contract_type": meta.contract_type,
        "contract_type_label": meta.contract_type_label,
        "title": meta.title,
        "signed_date": meta.signed_date.isoformat(),
        "value": meta.value,
        "user_party": meta.user_party,
        "user_party_guessed": meta.user_party_guessed,
        "parties": [
            {"id": party.id, "role_code": party.role_code, "is_user": party.is_user}
            for party in meta.parties
        ],
    }


# ---------------------------------------------------------------------------
# Bước 1: checklist (code) -> finding B2 thiếu điều khoản
# ---------------------------------------------------------------------------


async def _checklist_findings(
    ctx: RunContext, parties: list[Party], topics: dict[str, list[str]]
) -> list[Finding]:
    """Với mỗi bên, `get_checklist`; topic thiếu trong mọi `topics[clause_id]` -> finding."""
    all_topics: set[str] = {topic for topic_list in topics.values() for topic in topic_list}
    findings: list[Finding] = []
    for party in parties:
        outcome = await ctx.runner.run(
            "get_checklist",
            {"role_code": party.role_code},
            step="B4",
            by="code",
            allowed=B4_ALLOWED,
        )
        if not outcome.ok or not isinstance(outcome.output, GetChecklistOutput):
            continue
        for item in outcome.output.items:
            if item.topic in all_topics:
                continue
            findings.append(
                Finding(
                    id=ctx.next_finding_id(),
                    category="unfavorable",
                    group="B2",
                    severity=item.severity,
                    title=_MISSING_CLAUSE_PREFIX + item.title,
                    clause_id=None,
                    location=_DEFAULT_LOCATION,
                    quote=None,
                    legal_basis=[],
                    disadvantaged_parties=[party.id],
                    explanation=item.why,
                    suggestion=item.suggestion,
                    confidence="medium",
                    source="checklist",
                    rule_id=f"checklist:{item.topic}",
                )
            )
    return findings


# ---------------------------------------------------------------------------
# Bước 2: `run_rules(unfavorable)` do code gọi -> finding source="rule"
# ---------------------------------------------------------------------------


async def _run_unfavorable_rules(ctx: RunContext) -> list[RuleHit]:
    """Gọi `run_rules` `category="unfavorable"`; dùng lại `ctx.tool_ctx.facts` của B3."""
    outcome = await ctx.runner.run(
        "run_rules",
        {"category": "unfavorable"},
        step="B4",
        by="code",
        allowed=B4_ALLOWED,
    )
    if not outcome.ok or not isinstance(outcome.output, RunRulesOutput):
        return []
    return list(outcome.output.hits)


def _disadvantaged_ids(hit: RuleHit, parties: list[Party]) -> list[str] | None:
    """`disadvantaged_role` -> id bên có vai trò đó; `None` thì mọi bên; không khớp -> `None`."""
    if hit.disadvantaged_role is None:
        ids = [party.id for party in parties]
        return ids or None
    matched = [party.id for party in parties if party.role_code == hit.disadvantaged_role]
    return matched or None


def _article_effective(article: Article, signed_date: date | None) -> bool:
    """`effective_from <= signed_date`, `effective_to` rỗng hoặc `signed_date <= effective_to`."""
    if signed_date is None:
        return False
    if article.effective_from > signed_date:
        return False
    if article.effective_to is not None and signed_date > article.effective_to:
        return False
    return True


def _legal_refs(ctx: RunContext, pairs: list[tuple[str, str]]) -> list[LegalRef]:
    """`LegalRef` chuẩn hóa; chỉ giữ cặp đã `get_article` + còn hiệu lực tại `signed_date`.

    `label` từ `Article.label`. Cặp bị bỏ -> trace `guardrail` `check="unverified_basis"`
    (chỉ ghi số lượng, không kèm nội dung). Finding vẫn giữ; `legal_basis` Bất lợi được phép rỗng.
    """
    refs: list[LegalRef] = []
    provenance = ctx.tool_ctx.provenance
    signed_date = ctx.tool_ctx.signed_date
    for law, article in pairs:
        norm_law = normalize_law(law)
        norm_article = normalize_article(article)
        cached = provenance.get((norm_law, norm_article))
        if not (isinstance(cached, Article) and _article_effective(cached, signed_date)):
            # căn cứ chưa kiểm chứng qua `get_article` hoặc không còn hiệu lực -> bỏ (CLAUDE.md §7)
            _trace_guardrail(ctx, "unverified_basis", dropped=1)
            continue
        label = cached.label or f"Điều {norm_article} {norm_law}"
        refs.append(LegalRef(law=norm_law, article=norm_article, label=label))
    return refs


def _finding_from_rule_hit(
    ctx: RunContext, hit: RuleHit, clause: Clause, parties: list[Party]
) -> Finding | None:
    """Dựng `Finding(source="rule", ...)`; schema sai / vai trò không khớp -> bỏ + trace."""
    group = hit.group
    if group not in _UNFAVORABLE_GROUPS:
        _trace_guardrail(ctx, "invalid_rule_group", rule_id=hit.rule_id)
        return None
    disadvantaged = _disadvantaged_ids(hit, parties)
    if not disadvantaged:
        # có vai trò mà không bên nào khớp -> bỏ hit (không kèm nội dung)
        _trace_guardrail(ctx, "disadvantaged_role_unmatched", rule_id=hit.rule_id)
        return None
    quote = clause.text[hit.quote_start : hit.quote_end]
    legal_basis = _legal_refs(ctx, [(law, article) for law, article in hit.legal_basis])
    try:
        return Finding(
            id=ctx.next_finding_id(),
            category="unfavorable",
            group=cast(UnfavorableGroup, group),
            severity=hit.severity,
            title=hit.title,
            clause_id=clause.id,
            location=clause.label or _DEFAULT_LOCATION,
            quote=quote,
            legal_basis=legal_basis,
            disadvantaged_parties=disadvantaged,
            explanation=hit.explanation,
            suggestion=hit.suggestion,
            confidence=hit.confidence,
            source="rule",
            rule_id=hit.rule_id,
        )
    except ValidationError:
        _trace_guardrail(ctx, "invalid_finding", rule_id=hit.rule_id)
        return None


# ---------------------------------------------------------------------------
# Bước 3–4: lô batch_size + `run_tool_loop` -> finding source="llm"
# ---------------------------------------------------------------------------


def _clauses_for_batch(batch: list[PlanItem], clauses_by_id: dict[str, Clause]) -> list[Clause]:
    """Clause của lô (theo `clause_ids`, giữ thứ tự, dedup, bỏ id không có)."""
    ordered: list[Clause] = []
    seen: set[str] = set()
    for item in batch:
        for clause_id in item.clause_ids:
            if clause_id in seen:
                continue
            clause = clauses_by_id.get(clause_id)
            if clause is None:
                continue
            seen.add(clause_id)
            ordered.append(clause)
    return ordered


def _party_rows(parties: list[Party]) -> list[dict[str, str]]:
    """Danh sách bên (`id`, `name`, `role_code`) cho LLM."""
    return [
        {"id": party.id, "name": party.name, "role_code": party.role_code}
        for party in parties
    ]


def _rule_rows(batch_clause_ids: list[str], rule_hits: list[RuleHit]) -> list[dict[str, str]]:
    """`RuleHit` của các clause trong lô; chỉ `rule_id`, `group`, `title`."""
    batch = set(batch_clause_ids)
    return [
        {"rule_id": hit.rule_id, "group": hit.group, "title": hit.title}
        for hit in rule_hits
        if hit.clause_id in batch
    ]


def _illegal_rows(ctx: RunContext, batch_set: set[str]) -> list[dict[str, str]]:
    """Finding Sai luật của các clause trong lô (`id`, `title`); không lặp lại vấn đề."""
    return [
        {"id": finding.id, "title": finding.title}
        for finding in ctx.findings.values()
        if finding.category == "illegal" and finding.clause_id in batch_set
    ]


def _build_user_message(
    ctx: RunContext,
    meta: Metadata,
    parties: list[Party],
    batch_clauses: list[Clause],
    batch_clause_ids: list[str],
    batch_set: set[str],
    rule_hits: list[RuleHit],
) -> str:
    sections = [
        "## Metadata\n" + json.dumps(_metadata_for_prompt(meta), ensure_ascii=False),
        "## Nội dung điều khoản\n" + wrap_clauses(batch_clauses),
        "## Các bên\n" + json.dumps(_party_rows(parties), ensure_ascii=False),
        "## Finding Sai luật trong lô\n"
        + json.dumps(_illegal_rows(ctx, batch_set), ensure_ascii=False),
        "## Kết quả quy tắc (RuleHit)\n"
        + json.dumps(_rule_rows(batch_clause_ids, rule_hits), ensure_ascii=False),
    ]
    return "\n\n".join(sections)


def _finding_from_candidate(
    ctx: RunContext, candidate: CandidateUnfavorable, clause: Clause
) -> Finding | None:
    """Dựng `Finding(source="llm", confidence="medium")`; schema sai -> bỏ + trace."""
    pairs = [(basis.law, basis.article) for basis in candidate.legal_basis]
    try:
        return Finding(
            id=ctx.next_finding_id(),
            category="unfavorable",
            group=candidate.group,
            severity=candidate.severity,
            title=candidate.title,
            clause_id=clause.id,
            location=clause.label or _DEFAULT_LOCATION,
            quote=candidate.quote,
            legal_basis=_legal_refs(ctx, pairs),
            disadvantaged_parties=list(candidate.disadvantaged_parties),
            explanation=candidate.explanation,
            suggestion=candidate.suggestion,
            confidence="medium",
            source="llm",
            rule_id=None,
        )
    except ValidationError:
        _trace_guardrail(ctx, "invalid_finding", clause_id=clause.id)
        return None


async def _run_batch(
    ctx: RunContext,
    meta: Metadata,
    parties: list[Party],
    batch: list[PlanItem],
    clauses_by_id: dict[str, Clause],
    rule_hits: list[RuleHit],
    system: RenderedPrompt,
) -> tuple[int, str]:
    """Chạy một lô; trả `(n_llm_emitted, status)`. Không ném `LLMUnavailable`."""
    batch_clauses = _clauses_for_batch(batch, clauses_by_id)
    batch_clause_ids = [clause.id for clause in batch_clauses]
    batch_set = set(batch_clause_ids)

    user = _build_user_message(
        ctx, meta, parties, batch_clauses, batch_clause_ids, batch_set, rule_hits
    )

    loop = await run_tool_loop(
        llm=ctx.deps.llm,
        purpose=B4_PURPOSE,
        system=system,
        user=user,
        runner=ctx.runner,
        step="B4",
        allowed=B4_LOOP_ALLOWED,
        result_model=B4Out,
        cfg=ctx.budget.cfg,
        origin=ctx.inp.content_origin,
    )

    n_llm = 0
    if loop.result is not None:
        for candidate in loop.result.findings:
            # bỏ candidate có `clause_id` ngoài lô
            if candidate.clause_id not in batch_set:
                _trace_guardrail(ctx, "clause_outside_batch", clause_id=candidate.clause_id)
                continue
            clause = clauses_by_id.get(candidate.clause_id)
            if clause is None:
                _trace_guardrail(ctx, "clause_outside_batch", clause_id=candidate.clause_id)
                continue
            finding = _finding_from_candidate(ctx, candidate, clause)
            if finding is None:
                continue
            _emit_finding(ctx, finding)
            n_llm += 1

    if loop.stopped == "llm_error":
        return n_llm, "llm_error"
    if loop.stopped == "budget":
        return n_llm, "budget"
    return n_llm, "ok"


# ---------------------------------------------------------------------------
# B4
# ---------------------------------------------------------------------------


async def run_b4(ctx: RunContext, b1: B1Result, plan: Plan) -> None:
    """Chạy B4; finding nằm trong `ctx.findings` và đã phát. Không ném `LLMUnavailable`."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()

    n_checklist = 0
    n_other = 0

    async with ctx.step("B4"):
        meta = b1.metadata
        clauses_by_id = {clause.id: clause for clause in b1.clauses}
        parties = list(meta.parties)

        # -- bước 1: checklist (code) --------------------------------------
        for finding in await _checklist_findings(ctx, parties, b1.topics):
            _emit_finding(ctx, finding)
            n_checklist += 1

        # -- bước 2: `run_rules(unfavorable)` (code, dùng facts của B3) ----
        rule_hits = await _run_unfavorable_rules(ctx)
        for hit in rule_hits:
            clause = clauses_by_id.get(hit.clause_id)
            if clause is None:
                _trace_guardrail(ctx, "unknown_clause", rule_id=hit.rule_id)
                continue
            rule_finding = _finding_from_rule_hit(ctx, hit, clause, parties)
            if rule_finding is None:
                continue
            _emit_finding(ctx, rule_finding)
            n_other += 1

        # -- mục kế hoạch có `unfavorable` ---------------------------------
        unfavorable_items = [item for item in plan.items if "unfavorable" in item.checks]

        # -- bước 3–4: lô `batch_size`, không ném khi lô lỗi --------------
        system = ctx.deps.prompts.system_for(B4_PROMPT_ID, meta.contract_type)
        batch_size = max(1, ctx.budget.cfg.batch_size)
        batches = [
            unfavorable_items[i : i + batch_size]
            for i in range(0, len(unfavorable_items), batch_size)
        ]
        stop = False
        for batch in batches:
            if stop:
                break
            emitted, status = await _run_batch(
                ctx, meta, parties, batch, clauses_by_id, rule_hits, system
            )
            n_other += emitted
            if status == "llm_error":
                # lô bị bỏ; chạy lô tiếp; `incomplete: true`
                ctx.incomplete_reasons.append(BATCH_FAILED_REASON)
            elif status == "budget":
                # hết ngân sách; dừng các lô còn lại
                ctx.incomplete_reasons.append(BUDGET_EXHAUSTED_REASON)
                stop = True

        # chỉ số liệu; KHÔNG chứa quote/explanation/nội dung hợp đồng
        ctx.step_summary = f"{n_checklist} điều khoản thiếu, {n_other} điểm bất lợi"


__all__ = [
    "B4Out",
    "B4_ALLOWED",
    "B4_LOOP_ALLOWED",
    "CandidateLegalBasis",
    "CandidateUnfavorable",
    "run_b4",
]
