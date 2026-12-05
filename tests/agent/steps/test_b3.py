"""Test B3 (plan agent Task 15): kiểm tra Sai luật."""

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
from src.agent.steps.b3 import B3Out, CandidateIllegal, run_b3
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Clause, Metadata, Party
from src.llm.client import LLMUnavailable
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine, _StubRule
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner
from src.tools.rule_tools import RUN_RULES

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


def _b1() -> B1Result:
    return B1Result(
        contract=ContractText(text=CLAUSE_TEXT, pages=None, chars=len(CLAUSE_TEXT), ocr_used=False),
        clauses=[CLAUSE],
        metadata=_metadata(),
        assumptions=[],
        topics={"c1": ["phat_vi_pham"]},
    )


def _plan_illegal() -> Plan:
    return Plan(
        items=[PlanItem(clause_ids=["c1"], checks=["illegal"], reason="phạt")],
        prefer_laws=[],
    )


def _plan_empty() -> Plan:
    return Plan(items=[], prefer_laws=[])


def make_ctx(
    llm: FakeLLM,
    *,
    rules_engine: StubRulesEngine | None = None,
    batch_size: int = 3,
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
    )
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore.load(FIXTURES / "laws" / "fake_laws.yaml"),
        rules_engine=rules_engine if rules_engine is not None else StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=trace,
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=AgentConfig(budget=cfg),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    tool_ctx.deps = deps
    runner = ToolRunner(
        specs=[SEARCH_LAW, GET_ARTICLE, RUN_RULES],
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


def _penalty_engine() -> StubRulesEngine:
    return StubRulesEngine.load(FIXTURES / "rules" / "fake_rules.yaml")


# ---------------------------------------------------------------------------
# 1. Quy tắc (code) -> finding source="rule"; get_article do code gọi
# ---------------------------------------------------------------------------


async def test_rule_hit_creates_rule_finding_and_get_article_by_code() -> None:
    ctx, sink, _trace = make_ctx(FakeLLM(script={}), rules_engine=_penalty_engine())

    await run_b3(ctx, _b1(), _plan_empty())

    rule_findings = [f for f in ctx.findings.values() if f.source == "rule"]
    assert len(rule_findings) == 1
    finding = rule_findings[0]
    assert finding.category == "illegal"
    assert finding.group == "L1"
    assert finding.severity == "critical"
    assert finding.confidence == "high"
    assert finding.rule_id == "TEST-PENALTY"
    assert finding.clause_id == "c1"
    # quote lấy bằng clause.text[quote_start:quote_end]
    assert finding.quote is not None
    assert "15%" in finding.quote
    assert finding.quote in CLAUSE_TEXT
    assert finding.disadvantaged_parties == []
    # legal_basis từ hit; label từ Article.label
    assert len(finding.legal_basis) == 1
    assert finding.legal_basis[0].law == "01/2026/TEST"
    assert finding.legal_basis[0].article == "1"
    assert finding.legal_basis[0].label != "Điều 1 01/2026/TEST"
    assert finding.legal_basis[0].label != ""

    # sự kiện `finding` đã phát
    emitted = [e for e in sink.events if e.event == "finding"]
    assert any(e.data.get("id") == finding.id for e in emitted)

    # `get_article` do code gọi cho từng căn cứ
    tool_calls = [e for e in sink.events if e.event == "tool_call"]
    get_article_calls = [e for e in tool_calls if e.data.get("tool") == "get_article"]
    assert len(get_article_calls) == 1
    assert get_article_calls[0].data.get("by") == "code"

    # kết quả `run_rules` định lượng do code quyết; `facts` lưu cho B4
    run_rules_calls = [e for e in tool_calls if e.data.get("tool") == "run_rules"]
    assert len(run_rules_calls) == 1
    assert run_rules_calls[0].data.get("by") == "code"


async def test_rule_finding_label_falls_back_when_article_not_found() -> None:
    # luật giả không có Điều 99 -> label fallback "Điều {article} {law}"
    rule = _StubRule(
        id="TEST-X",
        category="illegal",
        group="L2",
        title="quy tắc giả",
        description="mô tả giả",
        pattern="15%",
        severity="critical",
        suggestion="sửa",
        legal_basis=[("01/2026/TEST", "99")],
        basis_kind="mandatory",
        effective_from=date.min,
        effective_to=None,
        disadvantaged_role=None,
        measured={},
    )
    ctx, _sink, _trace = make_ctx(FakeLLM(script={}), rules_engine=StubRulesEngine(rules=[rule]))

    await run_b3(ctx, _b1(), _plan_empty())

    findings = list(ctx.findings.values())
    assert len(findings) == 1
    assert findings[0].legal_basis[0].article == "99"
    assert findings[0].legal_basis[0].label == "Điều 99 01/2026/TEST"


# ---------------------------------------------------------------------------
# 2. LLM không được tạo finding L1
# ---------------------------------------------------------------------------


async def test_llm_candidate_l1_is_dropped_with_trace() -> None:
    candidate_l1 = {
        "clause_id": "c1",
        "group": "L1",
        "title": "Phạt quá mức",
        "quote": "phạt 15% giá trị hợp đồng",
        "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
        "explanation": "L1 từ LLM",
        "suggestion": "sửa",
        "fallback": None,
    }
    llm = FakeLLM(script={"b3.loop": [FakeLLM.json({"findings": [candidate_l1]})]})
    ctx, sink, trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b3(ctx, _b1(), _plan_illegal())

    assert [f for f in ctx.findings.values() if f.source == "llm"] == []
    assert not any(e.event == "finding" and e.data.get("source") == "llm" for e in sink.events)
    assert any(
        r.get("kind") == "guardrail" and r.get("check") == "llm_l1" for r in trace.records
    )


# ---------------------------------------------------------------------------
# 3. Candidate hợp lệ L2 -> finding source="llm"; fallback lưu vào ctx.fallbacks
# ---------------------------------------------------------------------------


async def test_valid_l2_candidate_creates_llm_finding_with_fallback() -> None:
    candidate_l2 = {
        "clause_id": "c1",
        "group": "L2",
        "title": "Thời hạn phạt không hợp lý",
        "quote": "phạt 15% giá trị hợp đồng",
        "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
        "explanation": "Mức phạt thiên vị một bên.",
        "suggestion": "Giảm mức phạt.",
        "fallback": {
            "group": "B1",
            "disadvantaged_parties": ["p2"],
            "severity": "medium",
        },
    }
    llm = FakeLLM(script={"b3.loop": [FakeLLM.json({"findings": [candidate_l2]})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b3(ctx, _b1(), _plan_illegal())

    llm_findings = [f for f in ctx.findings.values() if f.source == "llm"]
    assert len(llm_findings) == 1
    finding = llm_findings[0]
    assert finding.category == "illegal"
    assert finding.group == "L2"
    assert finding.severity == "critical"
    assert finding.confidence == "medium"
    assert finding.clause_id == "c1"
    assert finding.legal_basis[0].law == "01/2026/TEST"
    assert finding.legal_basis[0].article == "1"
    # `fallback` lưu vào ctx.fallbacks[id]
    assert finding.id in ctx.fallbacks
    fb = ctx.fallbacks[finding.id]
    assert fb.group == "B1"
    assert fb.disadvantaged_parties == ["p2"]
    assert fb.severity == "medium"


async def test_candidate_outside_batch_is_dropped() -> None:
    candidate_outside = {
        "clause_id": "c99",
        "group": "L2",
        "title": "ngoài lô",
        "quote": "x",
        "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
        "explanation": "e",
        "suggestion": "s",
        "fallback": None,
    }
    llm = FakeLLM(script={"b3.loop": [FakeLLM.json({"findings": [candidate_outside]})]})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b3(ctx, _b1(), _plan_illegal())

    assert [f for f in ctx.findings.values() if f.source == "llm"] == []


# ---------------------------------------------------------------------------
# 4. Review Focus: mọi provider trả 429 giữa B3 -> run_b3 không ném,
#    "batch_failed" trong ctx.incomplete_reasons, finding từ quy tắc vẫn còn
# ---------------------------------------------------------------------------


async def test_all_providers_429_batch_failed_keeps_rule_findings() -> None:
    # FakeLLM ném LLMUnavailable cho mọi `b3.loop` (mô phỏng mọi provider trả 429).
    llm = FakeLLM(script={"b3.loop": [LLMUnavailable("429 rate limited")] * 50})
    ctx, _sink, _trace = make_ctx(llm, rules_engine=_penalty_engine())

    # không ném
    await run_b3(ctx, _b1(), _plan_illegal())

    assert "batch_failed" in ctx.incomplete_reasons
    # finding từ quy tắc vẫn còn
    assert any(f.source == "rule" for f in ctx.findings.values())


# ---------------------------------------------------------------------------
# step_finished.summary chỉ có số liệu; không quote/explanation vào trace
# ---------------------------------------------------------------------------


async def test_step_finished_summary_counts_only_and_no_content_in_trace() -> None:
    candidate_l2 = {
        "clause_id": "c1",
        "group": "L3",
        "title": "tiêu đề",
        "quote": "phạt 15% giá trị hợp đồng",
        "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
        "explanation": "GIẢI THÍCH BÍ MẬT",
        "suggestion": "sửa",
        "fallback": None,
    }
    llm = FakeLLM(script={"b3.loop": [FakeLLM.json({"findings": [candidate_l2]})]})
    ctx, sink, trace = make_ctx(llm, rules_engine=StubRulesEngine(rules=[]))

    await run_b3(ctx, _b1(), _plan_illegal())

    finished = [e for e in sink.events if e.event == "step_finished" and e.data.get("step") == "B3"]
    assert len(finished) == 1
    summary = finished[0].data["summary"]
    assert summary == "0 lỗi từ quy tắc, 1 lỗi nghi ngờ"

    # trace không chứa quote/explanation
    for record in trace.records:
        for key in ("quote", "explanation"):
            assert key not in record
        assert "GIẢI THÍCH BÍ MẬT" not in str(record)


def test_b3out_schema() -> None:
    out = B3Out(findings=[])
    assert out.findings == []
    # `fallback` rỗng/null hợp lệ
    c = CandidateIllegal(
        clause_id="c1",
        group="L2",
        title="t",
        quote="q",
        legal_basis=[{"law": "01/2026/TEST", "article": "1"}],
        explanation="e",
        suggestion="s",
    )
    assert c.fallback is None
