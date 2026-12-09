"""Tests for `run_agent` runner (plan agent Task 18; spec §6.1, §8, §14)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from src.agent.cancel import CancelToken
from src.agent.context import (
    AgentConfig,
    AgentDeps,
    ContractSource,
    PreviousRun,
    RunInput,
)
from src.agent.events import ListSink
from src.agent.runner import run_agent
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Assumption, Clause, Metadata, Party, RunKind
from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse, Message
from src.prompts.loader import PromptSet
from src.report.schema import DISCLAIMER, Report
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.tools.read_contract import ContractText

SIGNED_DATE = date(2026, 3, 15)
CONTRACT_TEXT = "Điều 1. Nội dung hợp đồng mẫu.\nBên bán và bên mua ký kết hợp đồng."

#: script FakeLLM tối thiểu cho một lượt `initial` (B1→B5)
def _initial_script() -> dict[str, list[LLMResponse]]:
    return {
        "b1.metadata": [
            FakeLLM.json(
                {
                    "contract_type": "mua_ban_hang_hoa",
                    "title": "Hợp đồng mua bán",
                    "parties": [
                        {"id": "p1", "name": "Công ty A", "role_code": "ben_ban"},
                        {"id": "p2", "name": "Công ty B", "role_code": "ben_mua"},
                    ],
                    "signed_date": "2026-03-15",
                    "value": "1 tỷ VND",
                    "uncertain": [],
                    "clause_topics": {"c1": ["phat_vi_pham"]},
                }
            )
        ],
        "b2.plan": [
            FakeLLM.json(
                {
                    "items": [
                        {
                            "clause_ids": ["c1"],
                            "checks": ["illegal", "unfavorable"],
                            "reason": "điều khoản cần kiểm",
                        }
                    ]
                }
            )
        ],
        "b3.loop": [FakeLLM.json({"findings": []})],
        "b4.loop": [FakeLLM.json({"findings": []})],
    }


def _make_deps(llm: FakeLLM, **overrides: object) -> AgentDeps:
    cfg = AgentConfig()
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=MemoryTraceSink(),
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=cfg,
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    for key, value in overrides.items():
        setattr(deps, key, value)
    return deps


def _clauses() -> list[Clause]:
    return [
        Clause(
            id="c1",
            label="Điều 1, khoản 1",
            heading="Nội dung",
            text="Nội dung hợp đồng mẫu.",
            start=0,
            end=22,
        )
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


def _report(metadata: Metadata) -> Report:
    return Report(
        version=1,
        metadata=metadata,
        assumptions=[],
        findings=[],
        incomplete=False,
        incomplete_reasons=[],
        disclaimer=DISCLAIMER,
        verified_on=metadata.signed_date,
    )


def _previous_run(assumptions: list[Assumption] | None = None) -> PreviousRun:
    metadata = _metadata()
    return PreviousRun(
        contract=ContractText(
            text=CONTRACT_TEXT, pages=1, chars=len(CONTRACT_TEXT), ocr_used=False
        ),
        clauses=_clauses(),
        metadata=metadata,
        assumptions=assumptions or [],
        topics={"c1": ["phat_vi_pham"]},
        report=_report(metadata),
    )


class TestRunAgentInitial:
    @pytest.mark.asyncio
    async def test_run_agent_initial_full_run(self) -> None:
        """Lượt initial đầy đủ với FakeLLM (plan Task 18 Step 1)."""
        deps = _make_deps(FakeLLM(_initial_script()))
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "done"
        assert result.report is not None
        assert result.snapshot is not None

        events = sink.events
        # sự kiện đầu run_started, cuối run_finished
        assert events[0].event == "run_started"
        assert events[0].data["kind"] == "initial"
        assert events[-1].event == "run_finished"
        # seq liên tục từ 1
        seqs = [e.seq for e in events]
        assert seqs == list(range(1, len(events) + 1))
        # mọi tool_call có đúng một tool_result cùng call_id
        tool_calls = [e for e in events if e.event == "tool_call"]
        tool_results = [e for e in events if e.event == "tool_result"]
        call_ids = sorted(e.data["call_id"] for e in tool_calls)
        result_ids = sorted(e.data["call_id"] for e in tool_results)
        assert len(call_ids) == len(set(call_ids))
        assert call_ids == result_ids
        # có report_ready
        assert any(e.event == "report_ready" for e in events)
        # run_finished.stats
        stats = events[-1].data["stats"]
        assert stats["incomplete"] is False
        assert result.stats.incomplete is False

    @pytest.mark.asyncio
    async def test_run_agent_read_contract_error(self) -> None:
        """read_contract lỗi -> `error` `unreadable_file`, không `run_finished`, snapshot None."""
        deps = _make_deps(FakeLLM({}))
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(path=str(Path("/nonexistent") / "nope.txt")),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        assert result.snapshot is None
        assert result.report is None
        events = sink.events
        assert events[-1].event == "error"
        assert events[-1].data["code"] == "unreadable_file"
        assert not any(e.event == "run_finished" for e in events)

    @pytest.mark.asyncio
    async def test_snapshot_roundtrip_json(self) -> None:
        """`PreviousRun` round-trip JSON bằng chính nó; snapshot sau lượt initial đầy đủ."""
        deps = _make_deps(FakeLLM(_initial_script()))
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.snapshot is not None
        restored = PreviousRun.model_validate_json(result.snapshot.model_dump_json())
        assert restored == result.snapshot
        assert restored.model_dump_json() == result.snapshot.model_dump_json()

    @pytest.mark.asyncio
    async def test_cancel_before_b3(self) -> None:
        """cancel() trước B3 -> error `cancelled`, snapshot không None, không run_finished."""
        token = CancelToken()

        def cancel_and_plan(messages: list[Message]) -> LLMResponse:
            token.cancel()
            return FakeLLM.json({"items": []})

        script = _initial_script()
        script["b2.plan"] = [cancel_and_plan]  # type: ignore[list-item]

        deps = _make_deps(FakeLLM(script), cancel=token)
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        assert result.snapshot is not None  # B1 đã hoàn tất
        events = sink.events
        assert events[-1].event == "error"
        assert events[-1].data["code"] == "cancelled"
        assert events[-1].data["retryable"] is True
        assert not any(e.event == "run_finished" for e in events)
        assert not any(e.event == "report_ready" for e in events)

    def test_previous_run_roundtrip_json(self) -> None:
        """`PreviousRun` model_dump_json -> model_validate_json ra lại đúng (backend lưu jsonb)."""
        previous = _previous_run(
            assumptions=[
                Assumption(
                    id="a1",
                    field="signed_date",
                    value=SIGNED_DATE.isoformat(),
                    text="Hợp đồng không ghi ngày ký.",
                    editable=True,
                )
            ]
        )
        json_str = previous.model_dump_json()
        restored = PreviousRun.model_validate_json(json_str)
        assert restored == previous
        assert restored.model_dump_json() == json_str


class TestRunAgentRerun:
    @pytest.mark.asyncio
    async def test_rerun_signed_date_edit(self) -> None:
        """rerun edit signed_date: không read_contract/segment_clauses; ngày ký mới; version."""
        previous = _previous_run(
            assumptions=[
                Assumption(
                    id="a1",
                    field="signed_date",
                    value=SIGNED_DATE.isoformat(),
                    text="Hợp đồng không ghi ngày ký; tạm lấy ngày tải lên.",
                    editable=True,
                )
            ]
        )
        script = {
            "b2.plan": [FakeLLM.json({"items": []})],
            "b3.loop": [FakeLLM.json({"findings": []})],
            "b4.loop": [FakeLLM.json({"findings": []})],
        }
        deps = _make_deps(FakeLLM(script))
        inp = RunInput(
            run_id="run-2",
            kind="rerun",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
            report_version=2,
            previous=previous,
            edits=[
                # dạng "ngày d tháng m năm yyyy" tiếng Việt
                {"assumption_id": "a1", "value": "ngày 15 tháng 4 năm 2026"}
            ],
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "done"
        assert result.report is not None
        assert result.report.version == 2
        # không có tool_call read_contract / segment_clauses
        events = sink.events
        tool_names = [e.data["tool"] for e in events if e.event == "tool_call"]
        assert "read_contract" not in tool_names
        assert "segment_clauses" not in tool_names
        # metadata.signed_date mới (không dạng phải bắt theo d.m.yyyy... ở đây ngày 15/4/2026)
        assert result.report.metadata.signed_date == date(2026, 4, 15)
        # report_ready.version == inp.report_version
        report_ready = [e for e in events if e.event == "report_ready"]
        assert len(report_ready) == 1
        assert report_ready[0].data["version"] == 2
        # metadata phát lại trong bước B1 không có tool call ở bước B1
        b1_tool_calls = [
            e for e in events if e.event == "tool_call" and e.data.get("step") == "B1"
        ]
        assert b1_tool_calls == []
        # metadata event mới đã phát lại
        metadata_events = [e for e in events if e.event == "metadata"]
        assert metadata_events
        assert metadata_events[-1].data["signed_date"] == date(2026, 4, 15).isoformat()

    @pytest.mark.asyncio
    async def test_rerun_invalid_edit(self) -> None:
        """edit không phân tích được -> error `invalid_edit`, không chạy tiếp."""
        previous = _previous_run(
            assumptions=[
                Assumption(
                    id="a1",
                    field="signed_date",
                    value=SIGNED_DATE.isoformat(),
                    text="...",
                    editable=True,
                )
            ]
        )
        deps = _make_deps(FakeLLM({}))
        inp = RunInput(
            run_id="run-2",
            kind="rerun",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
            report_version=2,
            previous=previous,
            edits=[{"assumption_id": "a1", "value": "tháng sau"}],
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        events = sink.events
        assert events[-1].event == "error"
        assert events[-1].data["code"] == "invalid_edit"
        assert not any(e.event == "run_finished" for e in events)
        assert not any(e.event == "report_ready" for e in events)


class TestRunAgentFollowup:
    @pytest.mark.asyncio
    async def test_followup_citation_not_verified(self) -> None:
        """followup: trích `[Điều 2 01/2026/TEST]` không qua get_article -> message_delta."""
        previous = _previous_run()
        llm = FakeLLM(
            {"qa.loop": [FakeLLM.json({"answer": "Theo [Điều 2 01/2026/TEST], phạt là 10%."})]}
        )
        deps = _make_deps(llm)
        inp = RunInput(
            run_id="run-2",
            kind="followup",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
            report_version=1,
            previous=previous,
            question="Phạt bao nhiêu?",
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "done"
        assert result.report is None
        assert result.snapshot is None
        events = sink.events
        assert not any(e.event == "report_ready" for e in events)
        message_deltas = [e for e in events if e.event == "message_delta"]
        assert any("chưa kiểm chứng được trích dẫn" in str(e.data) for e in message_deltas)
        assert events[-1].event == "run_finished"

    def test_run_kind_values(self) -> None:
        assert set(RunKind.__args__) == {"initial", "followup", "rerun"} # type: ignore[attr-defined]


class TestRunAgentErrors:
    @pytest.mark.asyncio
    async def test_unexpected_error_becomes_internal(self) -> None:
        """Lỗi lạ -> error `internal` `Lỗi hệ thống`, không run_finished, trace chỉ tên lớp lỗi."""

        class ExplodingCancel(CancelToken):
            def raise_if_cancelled(self) -> None:
                raise RuntimeError("boom-secret-detail")

        trace = MemoryTraceSink()
        deps = _make_deps(FakeLLM({}), cancel=ExplodingCancel(), trace=trace)
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        events = sink.events
        error_events = [e for e in events if e.event == "error"]
        assert len(error_events) == 1
        assert error_events[0].data["code"] == "internal"
        assert error_events[0].data["message"] == "Lỗi hệ thống"
        assert error_events[0].data["retryable"] is True
        assert not any(e.event == "run_finished" for e in events)
        # không lộ nội dung lỗi nội bộ
        assert "boom-secret-detail" not in str(error_events[0].data)
        # trace chỉ ghi tên lớp lỗi
        error_records = [r for r in trace.records if r.get("kind") == "error"]
        assert error_records
        assert error_records[0].get("error_type") == "RuntimeError"
        assert "boom-secret-detail" not in str(error_records)

    @pytest.mark.asyncio
    async def test_no_run_finished_after_error(self) -> None:
        """Sau `error` không phát `run_finished`."""
        deps = _make_deps(FakeLLM({}))
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(path=str(Path("/nonexistent") / "x.txt")),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        kinds = [e.event for e in sink.events]
        assert kinds[-1] == "error"
        assert "run_finished" not in kinds[kinds.index("error") + 1 :]


class _AdvancingClock:
    """Đồng hồ giả: mỗi lần gọi tiến thêm `step` giây (mô phỏng lượt chạy tốn thời gian)."""

    def __init__(self, step: float) -> None:
        self._t = -step
        self._step = step

    def __call__(self) -> float:
        self._t += self._step
        return self._t


class TestRunAgentBudget:
    @pytest.mark.asyncio
    async def test_budget_exhausted_before_b2_still_reports_incomplete(self) -> None:
        """Hết ngân sách thời gian sau B1: bỏ B2-B4, B5 vẫn chạy, báo cáo incomplete.

        Spec agent §14: hết ngân sách -> báo cáo có incomplete:true và lý do
        `budget_exhausted`, không rơi vào lỗi `internal`.
        """
        from src.agent.budget import BudgetConfig

        clock = _AdvancingClock(100.0)
        deps = _make_deps(
            FakeLLM(_initial_script()),
            clock=clock,
            config=AgentConfig(budget=BudgetConfig(run_timeout_s=250.0)),
        )
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "incomplete"
        assert result.report is not None
        assert result.report.incomplete is True
        assert "budget_exhausted" in result.report.incomplete_reasons
        assert not any(e.event == "error" for e in sink.events)
        assert sink.events[-1].event == "run_finished"

    @pytest.mark.asyncio
    async def test_budget_exhausted_before_b1_is_budget_error_not_internal(self) -> None:
        """Hết ngân sách ngay trước B1 (chưa có snapshot) -> error `budget_exhausted`."""
        clock = _AdvancingClock(100_000.0)
        deps = _make_deps(FakeLLM(_initial_script()), clock=clock)
        inp = RunInput(
            run_id="run-1",
            kind="initial",
            contract=ContractSource(text=CONTRACT_TEXT),
            content_origin="sample",
            role="ben_mua",
            upload_date=SIGNED_DATE,
        )
        sink = ListSink()

        result = await run_agent(inp, sink, deps)

        assert result.status == "error"
        error_events = [e for e in sink.events if e.event == "error"]
        assert len(error_events) == 1
        assert error_events[0].data["code"] == "budget_exhausted"
