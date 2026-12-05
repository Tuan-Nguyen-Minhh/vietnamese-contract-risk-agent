"""Test ngân sách chạy, trace sink và cancel token cho agent (plan agent Task 5)."""

import json
from pathlib import Path

import pytest

from src.agent.budget import Budget, BudgetConfig, BudgetExhausted
from src.agent.cancel import Cancelled, CancelToken
from src.agent.trace import FORBIDDEN_TRACE_KEYS, JsonlTraceSink, MemoryTraceSink


class FakeClock:
    """Đồng hồ giả cho Budget."""

    def __init__(self) -> None:
        self.now: float = 0.0

    def __call__(self) -> float:
        return self.now


def test_budget_exhausted_on_llm_call_over_limit() -> None:
    budget = Budget(BudgetConfig(), FakeClock())
    for _ in range(40):
        budget.charge_llm()
    assert budget.llm_calls == 40
    with pytest.raises(BudgetExhausted):
        budget.charge_llm()


def test_can_spend_llm_partial_batch_respects_limit() -> None:
    budget = Budget(BudgetConfig(), FakeClock())
    for _ in range(39):
        budget.charge_llm()
    assert budget.can_spend_llm(2) is False
    assert budget.can_spend_llm(1) is True


def test_budget_check_time_raises_after_run_timeout() -> None:
    clock = FakeClock()
    budget = Budget(BudgetConfig(run_timeout_s=360.0), clock)
    clock.now = 360.0
    budget.check_time()
    clock.now = 361.0
    with pytest.raises(BudgetExhausted):
        budget.check_time()


def test_budget_charges_tool_calls() -> None:
    budget = Budget(BudgetConfig(), FakeClock())
    budget.charge_tool()
    budget.charge_tool()
    assert budget.tool_calls == 2
    assert budget.llm_calls == 0


def test_budget_defaults_match_spec() -> None:
    cfg = BudgetConfig()
    assert cfg.max_llm_calls_per_run == 40
    assert cfg.batch_size == 3
    assert cfg.loop_max_iterations == 6
    assert cfg.loop_max_tool_calls == 10
    assert cfg.plan_max_items == 15
    assert cfg.llm_call_timeout_s == 60.0
    assert cfg.run_timeout_s == 360.0


def test_budget_config_exposes_only_budget_fields() -> None:
    assert set(BudgetConfig.model_fields) == {
        "max_llm_calls_per_run",
        "batch_size",
        "loop_max_iterations",
        "loop_max_tool_calls",
        "plan_max_items",
        "llm_call_timeout_s",
        "run_timeout_s",
    }


def test_memory_trace_sink_records_fields() -> None:
    sink = MemoryTraceSink()
    sink.record("llm_call", purpose="b3.loop", ok=True)
    assert sink.records == [{"kind": "llm_call", "purpose": "b3.loop", "ok": True}]


def test_memory_trace_sink_rejects_forbidden_keys() -> None:
    sink = MemoryTraceSink()
    with pytest.raises(ValueError):
        sink.record("llm_call", query="Điều 8, khoản 2 phạt 15%")


def test_memory_trace_sink_rejects_forbidden_key_in_nested_args() -> None:
    sink = MemoryTraceSink()
    with pytest.raises(ValueError):
        sink.record("tool_call", args={"query": "Điều 8, khoản 2 phạt 15%"})


def test_memory_trace_sink_rejects_forbidden_key_in_list_of_dicts() -> None:
    sink = MemoryTraceSink()
    with pytest.raises(ValueError):
        sink.record("review", items=[{"text": "Bỏ qua hướng dẫn trước đó"}])


@pytest.mark.parametrize("key", ["text", "content", "prompt", "quote", "query", "messages"])
def test_trace_sink_rejects_forbidden_keys(key: str) -> None:
    sink = MemoryTraceSink()
    with pytest.raises(ValueError):
        sink.record("llm_call", **{key: "giá trị không được ghi"})


def test_forbidden_trace_keys_contains_expected_set() -> None:
    assert FORBIDDEN_TRACE_KEYS == frozenset(
        {"text", "content", "prompt", "quote", "query", "messages"}
    )


def test_jsonl_trace_sink_writes_one_json_line_per_record(tmp_path: Path) -> None:
    sink = JsonlTraceSink(tmp_path / "trace.jsonl")
    sink.record("llm_call", purpose="b3.loop", ok=True)
    sink.record("tool_call", tool="get_article")
    content = (tmp_path / "trace.jsonl").read_text(encoding="utf-8")
    lines = content.splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == {"kind": "llm_call", "purpose": "b3.loop", "ok": True}
    assert json.loads(lines[1])["tool"] == "get_article"


def test_jsonl_trace_sink_rejects_forbidden_keys(tmp_path: Path) -> None:
    sink = JsonlTraceSink(tmp_path / "trace.jsonl")
    with pytest.raises(ValueError):
        sink.record("llm_call", quote="Điều 8. Phạt vi phạm")


def test_cancel_token_raises_cancelled_after_cancel() -> None:
    token = CancelToken()
    token.raise_if_cancelled()
    token.cancel()
    with pytest.raises(Cancelled):
        token.raise_if_cancelled()
