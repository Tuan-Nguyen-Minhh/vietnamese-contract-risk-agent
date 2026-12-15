"""Tests cho trace sink mở rộng của eval (plan eval Task 5): nội dung, composite, cổng cấu hình."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import AgentConfig, AgentDeps, ContractSource, RunInput
from src.agent.events import ListSink
from src.agent.runner import run_agent
from src.agent.trace import (
    FORBIDDEN_TRACE_KEYS,
    CompositeTraceSink,
    ConfigError,
    JsonlTraceSink,
    MemoryTraceSink,
    build_trace_sinks,
)
from src.domain.codes import load_codes
from src.llm.client import LLMClient
from src.llm.config import LLMConfig, ProviderConfig
from src.llm.fake import FakeLLM
from src.llm.ratelimit import InMemoryUsageStore
from src.llm.types import LLMResponse, Message
from src.prompts.loader import PromptSet
from src.report.schema import Finding
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.runs.trace import BufferedTraceSink

SIGNED_DATE = date(2026, 3, 15)
CONTRACT_TEXT = "Điều 1. Nội dung hợp đồng mẫu.\nBên bán và bên mua ký kết hợp đồng."


class ContentSink:
    """Sink giả có `wants_content=True`: ghi cả `record` lẫn `record_content`."""

    wants_content = True

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.content_records: list[dict[str, Any]] = []

    def record(self, kind: str, **fields: Any) -> None:
        self.records.append({"kind": kind, **fields})

    def record_content(self, kind: str, **fields: Any) -> None:
        self.content_records.append({"kind": kind, **fields})


class ExplodingSink:
    """Sink luôn ném lỗi khi `record` để kiểm tra composite cô lập lỗi."""

    wants_content = False

    def __init__(self) -> None:
        self.record_calls = 0

    def record(self, kind: str, **fields: Any) -> None:
        self.record_calls += 1
        raise RuntimeError("sink hỏng")

    def record_content(self, kind: str, **fields: Any) -> None:
        raise RuntimeError("sink hỏng")


class CountingNoContentSink:
    """Sink không nhận nội dung nhưng đếm số lần bị gọi `record_content`."""

    wants_content = False

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.content_calls = 0

    def record(self, kind: str, **fields: Any) -> None:
        self.records.append({"kind": kind, **fields})

    def record_content(self, kind: str, **fields: Any) -> None:
        self.content_calls += 1


# ---------------------------------------------------------------------------
# build_trace_sinks: cổng cấu hình nội dung (spec eval §9.4)
# ---------------------------------------------------------------------------


def test_build_trace_sinks_rejects_content_for_api() -> None:
    with pytest.raises(ConfigError, match="trace_content chỉ dùng cho eval trên hợp đồng mẫu"):
        build_trace_sinks(
            entry="api",
            content_origin="sample",
            trace_content=True,
            run_id="r1",
            base=[],
            langfuse=None,
        )


def test_build_trace_sinks_rejects_content_for_upload() -> None:
    with pytest.raises(ConfigError, match="trace_content chỉ dùng cho eval trên hợp đồng mẫu"):
        build_trace_sinks(
            entry="eval",
            content_origin="upload",
            trace_content=True,
            run_id="r1",
            base=[],
            langfuse=None,
        )


def test_build_trace_sinks_eval_sample_ok_and_factory_args() -> None:
    captured: dict[str, Any] = {}
    content_sink = ContentSink()

    def factory(run_id: str, content: bool, tags: dict[str, str]) -> ContentSink:
        captured["run_id"] = run_id
        captured["content"] = content
        captured["tags"] = tags
        return content_sink

    base_sink = MemoryTraceSink()
    trace = build_trace_sinks(
        entry="eval",
        content_origin="sample",
        trace_content=True,
        run_id="r1",
        base=[base_sink],
        langfuse=factory,
    )

    assert captured == {
        "run_id": "r1",
        "content": True,
        "tags": {"entry": "eval", "content_origin": "sample"},
    }
    assert trace.wants_content is True
    assert trace.sinks == [base_sink, content_sink]


def test_build_trace_sinks_no_langfuse_factory() -> None:
    base_sink = MemoryTraceSink()
    trace = build_trace_sinks(
        entry="cli",
        content_origin="upload",
        trace_content=False,
        run_id="r1",
        base=[base_sink],
        langfuse=None,
    )
    assert trace.sinks == [base_sink]
    assert trace.wants_content is False


# ---------------------------------------------------------------------------
# Composite: cô lập lỗi, định tuyến nội dung
# ---------------------------------------------------------------------------


def test_composite_record_isolates_failing_sink() -> None:
    memory = MemoryTraceSink()
    trace = CompositeTraceSink([memory, ExplodingSink()])

    trace.record("step", step="B1", phase="start")

    assert memory.records == [{"kind": "step", "step": "B1", "phase": "start"}]
    assert trace.errors == 1


def test_composite_record_content_only_to_wanting_sinks() -> None:
    memory = MemoryTraceSink()
    content = ContentSink()
    trace = CompositeTraceSink([memory, content])

    trace.record_content("llm_io", purpose="b1.metadata", output="x")

    assert content.content_records == [{"kind": "llm_io", "purpose": "b1.metadata", "output": "x"}]
    assert memory.records == []
    assert trace.errors == 0


def test_memory_jsonl_and_buffered_never_want_content(tmp_path: Path) -> None:
    memory = MemoryTraceSink()
    assert memory.wants_content is False
    memory.record_content("llm_io", messages=[{"role": "user", "content": "bí mật"}])
    assert memory.records == []

    jsonl_path = tmp_path / "trace.jsonl"
    jsonl = JsonlTraceSink(jsonl_path)
    assert jsonl.wants_content is False
    jsonl.record_content("llm_io", messages=[{"role": "user", "content": "bí mật"}])
    assert not jsonl_path.exists() or jsonl_path.read_text(encoding="utf-8") == ""

    buffered = BufferedTraceSink()
    assert buffered.wants_content is False
    buffered.record_content("tool_io", args={"query": "bí mật"})
    assert buffered.lines == []


# ---------------------------------------------------------------------------
# LLMClient: ghi llm_io chỉ khi sink muốn nội dung; ghi cost_usd
# ---------------------------------------------------------------------------


class _StubAdapter:
    async def complete(self, provider, messages, tools, json_mode, timeout_s):  # type: ignore[no-untyped-def]
        return LLMResponse(
            content="ok",
            tool_calls=[],
            tokens_in=1000,
            tokens_out=500,
            provider=provider.name,
            model=provider.model,
            latency_ms=0,
        )


def _client_cfg() -> LLMConfig:
    return LLMConfig(
        providers=[
            ProviderConfig(
                name="provider_a",
                base_url="https://api.a.com/v1",
                model="model-a",
                api_key_env="PROVIDER_A_KEY",
                supports_tools=True,
                supports_json=True,
                rpm=30,
                rpd=1000,
                trains_on_data=True,
                price_in_per_mtok=1.0,
                price_out_per_mtok=2.0,
                family="fam_a",
            )
        ],
        routes={"b1.metadata": ["provider_a"]},
    )


async def _fake_sleep(_seconds: float) -> None:
    return None


def _make_client(trace: Any) -> LLMClient:
    return LLMClient(
        cfg=_client_cfg(),
        adapters={"provider_a": _StubAdapter()},
        budget=Budget(
            BudgetConfig(max_llm_calls_per_run=40, llm_call_timeout_s=60.0),
            clock=lambda: 0.0,
        ),
        trace=trace,
        usage=InMemoryUsageStore(),
        sleep=_fake_sleep,
        clock=lambda: 0.0,
    )


@pytest.mark.asyncio
async def test_llm_client_does_not_call_record_content_when_sink_unwilling() -> None:
    sink = CountingNoContentSink()
    client = _make_client(sink)

    await client.call(
        "b1.metadata", [Message(role="user", content="xin chào")], content_origin="sample"
    )

    assert sink.content_calls == 0
    assert [r["kind"] for r in sink.records] == ["llm_call"]


@pytest.mark.asyncio
async def test_llm_client_records_content_and_cost_when_sink_willing() -> None:
    sink = ContentSink()
    client = _make_client(CompositeTraceSink([sink]))

    await client.call(
        "b1.metadata", [Message(role="user", content="xin chào")], content_origin="sample"
    )

    assert len(sink.content_records) == 1
    llm_io = sink.content_records[0]
    assert llm_io["kind"] == "llm_io"
    assert llm_io["purpose"] == "b1.metadata"
    assert llm_io["provider"] == "provider_a"
    assert llm_io["model"] == "model-a"
    assert llm_io["messages"][0]["role"] == "user"
    assert llm_io["messages"][0]["content"] == "xin chào"
    assert llm_io["output"] == "ok"
    assert llm_io["tool_calls"] == []
    llm_call = [r for r in sink.records if r["kind"] == "llm_call"][0]
    assert llm_call["cost_usd"] == pytest.approx(1000 * 1.0 / 1e6 + 500 * 2.0 / 1e6)


# ---------------------------------------------------------------------------
# run_agent với FakeLLM ở chế độ nội dung: llm_io, cặp step B1..B5, JSONL sạch
# ---------------------------------------------------------------------------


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


def _assert_no_forbidden_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            assert key not in FORBIDDEN_TRACE_KEYS
            _assert_no_forbidden_keys(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_forbidden_keys(item)


@pytest.mark.asyncio
async def test_run_agent_content_mode_llm_io_steps_and_clean_jsonl(tmp_path: Path) -> None:
    jsonl_path = tmp_path / "trace.jsonl"
    content_sink = ContentSink()
    trace = build_trace_sinks(
        entry="eval",
        content_origin="sample",
        trace_content=True,
        run_id="run-1",
        base=[JsonlTraceSink(jsonl_path), ExplodingSink()],
        langfuse=lambda run_id, content, tags: content_sink,
    )
    deps = AgentDeps(
        llm=FakeLLM(_initial_script(), trace=trace),
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=trace,
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=AgentConfig(),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    inp = RunInput(
        run_id="run-1",
        kind="initial",
        contract=ContractSource(text=CONTRACT_TEXT),
        content_origin="sample",
        role="ben_mua",
        upload_date=SIGNED_DATE,
    )

    result = await run_agent(inp, ListSink(), deps)

    assert result.status == "done"
    llm_ios = [r for r in content_sink.content_records if r["kind"] == "llm_io"]
    assert llm_ios
    assert any("messages" in r for r in llm_ios)
    tool_ios = [r for r in content_sink.content_records if r["kind"] == "tool_io"]
    assert tool_ios
    step_records = [
        (r["step"], r["phase"]) for r in content_sink.records if r["kind"] == "step"
    ]
    assert step_records == [
        ("B1", "start"),
        ("B1", "end"),
        ("B2", "start"),
        ("B2", "end"),
        ("B3", "start"),
        ("B3", "end"),
        ("B4", "start"),
        ("B4", "end"),
        ("B5", "start"),
        ("B5", "end"),
    ]
    lines = jsonl_path.read_text(encoding="utf-8").splitlines()
    assert lines
    for line in lines:
        _assert_no_forbidden_keys(json.loads(line))
    assert result.stats is not None
    assert result.stats.trace_export_errors >= 1


# ---------------------------------------------------------------------------
# Finding checklist: rule_id phải là "checklist:<topic>"
# ---------------------------------------------------------------------------


def _checklist_finding(rule_id: str | None) -> Finding:
    return Finding(
        id="f1",
        category="unfavorable",
        group="B2",
        severity="medium",
        title="Thiếu điều khoản: Bảo hành",
        clause_id=None,
        location="Toàn hợp đồng",
        quote=None,
        legal_basis=[],
        disadvantaged_parties=["p1"],
        explanation="Thiếu điều khoản bảo hành.",
        suggestion="Bổ sung điều khoản bảo hành.",
        confidence="medium",
        source="checklist",
        rule_id=rule_id,
    )


def test_finding_checklist_rule_id_prefix() -> None:
    assert _checklist_finding("checklist:bao_hanh").rule_id == "checklist:bao_hanh"
    assert _checklist_finding(None).rule_id is None
    with pytest.raises(ValidationError):
        _checklist_finding("bao_hanh")
