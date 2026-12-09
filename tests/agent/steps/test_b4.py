"""Test B4 (plan agent Task 16): kiểm tra Bất lợi."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import (
    AgentConfig,
    AgentDeps,
    ContractSource,
    RunContext,
    RunInput,
)
from src.agent.events import Emitter, ListSink
from src.agent.steps.b1 import B1Result
from src.agent.steps.b2 import Plan, PlanItem
from src.agent.steps.b4 import B4Out, CandidateUnfavorable, run_b4
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Clause, LegalRef, Metadata, Party
from src.llm.client import LLMUnavailable
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.report.schema import Finding
from src.retrieval.store import Article, InMemoryLawStore
from src.rules_engine.checklists import ChecklistItem, StubChecklists
from src.rules_engine.engine import StubRulesEngine, _StubRule
from src.rules_engine.models import FactSet, RuleCategory
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner
from src.tools.rule_tools import GET_CHECKLIST, RUN_RULES

UPLOAD_DATE = date(2026, 3, 20)
SIGNED_DATE = date(2026, 3, 15)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"

CLAUSE_TEXT = "Khi giao hàng chậm, Bên bán phạt 15% giá trị hợp đồng."

CLAUSE = Clause(
    id="c1",
    label="Điều 1, khoản 1",
    heading="Phạt vi phạm",
    text=CLAUSE_TEXT,
    start=0,
    end=len(CLAUSE_TEXT),
)

PARTY_NAME_1 = "Công ty Cổ phần Bắc Nam (giả)"
PARTY_NAME_2 = "Công ty TNHH Minh Anh (giả)"


def _metadata() -> Metadata:
    return Metadata(
        contract_type="mua_ban_hang_hoa",
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán hàng hóa",
        signed_date=SIGNED_DATE,
        value=None,
        parties=[
            Party(id="p1", name=PARTY_NAME_1, role_code="ben_ban", is_user=False),
            Party(id="p2", name=PARTY_NAME_2, role_code="ben_mua", is_user=True),
        ],
        user_party="ben_mua",
    )


def _b1(topics: dict[str, list[str]] | None = None) -> B1Result:
    return B1Result(
        contract=ContractText(text=CLAUSE_TEXT, pages=None, chars=len(CLAUSE_TEXT), ocr_used=False),
        clauses=[CLAUSE],
        metadata=_metadata(),
        assumptions=[],
        topics=topics if topics is not None else {"c1": ["phat_vi_pham"]},
    )


def _plan_unfavorable() -> Plan:
    return Plan(
        items=[PlanItem(clause_ids=["c1"], checks=["unfavorable"], reason="phạt")],
        prefer_laws=[],
    )


def _plan_empty() -> Plan:
    return Plan(items=[], prefer_laws=[])


def make_ctx(
    llm: FakeLLM,
    *,
    rules_engine: StubRulesEngine | None = None,
    checklists: StubChecklists | None = None,
    batch_size: int = 3,
    facts: object = None,
) -> tuple[RunContext, ListSink, MemoryTraceSink]:
    sink = ListSink()
    emitter = Emitter(run_id="run-test", sink=sink)
    cfg = BudgetConfig(batch_size=batch_size)
    budget = Budget(cfg=cfg, clock=lambda: 0.0)
    trace = MemoryTraceSink()
    metadata = _metadata()
    tool_ctx = ToolContext(
        signed_date=SIGNED_DATE,
        contract_text=CLAUSE_TEXT,
        clauses=[CLAUSE],
        topics={"c1": ["phat_vi_pham"]},
        metadata=metadata,
        provenance={},
        facts=facts,
    )
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore.load(FIXTURES / "laws" / "fake_laws.yaml"),
        rules_engine=rules_engine if rules_engine is not None else StubRulesEngine(rules=[]),
        checklists=checklists if checklists is not None else StubChecklists(items=[]),
        trace=trace,
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=AgentConfig(budget=cfg),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    tool_ctx.deps = deps
    runner = ToolRunner(
        specs=[SEARCH_LAW, GET_ARTICLE, RUN_RULES, GET_CHECKLIST],
        ctx=tool_ctx,
        emitter=emitter,
        budget=budget,
        trace=trace,
    )
    inp = RunInput(
        run_id="run-test",
        kind="initial",
        contract=ContractSource(text=CLAUSE_TEXT),
        content_origin="sample",
        role="ben_mua",
        upload_date=UPLOAD_DATE,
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
    return ctx, sink, trace


def _valid_candidate() -> dict[str, object]:
    return {
        "clause_id": "c1",
        "group": "B1",
        "severity": "medium",
        "title": "Mức phạt 15% quá cao",
        "quote": "phạt 15% giá trị hợp đồng",
        "disadvantaged_parties": ["p1"],
        "legal_basis": [],
        "explanation": "Bên mua chịu thiệt.",
        "suggestion": "Hạ mức phạt.",
    }


# ---------------------------------------------------------------------------
# 1. Checklist (code): topic thiếu -> finding B2, quote null, source=checklist
# ---------------------------------------------------------------------------


async def test_checklist_missing_topic_creates_b2_finding_without_quote() -> None:
    checklists = StubChecklists(
        items=[
            (
                "mua_ban_hang_hoa",
                "ben_mua",
                ChecklistItem(
                    topic="bat_kha_khang",
                    title="Điều khoản bất khả kháng",
                    severity="medium",
                    why="Bên mua cần được bảo vệ khi có bất khả kháng.",
                    suggestion="Bổ sung điều khoản bất khả kháng.",
                ),
            )
        ]
    )
    ctx, sink, _trace = make_ctx(FakeLLM(script={}), checklists=checklists)

    # không clause nào mang nhãn `bat_kha_khang`
    await run_b4(ctx, _b1(topics={"c1": ["phat_vi_pham"]}), _plan_empty())

    findings = list(ctx.findings.values())
    assert len(findings) == 1
    finding = findings[0]
    assert finding.category == "unfavorable"
    assert finding.group == "B2"
    assert finding.source == "checklist"
    assert finding.rule_id == "checklist:bat_kha_khang"
    assert finding.confidence == "medium"
    assert finding.clause_id is None
    assert finding.quote is None
    assert finding.location == "Toàn hợp đồng"
    assert finding.title == "Thiếu điều khoản: Điều khoản bất khả kháng"
    assert finding.disadvantaged_parties == ["p2"]  # bên có vai trò ben_mua
    assert finding.severity == "medium"
    assert finding.explanation == "Bên mua cần được bảo vệ khi có bất khả kháng."
    assert finding.suggestion == "Bổ sung điều khoản bất khả kháng."
    assert finding.legal_basis == []
    # `get_checklist` gọi cho mỗi bên (2 bên)
    checklist_calls = [
        e
        for e in sink.events
        if e.event == "tool_call" and e.data.get("tool") == "get_checklist"
    ]
    assert len(checklist_calls) == 2
    assert all(e.data.get("by") == "code" for e in checklist_calls)


async def test_checklist_topic_present_anywhere_not_missing() -> None:
    checklists = StubChecklists(
        items=[
            (
                "mua_ban_hang_hoa",
                "ben_mua",
                ChecklistItem(
                    topic="bat_kha_khang",
                    title="Điều khoản bất khả kháng",
                    severity="low",
                    why="w",
                    suggestion="s",
                ),
            )
        ]
    )
    ctx, _sink, _trace = make_ctx(FakeLLM(script={}), checklists=checklists)

    await run_b4(ctx, _b1(topics={"c1": ["bat_kha_khang"]}), _plan_empty())

    assert [f for f in ctx.findings.values() if f.source == "checklist"] == []


# ---------------------------------------------------------------------------
# 2. `run_rules(unfavorable)` -> finding source="rule"; dùng lại facts của B3
# ---------------------------------------------------------------------------


def _unfavorable_rule(**overrides: object) -> _StubRule:
    base: dict[str, object] = {
        "id": "TEST-UNFAV",
        "category": "unfavorable",
        "group": "B1",
        "title": "Mức phạt quá cao (quy tắc giả)",
        "description": "Mô tả giả.",
        "pattern": "15%",
        "severity": "medium",
        "suggestion": "Hạ mức phạt.",
        "legal_basis": [],
        "basis_kind": "default",
        "effective_from": date.min,
        "effective_to": None,
        "disadvantaged_role": None,
        "measured": {},
    }
    base.update(overrides)
    return _StubRule(**base)  # type: ignore[arg-type]


async def test_unfavorable_rule_hit_creates_rule_finding_for_all_parties() -> None:
    engine = StubRulesEngine(rules=[_unfavorable_rule()])
    ctx, _sink, _trace = make_ctx(FakeLLM(script={}), rules_engine=engine)

    await run_b4(ctx, _b1(), _plan_empty())

    rule_findings = [f for f in ctx.findings.values() if f.source == "rule"]
    assert len(rule_findings) == 1
    finding = rule_findings[0]
    assert finding.category == "unfavorable"
    assert finding.group == "B1"
    assert finding.severity == "medium"
    assert finding.confidence == "high"
    assert finding.rule_id == "TEST-UNFAV"
    assert finding.clause_id == "c1"
    assert finding.quote is not None and "15%" in finding.quote
    # `disadvantaged_role=None` -> mọi bên
    assert sorted(finding.disadvantaged_parties) == ["p1", "p2"]
    assert finding.explanation == "Mô tả giả."


async def test_disadvantaged_role_maps_to_party_id() -> None:
    engine = StubRulesEngine(rules=[_unfavorable_rule(disadvantaged_role="ben_mua")])
    ctx, _sink, _trace = make_ctx(FakeLLM(script={}), rules_engine=engine)

    await run_b4(ctx, _b1(), _plan_empty())

    rule_findings = [f for f in ctx.findings.values() if f.source == "rule"]
    assert len(rule_findings) == 1
    assert rule_findings[0].disadvantaged_parties == ["p2"]


async def test_unmatched_disadvantaged_role_hit_is_dropped_with_trace() -> None:
    # vai trò có mã nhưng không bên nào khớp -> bỏ hit + ghi trace (không kèm nội dung)
    engine = StubRulesEngine(rules=[_unfavorable_rule(disadvantaged_role="nguoi_lao_dong")])
    ctx, _sink, trace = make_ctx(FakeLLM(script={}), rules_engine=engine)

    await run_b4(ctx, _b1(), _plan_empty())

    assert [f for f in ctx.findings.values() if f.source == "rule"] == []
    guardrail_records = [r for r in trace.records if r.get("kind") == "guardrail"]
    assert guardrail_records, "phải ghi trace khi bỏ hit"
    for record in guardrail_records:
        assert "quote" not in record
        assert "explanation" not in record
        assert CLAUSE_TEXT not in str(record)


async def test_run_rules_unfavorable_reuses_facts_from_b3() -> None:
    seen: dict[str, object] = {}

    class CapturingEngine(StubRulesEngine):
        async def run(
            self,
            clauses: list[Clause],
            topics: dict[str, list[str]],
            contract_type: str,
            on_date: date,
            category: RuleCategory,
            facts: FactSet,
        ) -> list[object]:  # type: ignore[override]
            seen["category"] = category
            seen["facts"] = facts
            return []

    facts = FactSet(items={"r1": []})
    engine = CapturingEngine(rules=[])
    ctx, sink, _trace = make_ctx(FakeLLM(script={}), rules_engine=engine, facts=facts)

    await run_b4(ctx, _b1(), _plan_empty())

    assert seen["category"] == "unfavorable"
    assert seen["facts"] is facts
    # `run_rules` gọi do code, `unfavorable`, không gọi LLM
    run_rules_calls = [
        e for e in sink.events if e.event == "tool_call" and e.data.get("tool") == "run_rules"
    ]
    assert len(run_rules_calls) == 1
    assert run_rules_calls[0].data.get("by") == "code"


# ---------------------------------------------------------------------------
# 3. Vòng lặp `b4.loop`; user message thêm bên + finding Sai luật trong lô
# ---------------------------------------------------------------------------


async def test_llm_candidate_creates_unfavorable_finding() -> None:
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [_valid_candidate()]})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b4(ctx, _b1(), _plan_unfavorable())

    llm_findings = [f for f in ctx.findings.values() if f.source == "llm"]
    assert len(llm_findings) == 1
    finding = llm_findings[0]
    assert finding.category == "unfavorable"
    assert finding.group == "B1"
    assert finding.severity == "medium"
    assert finding.confidence == "medium"
    assert finding.clause_id == "c1"
    assert finding.quote == "phạt 15% giá trị hợp đồng"
    assert finding.disadvantaged_parties == ["p1"]
    assert finding.rule_id is None
    # `purpose="b4.loop"`
    assert any(purpose == "b4.loop" for purpose, _messages in llm.calls)


async def test_candidate_outside_batch_is_dropped() -> None:
    candidate = _valid_candidate() | {"clause_id": "c99"}
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [candidate]})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b4(ctx, _b1(), _plan_unfavorable())

    assert [f for f in ctx.findings.values() if f.source == "llm"] == []


async def test_b4_message_contains_parties_and_illegal_titles_on_clause() -> None:
    illegal = Finding(
        id="f1",
        category="illegal",
        group="L1",
        severity="critical",
        title="Phạt 15% không hợp lý",
        clause_id="c1",
        location="Điều 1, khoản 1",
        quote="phạt 15% giá trị hợp đồng",
        legal_basis=[LegalRef(law="01/2026/TEST", article="1", label="Điều 1 01/2026/TEST")],
        disadvantaged_parties=[],
        explanation="e",
        suggestion="s",
        confidence="high",
        source="rule",
        rule_id="TEST-PENALTY",
    )
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": []})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))
    ctx.findings[illegal.id] = illegal

    await run_b4(ctx, _b1(), _plan_unfavorable())

    b4_calls = [messages for purpose, messages in llm.calls if purpose == "b4.loop"]
    assert len(b4_calls) == 1
    user_message = b4_calls[0][1].content or ""
    # finding Sai luật trên cùng clause: `id` + `title`
    assert "Phạt 15% không hợp lý" in user_message
    assert '"id": "f1"' in user_message or '"id":"f1"' in user_message
    # danh sách bên (`id`, `name`, `role_code`)
    assert PARTY_NAME_1 in user_message
    assert PARTY_NAME_2 in user_message
    assert "ben_mua" in user_message
    assert '"p1"' in user_message or '"p1":' in user_message
    # nội dung điều khoản trong thẻ dữ liệu
    assert "<clause" in user_message


# ---------------------------------------------------------------------------
# 3b. Căn cứ luật của Bất lợi chỉ giữ khi đã `get_article` + còn hiệu lực (CLAUDE.md §7)
# ---------------------------------------------------------------------------


def _article(
    article: str = "2",
    *,
    effective_from: date = date(2020, 1, 1),
    effective_to: date | None = None,
) -> Article:
    return Article(
        law="01/2026/TEST",
        article=article,
        label=f"Điều {article} Luật Thử nghiệm",
        title="Điều khoản giả",
        text="Nội dung điều luật giả dùng cho test.",
        effective_from=effective_from,
        effective_to=effective_to,
    )


def _candidate_with_basis() -> dict[str, object]:
    return _valid_candidate() | {"legal_basis": [{"law": "01/2026/TEST", "article": "2"}]}


async def test_llm_candidate_unverified_basis_dropped_keeps_finding() -> None:
    # căn cứ Điều 2 chưa từng lấy qua `get_article` -> bỏ căn cứ, giữ finding, legal_basis == []
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [_candidate_with_basis()]})]})
    ctx, _sink, trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b4(ctx, _b1(), _plan_unfavorable())

    findings = [f for f in ctx.findings.values() if f.source == "llm"]
    assert len(findings) == 1
    assert findings[0].legal_basis == []
    unverified = [
        r
        for r in trace.records
        if r.get("kind") == "guardrail" and r.get("check") == "unverified_basis"
    ]
    assert unverified, "phải ghi trace `unverified_basis`"
    for record in unverified:
        assert "quote" not in record
        assert "explanation" not in record
        assert "text" not in record
        assert "content" not in record


async def test_llm_candidate_basis_kept_when_article_fetched_and_effective() -> None:
    # đã có `get_article` Điều 2 trong provenance + còn hiệu lực -> giữ căn cứ
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [_candidate_with_basis()]})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))
    ctx.tool_ctx.provenance[("01/2026/TEST", "2")] = _article("2")

    await run_b4(ctx, _b1(), _plan_unfavorable())

    findings = [f for f in ctx.findings.values() if f.source == "llm"]
    assert len(findings) == 1
    assert len(findings[0].legal_basis) == 1
    assert findings[0].legal_basis[0].law == "01/2026/TEST"
    assert findings[0].legal_basis[0].article == "2"


async def test_llm_candidate_basis_dropped_when_article_not_effective_at_signed_date() -> None:
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [_candidate_with_basis()]})]})
    ctx, _sink, trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))
    # đã lấy qua `get_article` nhưng đã hết hiệu lực trước ngày ký
    ctx.tool_ctx.provenance[("01/2026/TEST", "2")] = _article(
        "2", effective_to=date(2026, 1, 1)
    )

    await run_b4(ctx, _b1(), _plan_unfavorable())

    findings = [f for f in ctx.findings.values() if f.source == "llm"]
    assert len(findings) == 1
    assert findings[0].legal_basis == []
    assert any(
        r.get("kind") == "guardrail" and r.get("check") == "unverified_basis"
        for r in trace.records
    )


# ---------------------------------------------------------------------------
# 4. Lỗi lô xử lý như B3
# ---------------------------------------------------------------------------


async def test_batch_failed_on_llm_error_keeps_going() -> None:
    llm = FakeLLM(script={"b4.loop": [LLMUnavailable("429")] * 50})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b4(ctx, _b1(), _plan_unfavorable())  # không ném

    assert "batch_failed" in ctx.incomplete_reasons


# ---------------------------------------------------------------------------
# 5. `step_finished.summary` chỉ có số liệu
# ---------------------------------------------------------------------------


async def test_step_finished_summary_counts_only() -> None:
    checklists = StubChecklists(
        items=[
            (
                "mua_ban_hang_hoa",
                "ben_mua",
                ChecklistItem(
                    topic="bat_kha_khang",
                    title="Bất khả kháng",
                    severity="medium",
                    why="w",
                    suggestion="s",
                ),
            )
        ]
    )
    llm = FakeLLM(script={"b4.loop": [FakeLLM.json({"findings": [_valid_candidate()]})]})
    ctx, sink, trace = make_ctx(llm, checklists=checklists)

    await run_b4(ctx, _b1(), _plan_unfavorable())

    finished = [e for e in sink.events if e.event == "step_finished" and e.data.get("step") == "B4"]
    assert len(finished) == 1
    summary = finished[0].data["summary"]
    # 1 điều khoản thiếu (checklist) + 1 điểm bất lợi (LLM); không có quy tắc giả ở đây
    assert summary == "1 điều khoản thiếu, 1 điểm bất lợi"

    # trace không chứa nội dung hợp đồng / quote / explanation
    for record in trace.records:
        for key in ("quote", "explanation", "text", "content", "prompt", "query", "messages"):
            assert key not in record
        assert CLAUSE_TEXT not in str(record)


def test_b4out_schema() -> None:
    out = B4Out(findings=[])
    assert out.findings == []
    candidate = CandidateUnfavorable(
        clause_id="c1",
        group="B5",
        severity="low",
        title="t",
        quote="q",
        disadvantaged_parties=["p1"],
        legal_basis=[{"law": "01/2026/TEST", "article": "1"}],
        explanation="e",
        suggestion="s",
    )
    assert candidate.group == "B5"
    assert candidate.severity == "low"
    assert candidate.disadvantaged_parties == ["p1"]
