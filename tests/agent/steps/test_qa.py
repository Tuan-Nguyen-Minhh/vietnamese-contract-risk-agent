"""Tests for QA step (plan agent Task 18)."""

from __future__ import annotations

from datetime import date

import pytest

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import (
    AgentConfig,
    AgentDeps,
    ContractSource,
    PreviousRun,
    RunContext,
    RunInput,
)
from src.agent.events import Emitter, ListSink
from src.agent.steps.qa import QAOut, run_qa
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Clause, Metadata, Party
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.report.schema import DISCLAIMER, Report
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.tools.law_tools import GET_ARTICLE, SEARCH_LAW
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner

SIGNED_DATE = date(2026, 3, 15)


def _clauses() -> list[Clause]:
    return [
        Clause(
            id="c1",
            label="Điều 1, khoản 1",
            heading="Phạt vi phạm",
            text="Bên vi phạm phải phạt 15% giá trị hợp đồng.",
            start=0,
            end=43,
        ),
        Clause(
            id="c2",
            label="Điều 2, khoản 1",
            heading="Bất khả kháng",
            text="Các bên không chịu trách nhiệm khi xảy ra thiên tai.",
            start=43,
            end=95,
        ),
    ]


def _metadata() -> Metadata:
    return Metadata(
        contract_type="mua_ban_hang_hoa",
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán",
        signed_date=SIGNED_DATE,
        value="1 tỷ VND",
        parties=[
            Party(id="p1", name="Công ty A", role_code="ben_ban", is_user=False),
            Party(id="p2", name="Công ty B", role_code="ben_mua", is_user=True),
        ],
        user_party="ben_mua",
        user_party_guessed=False,
    )


def _previous(clauses: list[Clause], metadata: Metadata) -> PreviousRun:
    report = Report(
        version=1,
        metadata=metadata,
        assumptions=[],
        findings=[],
        incomplete=False,
        incomplete_reasons=[],
        disclaimer=DISCLAIMER,
        verified_on=SIGNED_DATE,
    )
    return PreviousRun(
        contract=ContractText(text="full contract text", pages=1, chars=100, ocr_used=False),
        clauses=clauses,
        metadata=metadata,
        assumptions=[],
        topics={"c1": ["phat_vi_pham"], "c2": ["bat_kha_khang"]},
        report=report,
    )


def make_ctx(previous: PreviousRun, llm: FakeLLM) -> tuple[RunContext, ListSink]:
    sink = ListSink()
    emitter = Emitter(run_id="run-qa", sink=sink)
    cfg = BudgetConfig()
    budget = Budget(cfg=cfg, clock=lambda: 0.0)
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=MemoryTraceSink(),
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=AgentConfig(budget=cfg),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    tool_ctx = ToolContext(
        signed_date=previous.metadata.signed_date,
        contract_text=previous.contract.text,
        clauses=list(previous.clauses),
        topics={k: list(v) for k, v in previous.topics.items()},
        metadata=previous.metadata,
        provenance={},
        deps=deps,
    )
    runner = ToolRunner(
        specs=[SEARCH_LAW, GET_ARTICLE],
        ctx=tool_ctx,
        emitter=emitter,
        budget=budget,
        trace=deps.trace,
    )
    inp = RunInput(
        run_id="run-qa",
        kind="followup",
        contract=ContractSource(text="contract text"),
        content_origin="sample",
        role="ben_mua",
        upload_date=SIGNED_DATE,
        report_version=1,
        previous=previous,
        question="Phạt vi phạm bao nhiêu?",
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
    return ctx, sink


class TestRunQA:
    """Tests for `run_qa`."""

    @pytest.mark.asyncio
    async def test_run_qa_emits_message_delta_and_disclaimer(self) -> None:
        previous = _previous(_clauses(), _metadata())
        llm = FakeLLM(
            {
                "qa.loop": [
                    FakeLLM.json(
                        {
                            "answer": (
                                "Điều 1 quy định phạt vi phạm 15%. "
                                "Mức phạt này áp dụng cho bên vi phạm."
                            )
                        }
                    )
                ]
            }
        )
        ctx, sink = make_ctx(previous, llm)

        await run_qa(ctx, previous, "Phạt vi phạm bao nhiêu?")

        message_deltas = [e for e in sink.events if e.event == "message_delta"]
        # câu trả lời (theo câu) + dòng miễn trừ
        assert len(message_deltas) >= 2
        # message_delta cuối là dòng miễn trừ trách nhiệm
        assert DISCLAIMER in str(message_deltas[-1].data)
        assert "Báo cáo mang tính tham khảo" in str(message_deltas[-1].data)

    @pytest.mark.asyncio
    async def test_run_qa_citation_not_in_provenance_emits_warning(self) -> None:
        """Trích dẫn chưa qua `get_article` -> message_delta 'chưa kiểm chứng được trích dẫn'."""
        previous = _previous(_clauses(), _metadata())
        llm = FakeLLM(
            {
                "qa.loop": [
                    FakeLLM.json({"answer": "Theo [Điều 2 01/2026/TEST], phạt là 10%."})
                ]
            }
        )
        ctx, sink = make_ctx(previous, llm)

        await run_qa(ctx, previous, "Phạt bao nhiêu?")

        message_deltas = [e for e in sink.events if e.event == "message_delta"]
        warning_found = any(
            "chưa kiểm chứng được trích dẫn" in str(e.data) for e in message_deltas
        )
        assert warning_found
        # dòng cảnh báo chứa trích dẫn
        assert any("Điều 2 01/2026/TEST" in str(e.data) for e in message_deltas)
        # vẫn kết bằng dòng miễn trừ
        assert DISCLAIMER in str(message_deltas[-1].data)

    @pytest.mark.asyncio
    async def test_run_qa_no_report_ready(self) -> None:
        previous = _previous(_clauses(), _metadata())
        llm = FakeLLM({"qa.loop": [FakeLLM.json({"answer": "Câu trả lời."})]})
        ctx, sink = make_ctx(previous, llm)

        await run_qa(ctx, previous, "Câu hỏi?")

        assert not any(e.event == "report_ready" for e in sink.events)

    @pytest.mark.asyncio
    async def test_run_qa_step_started_and_finished(self) -> None:
        previous = _previous(_clauses(), _metadata())
        llm = FakeLLM({"qa.loop": [FakeLLM.json({"answer": "Câu trả lời."})]})
        ctx, sink = make_ctx(previous, llm)

        await run_qa(ctx, previous, "Câu hỏi?")

        step_started = [e for e in sink.events if e.event == "step_started"]
        step_finished = [e for e in sink.events if e.event == "step_finished"]
        assert len(step_started) == 1
        assert len(step_finished) == 1
        assert step_started[0].data["step"] == "QA"

    def test_qa_out_schema(self) -> None:
        assert QAOut(answer="x").answer == "x"
