"""Test B5 (plan agent Task 17): tự kiểm chứng + phản biện + dựng báo cáo."""

from __future__ import annotations

from datetime import date
from typing import Any

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import (
    AgentConfig,
    AgentDeps,
    ContractSource,
    Fallback,
    RunContext,
    RunInput,
)
from src.agent.events import Emitter, ListSink
from src.agent.steps.b1 import B1Result
from src.agent.steps.b5 import run_b5
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Clause, LegalRef, Metadata, Party
from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse
from src.prompts.loader import PromptSet
from src.report.schema import DISCLAIMER, Finding
from src.retrieval.store import Article, InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner
from src.tools.write_report import WRITE_REPORT

UPLOAD_DATE = date(2026, 3, 20)
SIGNED_DATE = date(2026, 3, 15)
LAW = "01/2026/TEST"

CLAUSE_TEXT = "Khi giao hàng chậm, Bên bán phạt 15% giá trị hợp đồng."
QUOTE = "Bên bán phạt 15% giá trị hợp đồng"

CLAUSE = Clause(
    id="c1", label="Điều 1", heading=None, text=CLAUSE_TEXT, start=0, end=len(CLAUSE_TEXT)
)

PARTIES = [
    Party(id="p1", name="Công ty Bên bán", role_code="ben_ban", is_user=False),
    Party(id="p2", name="Công ty Bên mua", role_code="ben_mua", is_user=True),
]

LEGAL_BASIS = [LegalRef(law=LAW, article="2", label="Điều 2 Luật thử nghiệm")]


def _metadata() -> Metadata:
    return Metadata(
        contract_type="mua_ban_hang_hoa",
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán hàng hóa",
        signed_date=SIGNED_DATE,
        value=None,
        parties=list(PARTIES),
        user_party="ben_mua",
    )


def _article() -> Article:
    return Article(
        law=LAW,
        article="2",
        label="Điều 2 Luật thử nghiệm",
        title="Điều thử nghiệm",
        text="Nội dung điều luật thử nghiệm.",
        effective_from=date(2026, 1, 1),
        effective_to=None,
    )


def _b1(clauses: list[Clause] | None = None) -> B1Result:
    clause_list = clauses if clauses is not None else [CLAUSE]
    return B1Result(
        contract=ContractText(text=CLAUSE_TEXT, pages=None, chars=len(CLAUSE_TEXT), ocr_used=False),
        clauses=clause_list,
        metadata=_metadata(),
        assumptions=[],
        topics={clause.id: ["phat_vi_pham"] for clause in clause_list},
    )


def _illegal_llm(
    *,
    id: str = "f1",
    legal_basis: list[LegalRef] | None = None,
    quote: str = QUOTE,
    confidence: str = "medium",
    clause_id: str = "c1",
) -> Finding:
    return Finding(
        id=id,
        category="illegal",
        group="L2",
        severity="critical",
        title="Mức phạt vượt trần",
        clause_id=clause_id,
        location="Điều 1",
        quote=quote,
        legal_basis=LEGAL_BASIS if legal_basis is None else legal_basis,
        disadvantaged_parties=[],
        explanation="Mức phạt vượt trần luật định.",
        suggestion="Hạ mức phạt.",
        confidence=confidence,  # type: ignore[arg-type]
        source="llm",
    )


