"""Test `LangfuseTraceSink` (plan eval Task 6): ánh xạ, nội dung, mẫu, lỗi nền, độ trễ."""

import inspect
import time
from typing import Any

import pytest

from src.agent.langfuse_sink import LangfuseTraceSink
from src.llm.langfuse_client import SdkLangfuse, langfuse_from_env
from tests.fakes.langfuse import FakeLangfuse


def _observations(fake: FakeLangfuse) -> list[dict[str, Any]]:
    """Observation theo `id`, bản ghi cuối thắng (update cùng id ghi đè)."""
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for call in fake.calls:
        if call["method"] != "observation":
            continue
        if call["id"] not in by_id:
            order.append(call["id"])
        by_id[call["id"]] = call
    return [by_id[i] for i in order]


def _llm_call(sink: LangfuseTraceSink) -> None:
    sink.record(
        "llm_call",
        purpose="b1.metadata",
        provider="prov",
        model="model-x",
        tokens_in=3,
        tokens_out=2,
        latency_ms=5,
        ok=True,
        prompt_versions={"b1": 1},
    )


def test_record_maps_step_llm_tool_guardrail() -> None:
    fake = FakeLangfuse()
    sink = LangfuseTraceSink(fake, "run-1", content=False, tags={"entry": "cli"})
    sink.record("step", step="B1", phase="start")
    _llm_call(sink)
    sink.record(
        "tool_call", tool="segment_clauses", by="code", step="B1",
        duration_ms=4, ok=True, n_results=2,
    )
    sink.record(
        "guardrail", check="quote_match", step="B1", finding_id="f1", action="kept"
    )
    sink.record("step", step="B1", phase="end")
    sink.close(timeout_s=5)

    traces = [c for c in fake.calls if c["method"] == "trace"]
    assert len(traces) == 1
    assert traces[0]["id"] == "run-1"
    assert "entry:cli" in traces[0]["tags"]

    obs = _observations(fake)
    step_span = next(o for o in obs if o["kind"] == "span" and o["name"] == "B1")
    assert step_span["parent_id"] is None
    assert step_span["end"] is not None

    gen = next(o for o in obs if o["kind"] == "generation")
    assert gen["parent_id"] == step_span["id"]
    assert gen["model"] == "model-x"
    assert gen["usage"] == {"input": 3, "output": 2}

    tool_span = next(
        o for o in obs if o["kind"] == "span" and o["name"] == "segment_clauses"
    )
    assert tool_span["parent_id"] == step_span["id"]

    event = next(o for o in obs if o["kind"] == "event" and o["name"] == "guardrail")
    assert event["metadata"]["check"] == "quote_match"
    assert event["metadata"]["finding_id"] == "f1"
    assert event["metadata"]["action"] == "kept"

    # content=False: không observation nào mang input/output.
    assert all(o["input"] is None and o["output"] is None for o in obs)


def test_record_rejects_forbidden_keys_when_no_content() -> None:
    fake = FakeLangfuse()
    sink = LangfuseTraceSink(fake, "run-1", content=False, tags={})
    with pytest.raises(ValueError):
        sink.record("x", prompt="bi mat")
    sink.close(timeout_s=5)
    # Khóa cấm bị từ chối đồng bộ: không trace/observation nào được gửi (chỉ flush khi đóng).
    assert all(c["method"] == "flush" for c in fake.calls)


def test_record_content_attaches_io_to_generation() -> None:
    fake = FakeLangfuse()
    sink = LangfuseTraceSink(fake, "run-1", content=True, tags={"entry": "eval"})
    sink.record("step", step="B1", phase="start")
    _llm_call(sink)
    messages = [{"role": "user", "content": "noi dung mau"}]
    sink.record_content(
        "llm_io", purpose="b1.metadata", messages=messages, output="ket qua", tool_calls=[]
    )
    sink.record("step", step="B1", phase="end")
    sink.close(timeout_s=5)

    gen = next(o for o in _observations(fake) if o["kind"] == "generation")
    assert gen["input"] == messages
    assert gen["output"] == "ket qua"


def test_sample_rate_zero_sends_nothing() -> None:
    fake = FakeLangfuse()
    sink = LangfuseTraceSink(fake, "run-1", content=False, tags={}, sample_rate=0.0)
    sink.record("step", step="B1", phase="start")
    sink.close(timeout_s=5)
    assert fake.calls == []


def test_client_failure_never_raises_and_counts_errors() -> None:
    fake = FakeLangfuse(fail=ConnectionError("down"))
    sink = LangfuseTraceSink(fake, "run-1", content=False, tags={})
    sink.record("step", step="B1", phase="start")  # không ném
    sink.close(timeout_s=5)
    assert sink.errors > 0


def test_record_nonblocking_and_close_times_out() -> None:
    fake = FakeLangfuse(delay_s=5.0)
    sink = LangfuseTraceSink(fake, "run-1", content=False, tags={})
    start = time.monotonic()
    for i in range(100):
        sink.record("other", i=i)
    assert time.monotonic() - start < 0.5

    start = time.monotonic()
    sink.close(timeout_s=0.2)
    assert time.monotonic() - start < 1.0
    assert sink.errors > 0


def test_langfuse_from_env_missing_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"):
        monkeypatch.delenv(name, raising=False)
    assert langfuse_from_env() is None


def test_sdk_langfuse_delegates_to_injected_client() -> None:
    stub = FakeLangfuse()
    client: Any = SdkLangfuse(stub)
    client.trace(id="run-1", name="run", tags=["entry:cli"], metadata={})
    assert stub.calls[0]["method"] == "trace"


def test_build_services_has_no_trace_content_param() -> None:
    from src.api.services import build_services

    assert "trace_content" not in inspect.signature(build_services).parameters
