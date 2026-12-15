"""Test sự kiện có kiểu và sink ghi sự kiện (plan agent Task 3, spec agent §6.2)."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from src.agent.events import (
    STEP_TITLES,
    AgentEvent,
    Emitter,
    ErrorData,
    JsonlSink,
    ListSink,
    RetractedData,
    RunStats,
    StepData,
    StepFinishedData,
    ToolCallData,
    ToolResultData,
)
from src.domain.types import LegalRef
from src.report.schema import Finding


def make_finding() -> Finding:
    return Finding(
        id="f1",
        category="illegal",
        group="L2",
        severity="critical",
        title="Mức phạt vượt mức tối đa",
        clause_id="c3",
        location="Điều 8, khoản 2",
        quote="mức phạt 15% giá trị hợp đồng",
        legal_basis=[LegalRef(law="01/2026/TEST", article="2", label="Điều 2")],
        disadvantaged_parties=[],
        explanation="Mức phạt vượt mức luật cho phép.",
        suggestion="Hạ mức phạt xuống 8%.",
        confidence="high",
        source="llm",
        rule_id=None,
    )


# ---------- Emitter ----------


def test_emit_assigns_increasing_seq_and_same_run_id() -> None:
    sink = ListSink()
    emitter = Emitter("r_sales_v1", sink)

    first = emitter.emit("step_started", StepData(step="B1", title="Hiểu hợp đồng"))
    second = emitter.emit("step_started", StepData(step="B2", title="Lập kế hoạch"))
    third = emitter.emit("step_finished", StepFinishedData(step="B2", summary="Xong"))

    assert [first.seq, second.seq, third.seq] == [1, 2, 3]
    assert {ev.run_id for ev in sink.events} == {"r_sales_v1"}
    assert sink.events == [first, second, third]


def test_emit_dumps_pydantic_model_in_json_mode() -> None:
    finding = make_finding()
    sink = ListSink()

    event = Emitter("r1", sink).emit("finding", finding)

    assert event.event == "finding"
    assert event.data == finding.model_dump(mode="json")
    assert isinstance(event.data, dict)
    assert event.data["id"] == "f1"


def test_emit_accepts_plain_dict_data() -> None:
    sink = ListSink()

    event = Emitter("r1", sink).emit("run_started", {"kind": "initial"})

    assert event.data == {"kind": "initial"}
    assert sink.events == [event]


# ---------- JsonlSink ----------


def test_jsonl_sink_writes_one_line_per_event_with_four_keys(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    emitter = Emitter("r_sales_v1", JsonlSink(path))

    emitter.emit("step_started", StepData(step="B1", title="Hiểu hợp đồng"))
    emitter.emit(
        "tool_call",
        ToolCallData(
            call_id="t1",
            tool="read_contract",
            step="B1",
            by="code",
            args_summary="hợp đồng mua bán, 2 trang",
        ),
    )

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for seq, line in enumerate(lines, start=1):
        payload = json.loads(line)
        assert set(payload) == {"event", "run_id", "seq", "data"}
        assert payload["run_id"] == "r_sales_v1"
        assert payload["seq"] == seq
    assert json.loads(lines[0])["event"] == "step_started"
    assert json.loads(lines[1])["data"] == {
        "call_id": "t1",
        "tool": "read_contract",
        "step": "B1",
        "by": "code",
        "args_summary": "hợp đồng mua bán, 2 trang",
    }


def test_jsonl_sink_keeps_vietnamese_diacritics_unescaped(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    emitter = Emitter("r1", JsonlSink(path))

    emitter.emit(
        "finding_retracted",
        RetractedData(
            id="f1",
            reason="Trích dẫn không khớp nguyên văn hợp đồng",
            replaced_by=None,
        ),
    )

    raw = path.read_text(encoding="utf-8")
    assert "Trích dẫn không khớp nguyên văn hợp đồng" in raw
    assert "\\u" not in raw
    payload = json.loads(raw.splitlines()[0])
    assert payload["data"] == {
        "id": "f1",
        "reason": "Trích dẫn không khớp nguyên văn hợp đồng",
        "replaced_by": None,
    }


# ---------- Hợp đồng interface ----------


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (ToolCallData, ["call_id", "tool", "step", "by", "args_summary"]),
        (ToolResultData, ["call_id", "ok", "summary", "duration_ms"]),
        (StepData, ["step", "title"]),
        (StepFinishedData, ["step", "summary"]),
        (RetractedData, ["id", "reason", "replaced_by"]),
        (
            RunStats,
            [
                "steps",
                "tool_calls",
                "llm_calls",
                "tokens_in",
                "tokens_out",
                "duration_ms",
                "models",
                "incomplete",
                "trace_export_errors",
            ],
        ),
        (ErrorData, ["code", "message", "retryable"]),
    ],
)
def test_event_data_models_match_plan(model: type[BaseModel], expected: list[str]) -> None:
    assert list(model.model_fields) == expected


def test_agent_event_has_exactly_four_fields() -> None:
    assert list(AgentEvent.model_fields) == ["event", "run_id", "seq", "data"]


def test_agent_event_rejects_unknown_event_name() -> None:
    with pytest.raises(ValidationError):
        AgentEvent(event="khong_ton_tai", run_id="r1", seq=1, data={})  # type: ignore[arg-type]


def test_tool_call_data_rejects_unknown_by() -> None:
    with pytest.raises(ValidationError):
        ToolCallData(call_id="t1", tool="echo", step="B3", by="checklist", args_summary="x")  # type: ignore[arg-type]


def test_tool_call_data_rejects_unknown_step() -> None:
    with pytest.raises(ValidationError):
        ToolCallData(call_id="t1", tool="echo", step="B6", by="code", args_summary="x")  # type: ignore[arg-type]


def test_run_stats_serializes_models_and_incomplete() -> None:
    stats = RunStats(
        steps=5,
        tool_calls=7,
        llm_calls=3,
        tokens_in=1200,
        tokens_out=400,
        duration_ms=9500,
        models=["a/model-x"],
        incomplete=False,
    )
    dumped = stats.model_dump(mode="json")
    assert dumped["models"] == ["a/model-x"]
    assert dumped["incomplete"] is False
    json.dumps(dumped)


def test_step_titles_match_plan() -> None:
    assert STEP_TITLES == {
        "B1": "Hiểu hợp đồng",
        "B2": "Lập kế hoạch",
        "B3": "Kiểm tra sai luật",
        "B4": "Kiểm tra bất lợi",
        "B5": "Tự kiểm chứng",
        "QA": "Trả lời câu hỏi",
    }
