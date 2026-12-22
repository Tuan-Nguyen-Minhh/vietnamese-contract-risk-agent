"""B3 — Sai luật (spec agent §7.3, plan agent Task 15).

Thứ tự bắt buộc:

1. **Quy tắc (code):** `run_rules(category="illegal")` do code gọi. Trong tool:
   `prepare_facts` → `accept_llm_facts(prep, clauses, [])` → `run(..., facts)`; `FactSet`
   lưu vào `ctx.tool_ctx.facts` cho B4. Mỗi `RuleHit`: `get_article` cho từng căn cứ
   (code gọi); dựng `Finding(source="rule", confidence=hit.confidence,
   quote=clause.text[quote_start:quote_end], explanation=hit.explanation,
   suggestion=hit.suggestion)` rồi phát. `label` căn cứ lấy từ `Article.label`, không
   tìm thấy thì `"Điều {article} {law}"`. **Kết quả định lượng do code quyết; LLM không
   được tạo finding L1.**
2. **Tìm sẵn luật (code):** mỗi clause trong mục kế hoạch có `illegal`: `search_law`
   `query=clause.text[:500]`, `clause_label=clause.label`. Kết quả là gợi ý cho LLM.
3. **Vòng lặp tool use (LLM):** lô `batch_size` mục;
   `run_tool_loop(purpose="b3.loop", allowed={"search_law","get_article"},
   result_model=B3Out)`. User message gồm `wrap_clauses(clause của lô)`, gợi ý luật
   (`law`, `article`, `label`, `snippet`), `RuleHit` của các clause này (chỉ `rule_id`,
   `group`, `title`).
4. Bỏ candidate `group == "L1"` (trace `guardrail`, `check="llm_l1"`); bỏ candidate có
   `clause_id` ngoài lô. Còn lại dựng `Finding(source="llm", confidence="medium")`, lưu
   `fallback` vào `ctx.fallbacks[id]`, phát.
5. `stopped == "llm_error"` -> thêm `"batch_failed"` vào `ctx.incomplete_reasons`, chạy
   lô tiếp. `stopped == "budget"` -> thêm `"budget_exhausted"`, dừng các lô còn lại.

`step_finished.summary`: `"{n_rule} lỗi từ quy tắc, {n_llm} lỗi nghi ngờ"` — chỉ số
liệu. **Không bao giờ** đưa `quote`/`explanation`/nội dung hợp đồng vào trace, log,
summary hay `args_summary`. `run_b3` không ném `LLMUnavailable`.
"""

from __future__ import annotations

import json
from typing import cast

from pydantic import BaseModel, ValidationError, field_validator

from src.agent.context import Fallback, RunContext
from src.agent.loop import run_tool_loop
from src.agent.steps.b1 import B1Result
from src.agent.steps.b2 import Plan, PlanItem
from src.domain.types import Clause, IllegalGroup, LegalRef, Metadata
from src.guardrails.wrap import wrap_clauses
from src.prompts.loader import RenderedPrompt
from src.report.schema import Finding
from src.retrieval.store import Article, ArticleHit, normalize_article, normalize_law
from src.rules_engine.models import RuleHit
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW, GetArticleOutput, SearchLawOutput
from src.tools.rule_tools import RUN_RULES, RunRulesOutput

#: `run_rules` (code) + tra cứu luật (LLM + code). LLM chỉ được `search_law`/`get_article`.
B3_ALLOWED: frozenset[str] = frozenset({"search_law", "get_article", "run_rules"})
B3_LOOP_ALLOWED: frozenset[str] = frozenset({"search_law", "get_article"})

#: `purpose` LLM (`b3.loop`) và id prompt (`b3_loop`) — hai chuỗi khác nhau.
B3_PURPOSE = "b3.loop"
B3_PROMPT_ID = "b3_loop"

#: `query=clause.text[:500]`; `SEARCH_LAW` giới hạn `max_length=500`.
QUERY_MAX_CHARS = 500
#: Cắt bớt gợi ý luật mỗi lô để tránh vượt trần payload/TPM (ví dụ Groq 413).
HINT_SNIPPET_MAX_CHARS = 350
HINT_MAX_ROWS_PER_BATCH = 8