def make_ctx(
    llm: FakeLLM,
    *,
    findings: dict[str, Finding] | None = None,
    fallbacks: dict[str, Fallback] | None = None,
    provenance: dict[tuple[str, str], Any] | None = None,
    report_version: int | None = 1,
    budget: Budget | None = None,
) -> tuple[RunContext, ListSink, MemoryTraceSink, Budget]:
    sink = ListSink()
    emitter = Emitter(run_id="run-test", sink=sink)
    cfg = BudgetConfig()
    budget = budget or Budget(cfg=cfg, clock=lambda: 0.0)
    trace = MemoryTraceSink()
    metadata = _metadata()
    tool_ctx = ToolContext(
        signed_date=SIGNED_DATE,
        contract_text=CLAUSE_TEXT,
        clauses=[CLAUSE],
        topics={"c1": ["phat_vi_pham"]},
        metadata=metadata,
        provenance=provenance if provenance is not None else {(LAW, "2"): _article()},
    )
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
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
        specs=[SEARCH_LAW, GET_ARTICLE, WRITE_REPORT],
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
        report_version=report_version,
    )
    ctx = RunContext(
        inp=inp,
        deps=deps,
        emitter=emitter,
        budget=budget,
        runner=runner,
        tool_ctx=tool_ctx,
        findings=findings or {},
        fallbacks=fallbacks or {},
        incomplete_reasons=[],
    )
    return ctx, sink, trace, budget


def _critique_response(verdicts: list[dict[str, str]]) -> LLMResponse:
    return FakeLLM.json({"verdicts": verdicts})


# ---------------------------------------------------------------------------
# Phản biện Sai luật source="llm" (spec §7.5)
# ---------------------------------------------------------------------------


async def test_unsupported_without_fallback_emits_finding_retracted() -> None:
    llm = FakeLLM(
        script={
            "b5.critique": [
                _critique_response(
                    [{"finding_id": "f1", "verdict": "unsupported", "reason": "không đủ"}]
                )
            ]
        }
    )
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()})

    report = await run_b5(ctx, _b1())

    retracted = [e for e in sink.events if e.event == "finding_retracted"]
    assert len(retracted) == 1
    assert retracted[0].data["id"] == "f1"
    assert retracted[0].data["replaced_by"] is None
    assert isinstance(retracted[0].data["reason"], str) and retracted[0].data["reason"]
    # finding bị rút, không còn trong báo cáo
    assert all(f.id != "f1" for f in report.findings)


async def test_partial_keeps_finding_with_confidence_low_and_new_id() -> None:
    llm = FakeLLM(
        script={
            "b5.critique": [
                _critique_response(
                    [{"finding_id": "f1", "verdict": "partial", "reason": "một phần"}]
                )
            ]
        }
    )
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()})

    report = await run_b5(ctx, _b1())

    retracted = [e for e in sink.events if e.event == "finding_retracted"]
    findings = [e for e in sink.events if e.event == "finding"]
    assert len(retracted) == 1
    assert retracted[0].data["id"] == "f1"
    assert retracted[0].data["reason"] == "Độ tin cậy giảm sau phản biện"
    new_id = retracted[0].data["replaced_by"]
    assert new_id and new_id != "f1"
    replaced = [f for f in findings if f.data["id"] == new_id]
    assert len(replaced) == 1
    assert replaced[0].data["confidence"] == "low"
    # finding mới cùng nội dung, id mới
    assert replaced[0].data["quote"] == QUOTE
    assert any(f.id == new_id and f.confidence == "low" for f in report.findings)
    assert not any(f.id == "f1" for f in report.findings)


async def test_supported_keeps_confidence_medium() -> None:
    llm = FakeLLM(
        script={
            "b5.critique": [
                _critique_response([{"finding_id": "f1", "verdict": "supported", "reason": "đủ"}])
            ]
        }
    )
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()})

    report = await run_b5(ctx, _b1())

    assert not [e for e in sink.events if e.event == "finding_retracted"]
    assert len(report.findings) == 1
    assert report.findings[0].confidence == "medium"
    assert report.findings[0].id == "f1"


async def test_unsupported_with_fallback_downgrades_to_unfavorable() -> None:
    llm = FakeLLM(
        script={
            "b5.critique": [
                _critique_response(
                    [{"finding_id": "f1", "verdict": "unsupported", "reason": "không đủ"}]
                )
            ]
        }
    )
    fallbacks = {"f1": Fallback(group="B1", disadvantaged_parties=["p1"], severity="medium")}
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()}, fallbacks=fallbacks)

    report = await run_b5(ctx, _b1())

    assert len(report.findings) == 1
    downgraded = report.findings[0]
    assert downgraded.category == "unfavorable"
    assert downgraded.source == "llm"
    assert downgraded.confidence == "low"
    assert downgraded.quote == QUOTE
    assert downgraded.legal_basis == []
    assert downgraded.group == "B1"
    assert downgraded.disadvantaged_parties == ["p1"]
    assert downgraded.id != "f1"
    retracted = [e for e in sink.events if e.event == "finding_retracted"]
    assert retracted[0].data["replaced_by"] == downgraded.id


