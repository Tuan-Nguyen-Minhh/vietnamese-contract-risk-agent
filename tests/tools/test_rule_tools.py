"""Test `RulesEngine`/`StubRulesEngine`, `Checklists`/`StubChecklists`, tool `run_rules`."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from src.agent.budget import Budget, BudgetConfig
from src.agent.events import Emitter, ListSink
from src.agent.trace import MemoryTraceSink
from src.domain.types import Clause
from src.rules_engine.checklists import ChecklistItem, StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.rules_engine.models import FactAnswer, FactPrep, FactRequest, FactSet, FactStats
from src.tools.registry import ToolContext, ToolRunner
from src.tools.rule_tools import GET_CHECKLIST, RUN_RULES, RunRulesOutput

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
FAKE_RULES_PATH = FIXTURES / "rules" / "fake_rules.yaml"
FAKE_CHECKLISTS_PATH = FIXTURES / "checklists" / "fake_checklists.yaml"

ON_DATE = date(2026, 3, 15)


def _engine() -> StubRulesEngine:
    return StubRulesEngine.load(FAKE_RULES_PATH)


def _checklists() -> StubChecklists:
    return StubChecklists.load(FAKE_CHECKLISTS_PATH)


def _clause(text: str, cid: str = "c1") -> Clause:
    return Clause(id=cid, label="Đoạn 1", heading=None, text=text, start=0, end=len(text))


def _ctx(**deps: object) -> ToolContext:
    return ToolContext(
        signed_date=ON_DATE,
        contract_text="",
        clauses=[],
        topics={},
        metadata=None,
        provenance={},
        deps=SimpleNamespace(**deps),
    )


def _runner(specs: list, ctx: ToolContext) -> tuple[ToolRunner, ListSink, MemoryTraceSink]:
    sink = ListSink()
    trace = MemoryTraceSink()
    runner = ToolRunner(
        specs=specs,
        ctx=ctx,
        emitter=Emitter(run_id="run-1", sink=sink),
        budget=Budget(cfg=BudgetConfig(), clock=lambda: 0.0),
        trace=trace,
    )
    return runner, sink, trace


# ---------------------------------------------------------------------------
# StubRulesEngine
# ---------------------------------------------------------------------------


async def test_stub_engine_prepare_facts_returns_empty_fact_prep() -> None:
    engine = _engine()
    prep = engine.prepare_facts([_clause("phạt 15%")], {}, "khac", ON_DATE)
    assert isinstance(prep, FactPrep)
    assert prep.requests == []
    assert prep.facts.items == {}


async def test_stub_engine_accept_llm_facts_returns_prep_facts() -> None:
    engine = _engine()
    prep = FactPrep(
        facts=FactSet(items={"k": []}),
        requests=[FactRequest(request_id="r1", clause_id="c1", kind="percent", hint="")],
    )
    answers = [FactAnswer(request_id="r1", found=True, quote="15%", value=None, per=None)]
    facts = engine.accept_llm_facts(prep, [_clause("phạt 15%")], answers)
    assert facts is prep.facts


async def test_run_rules_fake_penalty_quote_span_contains_15_percent() -> None:
    """`TEST-PENALTY` trên clause `... phạt 15% ...` -> `text[start:end]` chứa `15%`."""
    engine = _engine()
    clause = _clause("Bên vi phạm phải trả phạt 15% giá trị hợp đồng.")
    hits = await engine.run([clause], {}, "khac", ON_DATE, "illegal", FactSet())
    assert len(hits) == 1
    hit = hits[0]
    assert hit.rule_id == "TEST-PENALTY"
    assert hit.category == "illegal"
    assert hit.confidence == "high"
    assert hit.extracted_by == "code"
    assert hit.explanation == hit.description
    assert hit.clause_id == clause.id
    span = clause.text[hit.quote_start : hit.quote_end]
    assert "15%" in span
    assert span  # không rỗng
    assert hit.legal_basis == [("01/2026/TEST", "1")]
    assert hit.basis_kind == "mandatory"
    assert hit.disadvantaged_role is None


async def test_stub_engine_filters_by_category() -> None:
    engine = _engine()
    clause = _clause("Bên vi phạm phải trả phạt 15%.")
    unfavorable = await engine.run([clause], {}, "khac", ON_DATE, "unfavorable", FactSet())
    assert unfavorable == []


# ---------------------------------------------------------------------------
# Tool `run_rules`
# ---------------------------------------------------------------------------


async def test_run_rules_tool_illegal() -> None:
    ctx = _ctx(rules_engine=_engine())
    ctx.clauses = [_clause("Bên vi phạm phải trả phạt 15% giá trị hợp đồng.")]
    runner, _sink, _trace = _runner([RUN_RULES], ctx)
    outcome = await runner.run(
        "run_rules", {"category": "illegal"}, step="B3", by="code", allowed=frozenset({"run_rules"})
    )
    assert outcome.ok
    hits = outcome.output.model_dump()["hits"] if outcome.output else []
    assert len(hits) == 1
    assert hits[0]["rule_id"] == "TEST-PENALTY"


async def test_run_rules_not_llm_callable() -> None:
    assert RUN_RULES.llm_callable is False
    assert RUN_RULES.name == "run_rules"


async def test_run_rules_prepares_and_accepts_facts_before_run() -> None:
    """`prepare_facts` -> `accept_llm_facts(..., [])` -> `run`; lưu `FactSet` vào `ctx.facts`."""

    class RecordingEngine(StubRulesEngine):
        def __init__(self) -> None:
            super().__init__(rules=[])
            self.calls: list[str] = []

        def prepare_facts(
            self,
            clauses: list[Clause],
            topics: dict[str, list[str]],
            contract_type: str,
            on_date: date,
        ) -> FactPrep:
            self.calls.append("prepare_facts")
            return super().prepare_facts(clauses, topics, contract_type, on_date)

        def accept_llm_facts(
            self, prep: FactPrep, clauses: list[Clause], answers: list[FactAnswer]
        ) -> FactSet:
            self.calls.append("accept_llm_facts")
            assert answers == []
            return super().accept_llm_facts(prep, clauses, answers)

        async def run(self, *args: object, **kwargs: object) -> list:  # type: ignore[override]
            self.calls.append("run")
            return []

    engine = RecordingEngine()
    ctx = _ctx(rules_engine=engine)
    ctx.clauses = [_clause("nội dung")]
    runner, _sink, _trace = _runner([RUN_RULES], ctx)
    await runner.run(
        "run_rules", {"category": "illegal"}, step="B3", by="code", allowed=frozenset({"run_rules"})
    )
    assert engine.calls == ["prepare_facts", "accept_llm_facts", "run"]
    assert isinstance(ctx.facts, FactSet)


# ---------------------------------------------------------------------------
# `StubChecklists` + tool `get_checklist`
# ---------------------------------------------------------------------------


def test_stub_checklists_load_and_get() -> None:
    checklists = _checklists()
    items = checklists.get("khac", "ben_mua", ON_DATE)
    assert items
    assert all(isinstance(i, ChecklistItem) for i in items)
    assert items[0].topic
    assert items[0].title
    assert items[0].severity in ("medium", "low")
    assert items[0].why
    assert items[0].suggestion
    # không có mục cho vai trò khác
    assert checklists.get("khac", "ben_ban", ON_DATE) == []


async def test_get_checklist_tool() -> None:
    ctx = _ctx(checklists=_checklists())
    runner, _sink, _trace = _runner([GET_CHECKLIST], ctx)
    outcome = await runner.run(
        "get_checklist",
        {"role_code": "ben_mua"},
        step="B4",
        by="code",
        allowed=frozenset({"get_checklist"}),
    )
    assert outcome.ok
    items = outcome.output.model_dump()["items"] if outcome.output else []
    assert len(items) == 2
    assert GET_CHECKLIST.llm_callable is False
    assert GET_CHECKLIST.name == "get_checklist"


# ---------------------------------------------------------------------------
# `run_rules` + `b3.extract` (plan quy tắc Task 9)
# ---------------------------------------------------------------------------


def test_run_rules_timeout_covers_extract_call() -> None:
    assert RUN_RULES.timeout_s == 90


def test_run_rules_output_fields_and_summary() -> None:
    out = RunRulesOutput(hits=[])
    assert out.facts_partial is False
    assert out.stats is None
    assert RUN_RULES.summarize_result(out) == "0 vi phạm"
    out = RunRulesOutput(hits=[], stats=FactStats(code=2, llm_accepted=1, llm_rejected=1))
    assert RUN_RULES.summarize_result(out) == (
        "0 vi phạm · 2 dữ kiện do code đọc · 2 do LLM chỉ ra, 1 bị loại"
    )
    out = RunRulesOutput(hits=[], stats=FactStats(code=3))
    assert RUN_RULES.summarize_result(out) == "0 vi phạm · 3 dữ kiện do code đọc"


async def test_unfavorable_reuses_ctx_facts_without_llm_call() -> None:
    facts = FactSet()
    ctx = _ctx(rules_engine=_engine())  # không có `llm`: gọi LLM sẽ lỗi
    ctx.clauses = [_clause("nội dung")]
    ctx.facts = facts
    runner, _sink, _trace = _runner([RUN_RULES], ctx)
    outcome = await runner.run(
        "run_rules",
        {"category": "unfavorable"},
        step="B4",
        by="code",
        allowed=frozenset({"run_rules"}),
    )
    assert outcome.ok
    assert ctx.facts is facts