BATCH_FAILED_REASON = "batch_failed"
BUDGET_EXHAUSTED_REASON = "budget_exhausted"
FACTS_PARTIAL_REASON = "facts_partial"

_DEFAULT_LOCATION = "Toàn hợp đồng"
_ILLEGAL_GROUPS: frozenset[str] = frozenset({"L1", "L2", "L3", "L4", "L5"})

# không bao giờ ghi các khóa này vào trace (CLAUDE.md §7)
_FORBIDDEN_TRACE_FIELDS = frozenset(
    {"text", "content", "prompt", "quote", "query", "messages", "explanation"}
)

# Tool tiêu thụ (đăng ký trong `ToolRunner` ở nơi dựng `RunContext`; B3 gọi theo tên + type).
_CONSUMES = (SEARCH_LAW.name, GET_ARTICLE.name, RUN_RULES.name)


class CandidateLegalBasis(BaseModel):
    """Căn cứ pháp lý LLM đưa: số hiệu văn bản + số điều (chưa có `label`; code điền)."""

    law: str
    article: str


class CandidateIllegal(BaseModel):
    """Một candidate Sai luật LLM trả ở cuối vòng lặp (spec §7.3, plan Task 15).

    `group` chỉ L1–L5 ở schema; code bỏ `group == "L1"` (CLAUDE.md §7) và `clause_id`
    ngoài lô. `fallback` (nhóm Bất lợi + bên chịu thiệt + mức) dùng khi B5 hạ cấp;
    `null` khi không có.
    """

    clause_id: str
    group: IllegalGroup
    title: str
    quote: str
    legal_basis: list[CandidateLegalBasis]
    explanation: str
    suggestion: str
    fallback: Fallback | None = None

    @field_validator("fallback", mode="before")
    @classmethod
    def _empty_fallback_to_none(cls, value: object) -> object:
        """`fallback` rỗng (`{}`, `[]`, `""`, `"null"`, null) -> `None` (không có hạ cấp)."""
        if value is None:
            return None
        if isinstance(value, str) and value.strip().lower() in ("", "null", "none"):
            return None
        if isinstance(value, (list, tuple)) and len(value) == 0:
            return None
        if isinstance(value, dict) and len(value) == 0:
            return None
        return value


class B3Out(BaseModel):
    """Đầu ra cuối vòng lặp B3."""

    findings: list[CandidateIllegal]


# ---------------------------------------------------------------------------
# Helpers nội bộ (không lộ nội dung vào trace/log)
# ---------------------------------------------------------------------------


def _trace_guardrail(ctx: RunContext, check: str, **fields: object) -> None:
    """Ghi trace `guardrail`; không bao giờ kèm `quote`/`explanation`/nội dung."""
    safe = {k: v for k, v in fields.items() if k not in _FORBIDDEN_TRACE_FIELDS}
    ctx.deps.trace.record("guardrail", check=check, step="B3", **safe)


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
# Bước 1: `run_rules(illegal)` do code gọi -> finding source="rule"
# ---------------------------------------------------------------------------


async def _run_illegal_rules(ctx: RunContext) -> list[RuleHit]:
    """Gọi tool `run_rules` `category="illegal"`; trả `RuleHit` (rỗng nếu lỗi).

    `facts_partial` (`b3.extract` không dùng được) thì thêm lý do vào `incomplete_reasons`.
    """
    outcome = await ctx.runner.run(
        "run_rules",
        {"category": "illegal"},
        step="B3",
        by="code",
        allowed=B3_ALLOWED,
    )
    if not outcome.ok or not isinstance(outcome.output, RunRulesOutput):
        return []
    if outcome.output.facts_partial and FACTS_PARTIAL_REASON not in ctx.incomplete_reasons:
        ctx.incomplete_reasons.append(FACTS_PARTIAL_REASON)
    return list(outcome.output.hits)