async def test_critique_batch_size() -> None:
    # nhiều finding hơn `critique_batch_size` (5): chia lô; finding khác điều khoản
    n = 7
    clauses = [
        Clause(
            id=f"c{i}",
            label=f"Điều {i}",
            heading=None,
            text=CLAUSE_TEXT,
            start=0,
            end=len(CLAUSE_TEXT),
        )
        for i in range(1, n + 1)
    ]
    findings = {f"f{i}": _illegal_llm(id=f"f{i}", clause_id=f"c{i}") for i in range(1, n + 1)}
    verdicts = [
        {"finding_id": f"f{i}", "verdict": "supported", "reason": "đủ"} for i in range(1, n + 1)
    ]
    responses = [_critique_response(verdicts[0:5]), _critique_response(verdicts[5:7])]
    llm = FakeLLM(script={"b5.critique": responses})
    ctx, _sink, _trace, _budget = make_ctx(llm, findings=findings)

    report = await run_b5(ctx, _b1(clauses=clauses))

    critique_calls = [p for p, _m in llm.calls if p == "b5.critique"]
    assert len(critique_calls) == 2  # lô tối đa 5
    assert len(report.findings) == n


# ---------------------------------------------------------------------------
# Kiểm tra code luôn chạy; khi hết ngân sáng không phản biện
# ---------------------------------------------------------------------------


async def test_budget_exhausted_before_b5_skips_critique_but_runs_code_checks() -> None:
    cfg = BudgetConfig(max_llm_calls_per_run=1)
    budget = Budget(cfg=cfg, clock=lambda: 0.0)
    budget.llm_calls = 1  # đã cạn trước B5

    # finding 1 hợp lệ; finding 2 trích dẫn sai (kiểm tra code vẫn chạy)
    good = _illegal_llm(id="f1")
    bad_quote = _illegal_llm(id="f2", quote="không khớp nguyên văn")
    llm = FakeLLM(script={})  # không có kịch bản b5.critique -> không được gọi
    ctx, sink, _trace, _budget = make_ctx(
        llm, findings={"f1": good, "f2": bad_quote}, budget=budget
    )

    report = await run_b5(ctx, _b1())

    # không lời gọi b5.critique
    assert [p for p, _m in llm.calls if p == "b5.critique"] == []
    # kiểm tra code vẫn chạy: trích dẫn sai bị rút
    assert any(e.event == "finding_retracted" and e.data["id"] == "f2" for e in sink.events)
    assert all(f.id != "f2" for f in report.findings)
    # critique_skipped
    assert "critique_skipped" in report.incomplete_reasons
    assert report.incomplete is True


async def test_critique_error_keeps_finding_with_low_confidence() -> None:
    llm = FakeLLM(script={"b5.critique": []})  # gọi -> IndexError
    ctx, _sink, trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()})

    report = await run_b5(ctx, _b1())

    assert len(report.findings) == 1
    assert report.findings[0].confidence == "low"
    assert "critique_skipped" in report.incomplete_reasons


# ---------------------------------------------------------------------------
# Check #3: căn cứ chưa qua get_article hoặc hết hiệu lực -> hạ cấp/rút
# ---------------------------------------------------------------------------


async def test_legal_basis_not_in_provenance_retracts_llm_illegal() -> None:
    llm = FakeLLM(script={})
    finding = _illegal_llm(legal_basis=[LegalRef(law=LAW, article="99", label="Điều 99")])
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": finding})

    report = await run_b5(ctx, _b1())

    retracted = [e for e in sink.events if e.event == "finding_retracted"]
    assert len(retracted) == 1
    assert retracted[0].data["reason"] == "Không tìm được căn cứ còn hiệu lực"
    assert retracted[0].data["replaced_by"] is None
    assert report.findings == []


async def test_legal_basis_not_in_provenance_downgrades_when_fallback() -> None:
    llm = FakeLLM(script={})
    finding = _illegal_llm(legal_basis=[LegalRef(law=LAW, article="99", label="Điều 99")])
    fallbacks = {"f1": Fallback(group="B4", disadvantaged_parties=["p2"], severity="low")}
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": finding}, fallbacks=fallbacks)

    report = await run_b5(ctx, _b1())

    assert len(report.findings) == 1
    assert report.findings[0].category == "unfavorable"
    assert report.findings[0].legal_basis == []
    assert report.findings[0].source == "llm"
    assert report.findings[0].confidence == "low"
    assert report.findings[0].group == "B4"
    assert report.findings[0].disadvantaged_parties == ["p2"]
    # hạ cấp không tính là phản biện LLM
    assert [p for p, _m in llm.calls if p == "b5.critique"] == []


# ---------------------------------------------------------------------------
# write_report + report_ready + trace guardrail
# ---------------------------------------------------------------------------


async def test_report_ready_with_version_and_disclaimer() -> None:
    llm = FakeLLM(script={})
    ctx, sink, _trace, _budget = make_ctx(llm, findings={}, report_version=1)

    report = await run_b5(ctx, _b1())

    ready = [e for e in sink.events if e.event == "report_ready"]
    assert len(ready) == 1
    assert ready[0].data == {"version": 1}
    assert report.version == 1
    assert report.disclaimer == DISCLAIMER
    assert report.verified_on == SIGNED_DATE
    # bước B5 phát step_started/step_finished
    assert any(e.event == "step_started" and e.data["step"] == "B5" for e in sink.events)
    assert any(e.event == "step_finished" and e.data["step"] == "B5" for e in sink.events)


async def test_report_ready_uses_requested_report_version() -> None:
    llm = FakeLLM(script={})
    ctx, sink, _trace, _budget = make_ctx(llm, findings={}, report_version=7)
    report = await run_b5(ctx, _b1())
    ready = [e for e in sink.events if e.event == "report_ready"]
    assert ready[0].data == {"version": 7}
    assert report.version == 7


async def test_trace_guardrail_records_each_decision() -> None:
    llm = FakeLLM(script={})
    ctx, _sink, trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm(quote="sai")})

    await run_b5(ctx, _b1())

    guardrails = [r for r in trace.records if r["kind"] == "guardrail"]
    assert guardrails
    for record in guardrails:
        assert "check" in record
        assert "finding_id" in record
        assert "action" in record
        # không lộ nội dung hợp đồng
        assert "quote" not in record
    assert any(r["check"] == "quote" and r["action"] == "retract" for r in guardrails)


async def test_retracted_reason_is_fixed_vietnamese_without_contract_content() -> None:
    llm = FakeLLM(script={})
    secret = CLAUSE_TEXT
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm(quote="sai")})

    await run_b5(ctx, _b1())

    for event in sink.events:
        if event.event == "finding_retracted":
            reason = event.data["reason"]
            assert isinstance(reason, str)
            assert secret not in reason
            assert QUOTE not in reason


async def test_retracted_prefix_event_order_retracted_before_new_finding() -> None:
    llm = FakeLLM(
        script={
            "b5.critique": [
                _critique_response([{"finding_id": "f1", "verdict": "partial", "reason": "x"}])
            ]
        }
    )
    ctx, sink, _trace, _budget = make_ctx(llm, findings={"f1": _illegal_llm()})

    await run_b5(ctx, _b1())

    names = [e.event for e in sink.events]
    i_retracted = names.index("finding_retracted")
    i_finding = names.index("finding", i_retracted + 1)
    assert i_retracted < i_finding