async def _article_label(ctx: RunContext, law: str, article: str) -> str:
    """`label` căn cứ từ `Article.label`; `get_article` (code gọi).

Không tìm thấy -> `"Điều {article} {law}"`.
"""
    norm_law = normalize_law(law)
    norm_article = normalize_article(article)
    fallback_label = f"Điều {norm_article} {norm_law}"
    outcome = await ctx.runner.run(
        "get_article",
        {"law": norm_law, "article": norm_article},
        step="B3",
        by="code",
        allowed=B3_ALLOWED,
    )
    if (
        outcome.ok
        and isinstance(outcome.output, GetArticleOutput)
        and outcome.output.found
        and isinstance(outcome.output.article, Article)
    ):
        return outcome.output.article.label
    return fallback_label


async def _finding_from_rule_hit(ctx: RunContext, hit: RuleHit, clause: Clause) -> Finding | None:
    """Dựng `Finding(source="rule", ...)`; `quote=clause.text[quote_start:quote_end]`."""
    quote = clause.text[hit.quote_start : hit.quote_end]
    legal_basis: list[LegalRef] = []
    for law, article in hit.legal_basis:
        norm_law = normalize_law(law)
        norm_article = normalize_article(article)
        label = await _article_label(ctx, norm_law, norm_article)
        legal_basis.append(LegalRef(law=norm_law, article=norm_article, label=label))

    group = hit.group
    if group not in _ILLEGAL_GROUPS:
        _trace_guardrail(ctx, "invalid_rule_group", rule_id=hit.rule_id)
        return None

    try:
        return Finding(
            id=ctx.next_finding_id(),
            category="illegal",
            group=cast(IllegalGroup, group),
            severity="critical",
            title=hit.title,
            clause_id=clause.id,
            location=clause.label or _DEFAULT_LOCATION,
            quote=quote,
            legal_basis=legal_basis,
            disadvantaged_parties=[],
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
# Bước 2: tìm sẵn luật (`search_law` do code gọi) -> gợi ý cho LLM
# ---------------------------------------------------------------------------


async def _collect_law_hints(
    ctx: RunContext, items: list[PlanItem], clauses_by_id: dict[str, Clause]
) -> dict[str, list[ArticleHit]]:
    """Với mỗi clause trong mục kế hoạch có `illegal`, `search_law` top-k (code gọi)."""
    hints: dict[str, list[ArticleHit]] = {}
    search_k = ctx.deps.config.search_k
    seen: set[str] = set()
    targets: list[tuple[str, Clause]] = []
    for item in items:
        for clause_id in item.clause_ids:
            if clause_id in seen:
                continue
            clause = clauses_by_id.get(clause_id)
            if clause is None:
                continue
            seen.add(clause_id)
            targets.append((clause_id, clause))

    store = getattr(ctx.tool_ctx.deps, "law_store", None) or getattr(ctx.deps, "law_store", None)
    prewarm = getattr(store, "prewarm_queries", None)
    if callable(prewarm) and targets:
        await prewarm([clause.text[:QUERY_MAX_CHARS] for _, clause in targets])

    for clause_id, clause in targets:
        outcome = await ctx.runner.run(
            "search_law",
            {
                "query": clause.text[:QUERY_MAX_CHARS],
                "k": search_k,
                "clause_label": clause.label,
            },
            step="B3",
            by="code",
            allowed=B3_ALLOWED,
        )
        if outcome.ok and isinstance(outcome.output, SearchLawOutput):
            hints[clause_id] = list(outcome.output.hits)
        else:
            hints[clause_id] = []
    return hints


# ---------------------------------------------------------------------------
# Bước 3–4: lô batch_size + `run_tool_loop` -> finding source="llm"
# ---------------------------------------------------------------------------


def _hint_rows(
    batch_clause_ids: list[str], hints: dict[str, list[ArticleHit]]
) -> list[dict[str, str]]:
    """Gợi ý luật `(law, article, label, snippet)`, dedup và giới hạn kích thước mỗi lô."""
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    # Lấy theo vòng rank (hit #1 mỗi clause trước) để không bỏ sót clause sau.
    max_depth = max((len(hints.get(cid, [])) for cid in batch_clause_ids), default=0)
    for rank in range(max_depth):
        for clause_id in batch_clause_ids:
            clause_hits = hints.get(clause_id, [])
            if rank >= len(clause_hits):
                continue
            hit = clause_hits[rank]
            key = (hit.law, hit.article)
            if key in seen:
                continue
            seen.add(key)
            snippet = hit.snippet
            if len(snippet) > HINT_SNIPPET_MAX_CHARS:
                snippet = snippet[:HINT_SNIPPET_MAX_CHARS].rstrip() + "…"
            rows.append(
                {"law": hit.law, "article": hit.article, "label": hit.label, "snippet": snippet}
            )
            if len(rows) >= HINT_MAX_ROWS_PER_BATCH:
                return rows
    return rows


def _rule_rows(batch_clause_ids: list[str], rule_hits: list[RuleHit]) -> list[dict[str, str]]:
    """`RuleHit` của các clause trong lô; chỉ `rule_id`, `group`, `title`."""
    batch = set(batch_clause_ids)
    return [
        {"rule_id": hit.rule_id, "group": hit.group, "title": hit.title}
        for hit in rule_hits
        if hit.clause_id in batch
    ]


def _build_user_message(
    meta: Metadata,
    batch_clauses: list[Clause],
    hint_rows: list[dict[str, str]],
    rule_rows: list[dict[str, str]],
) -> str:
    sections = [
        "## Metadata\n" + json.dumps(_metadata_for_prompt(meta), ensure_ascii=False),
        "## Nội dung điều khoản\n" + wrap_clauses(batch_clauses),
        "## Gợi ý luật\n" + json.dumps(hint_rows, ensure_ascii=False),
        "## Kết quả quy tắc (RuleHit)\n" + json.dumps(rule_rows, ensure_ascii=False),
    ]
    return "\n\n".join(sections)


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


def _legal_refs_for_llm(ctx: RunContext, candidate: CandidateIllegal) -> list[LegalRef]:
    """`LegalRef` từ `{law, article}`; `label` từ `Article.label` (provenance) hoặc fallback."""
    refs: list[LegalRef] = []
    provenance = ctx.tool_ctx.provenance
    for basis in candidate.legal_basis:
        norm_law = normalize_law(basis.law)
        norm_article = normalize_article(basis.article)
        label = f"Điều {norm_article} {norm_law}"
        cached = provenance.get((norm_law, norm_article))
        if isinstance(cached, Article) and cached.label:
            label = cached.label
        refs.append(LegalRef(law=norm_law, article=norm_article, label=label))
    return refs


def _finding_from_candidate(
    ctx: RunContext, candidate: CandidateIllegal, clause: Clause
) -> Finding | None:
    """Dựng `Finding(source="llm", confidence="medium")`; schema sai -> bỏ + trace."""
    try:
        return Finding(
            id=ctx.next_finding_id(),
            category="illegal",
            group=candidate.group,
            severity="critical",
            title=candidate.title,
            clause_id=clause.id,
            location=clause.label or _DEFAULT_LOCATION,
            quote=candidate.quote,
            legal_basis=_legal_refs_for_llm(ctx, candidate),
            disadvantaged_parties=[],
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
    b1: B1Result,
    batch: list[PlanItem],
    clauses_by_id: dict[str, Clause],
    hints: dict[str, list[ArticleHit]],
    rule_hits: list[RuleHit],
    system: RenderedPrompt,
) -> tuple[int, str]:
    """Chạy một lô; trả `(n_llm_emitted, status)`. Không ném `LLMUnavailable`."""
    batch_clauses = _clauses_for_batch(batch, clauses_by_id)
    batch_clause_ids = [clause.id for clause in batch_clauses]
    batch_clause_set = set(batch_clause_ids)

    user = _build_user_message(
        b1.metadata,
        batch_clauses,
        _hint_rows(batch_clause_ids, hints),
        _rule_rows(batch_clause_ids, rule_hits),
    )

    loop = await run_tool_loop(
        llm=ctx.deps.llm,
        purpose=B3_PURPOSE,
        system=system,
        user=user,
        runner=ctx.runner,
        step="B3",
        allowed=B3_LOOP_ALLOWED,
        result_model=B3Out,
        cfg=ctx.budget.cfg,
        origin=ctx.inp.content_origin,
    )

    n_llm = 0
    if loop.result is not None:
        for candidate in loop.result.findings:
            # bỏ candidate `group == "L1"` (CLAUDE.md §7; LLM không tạo L1)
            if candidate.group == "L1":
                _trace_guardrail(ctx, "llm_l1", clause_id=candidate.clause_id)
                continue
            # bỏ candidate có `clause_id` ngoài lô
            if candidate.clause_id not in batch_clause_set:
                _trace_guardrail(ctx, "clause_outside_batch", clause_id=candidate.clause_id)
                continue
            clause = clauses_by_id.get(candidate.clause_id)
            if clause is None:
                _trace_guardrail(ctx, "clause_outside_batch", clause_id=candidate.clause_id)
                continue
            finding = _finding_from_candidate(ctx, candidate, clause)
            if finding is None:
                continue
            if candidate.fallback is not None:
                ctx.fallbacks[finding.id] = candidate.fallback
            _emit_finding(ctx, finding)
            n_llm += 1

    if loop.stopped == "llm_error":
        return n_llm, "llm_error"
    if loop.stopped == "budget":
        return n_llm, "budget"
    return n_llm, "ok"


# ---------------------------------------------------------------------------
# B3
# ---------------------------------------------------------------------------


async def run_b3(ctx: RunContext, b1: B1Result, plan: Plan) -> None:
    """Chạy B3; finding nằm trong `ctx.findings` và đã phát. Không ném `LLMUnavailable`."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()

    n_rule = 0
    n_llm = 0

    async with ctx.step("B3"):
        meta = b1.metadata
        clauses_by_id = {clause.id: clause for clause in b1.clauses}

        # -- bước 1: quy tắc (code) ---------------------------------------
        rule_hits = await _run_illegal_rules(ctx)
        for hit in rule_hits:
            clause = clauses_by_id.get(hit.clause_id)
            if clause is None:
                _trace_guardrail(ctx, "unknown_clause", rule_id=hit.rule_id)
                continue
            finding = await _finding_from_rule_hit(ctx, hit, clause)
            if finding is None:
                continue
            _emit_finding(ctx, finding)
            n_rule += 1

        # -- mục kế hoạch có `illegal` ------------------------------------
        illegal_items = [item for item in plan.items if "illegal" in item.checks]

        # -- bước 2: tìm sẵn luật (code) ----------------------------------
        hints = await _collect_law_hints(ctx, illegal_items, clauses_by_id)

        # -- bước 3–5: lô `batch_size`, không ném khi lô lỗi --------------
        system = ctx.deps.prompts.system_for(B3_PROMPT_ID, meta.contract_type)
        batch_size = max(1, ctx.budget.cfg.batch_size)
        batches = [
            illegal_items[i : i + batch_size] for i in range(0, len(illegal_items), batch_size)
        ]
        stop = False
        for batch in batches:
            if stop:
                break
            emitted, status = await _run_batch(
                ctx, b1, batch, clauses_by_id, hints, rule_hits, system
            )
            n_llm += emitted
            if status == "llm_error":
                # lô bị bỏ; chạy lô tiếp; `incomplete: true`
                ctx.incomplete_reasons.append(BATCH_FAILED_REASON)
            elif status == "budget":
                # hết ngân sách; dừng các lô còn lại
                ctx.incomplete_reasons.append(BUDGET_EXHAUSTED_REASON)
                stop = True

        # chỉ số liệu; KHÔNG chứa quote/explanation/nội dung hợp đồng
        ctx.step_summary = f"{n_rule} lỗi từ quy tắc, {n_llm} lỗi nghi ngờ"


__all__ = [
    "B3Out",
    "B3_ALLOWED",
    "B3_LOOP_ALLOWED",
    "CandidateIllegal",
    "CandidateLegalBasis",
    "run_b3",
]
