"""Test B1 (plan agent Task 13): ngữ cảnh lượt chạy + hiểu hợp đồng."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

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
from src.agent.steps.b1 import run_b1
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import RoleCode
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.tools.extract_metadata import EXTRACT_METADATA
from src.tools.read_contract import READ_CONTRACT
from src.tools.registry import ToolContext, ToolRunner
from src.tools.segment_clauses import SEGMENT_CLAUSES

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
REPO_ROOT = Path(__file__).resolve().parents[3]

CONTRACT_PATH = FIXTURES / "contracts" / "mua_ban_hang_hoa.txt"
UPLOAD_DATE = date(2026, 3, 20)

METADATA_BASE: dict[str, object] = {
    "contract_type": "mua_ban_hang_hoa",
    "title": "Hợp đồng mua bán hàng hóa",
    "parties": [
        {"id": "p1", "name": "Công ty Cổ phần Bắc Nam (giả)", "role_code": "ben_ban"},
        {"id": "p2", "name": "Công ty TNHH Minh Anh (giả)", "role_code": "ben_mua"},
    ],
    "signed_date": "2026-03-15",
    "value": None,
    "uncertain": [],
}


def _metadata(**overrides: object) -> dict[str, object]:
    data = dict(METADATA_BASE)
    data.update(overrides)
    return data


def make_ctx(
    *,
    llm: FakeLLM,
    role: RoleCode = "auto",
    contract: ContractSource | None = None,
    metadata_max_chars: int = 40000,
    topic_batch_size: int = 25,
) -> tuple[RunContext, ListSink]:
    sink = ListSink()
    emitter = Emitter(run_id="run-test", sink=sink)
    cfg = BudgetConfig()
    budget = Budget(cfg=cfg, clock=lambda: 0.0)
    tool_ctx = ToolContext(
        signed_date=None,
        contract_text="",
        clauses=[],
        topics={},
        metadata=None,
        provenance={},
    )
    config = AgentConfig(
        budget=cfg,
        metadata_max_chars=metadata_max_chars,
        topic_batch_size=topic_batch_size,
    )
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=MemoryTraceSink(),
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=config,
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    runner = ToolRunner(
        specs=[READ_CONTRACT, SEGMENT_CLAUSES, EXTRACT_METADATA],
        ctx=tool_ctx,
        emitter=emitter,
        budget=budget,
        trace=deps.trace,
    )
    inp = RunInput(
        run_id="run-test",
        kind="initial",
        contract=contract or ContractSource(path=str(CONTRACT_PATH)),
        content_origin="sample",
        role=role,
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
    return ctx, sink


# ---------------------------------------------------------------------------
# Giả định theo bảng spec §7.1
# ---------------------------------------------------------------------------


async def test_signed_date_null_creates_assumption_with_upload_date() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata(signed_date=None))]})
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert result.metadata.signed_date == UPLOAD_DATE
    assert ctx.tool_ctx.signed_date == UPLOAD_DATE
    signed = [a for a in result.assumptions if a.field == "signed_date"]
    assert len(signed) == 1
    assert signed[0].value == UPLOAD_DATE.isoformat()
    assert signed[0].editable is True
    assert signed[0].text == (
        f"Hợp đồng không ghi ngày ký; tạm lấy ngày tải lên {UPLOAD_DATE.strftime('%d/%m/%Y')}."
    )


async def test_signed_date_in_uncertain_creates_assumption() -> None:
    llm = FakeLLM(
        script={"b1.metadata": [FakeLLM.json(_metadata(uncertain=["signed_date"]))]}
    )
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert result.metadata.signed_date == UPLOAD_DATE
    assert any(a.field == "signed_date" for a in result.assumptions)


async def test_unknown_contract_type_maps_to_khac_with_assumption() -> None:
    llm = FakeLLM(
        script={"b1.metadata": [FakeLLM.json(_metadata(contract_type="xay_dung_xyz"))]}
    )
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert result.metadata.contract_type == "khac"
    assert result.metadata.contract_type_label == "Khác"
    assert any(a.field == "contract_type" for a in result.assumptions)


async def test_contract_type_khac_creates_assumption() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata(contract_type="khac"))]})
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert result.metadata.contract_type == "khac"
    assert any(a.field == "contract_type" for a in result.assumptions)


async def test_contract_type_in_uncertain_creates_assumption() -> None:
    llm = FakeLLM(
        script={
            "b1.metadata": [FakeLLM.json(_metadata(uncertain=["contract_type"]))]
        }
    )
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert result.metadata.contract_type == "mua_ban_hang_hoa"
    assert any(a.field == "contract_type" for a in result.assumptions)


async def test_role_matching_marks_user_party_without_assumption() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm, role="ben_mua")
    result = await run_b1(ctx)

    p1 = next(p for p in result.metadata.parties if p.id == "p1")
    p2 = next(p for p in result.metadata.parties if p.id == "p2")
    assert p2.is_user is True
    assert p1.is_user is False
    assert result.metadata.user_party == "ben_mua"
    assert not any(a.field == "user_party" for a in result.assumptions)


async def test_role_without_matching_party_creates_user_party_assumption() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm, role="nguoi_lao_dong")
    result = await run_b1(ctx)

    assert not any(p.is_user for p in result.metadata.parties)
    assert result.metadata.user_party_guessed is True
    assert any(a.field == "user_party" for a in result.assumptions)


async def test_role_auto_marks_no_user_party() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm, role="auto")
    result = await run_b1(ctx)

    assert not any(p.is_user for p in result.metadata.parties)
    assert result.metadata.user_party == "auto"
    assert result.metadata.user_party_guessed is False
    assert not any(a.field == "user_party" for a in result.assumptions)


# ---------------------------------------------------------------------------
# Thứ tự sự kiện
# ---------------------------------------------------------------------------


async def test_event_order() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata(signed_date=None))]})
    ctx, sink = make_ctx(llm=llm, role="ben_mua")
    await run_b1(ctx)

    events = [ev.event for ev in sink.events]
    assert events[0] == "step_started"
    assert events[1] == "step_started" or events[1] == "tool_call"
    # step_started(B1) đầu tiên
    assert sink.events[0].event == "step_started"
    assert sink.events[0].data["step"] == "B1"

    # 3 cặp tool_call/tool_result
    tool_calls = [ev for ev in sink.events if ev.event == "tool_call"]
    tool_results = [ev for ev in sink.events if ev.event == "tool_result"]
    assert len(tool_calls) == 3
    assert len(tool_results) == 3
    assert [ev.data["tool"] for ev in tool_calls] == [
        "read_contract",
        "segment_clauses",
        "extract_metadata",
    ]
    call_ids = [ev.data["call_id"] for ev in tool_calls]
    assert sorted(call_ids) == sorted(ev.data["call_id"] for ev in tool_results)

    # metadata rồi assumption rồi step_finished
    idx_metadata = next(i for i, ev in enumerate(sink.events) if ev.event == "metadata")
    idx_assumption = [i for i, ev in enumerate(sink.events) if ev.event == "assumption"]
    idx_finished = next(i for i, ev in enumerate(sink.events) if ev.event == "step_finished")
    last_tool_result = max(
        i for i, ev in enumerate(sink.events) if ev.event == "tool_result"
    )
    assert last_tool_result < idx_metadata
    assert all(idx_metadata < i < idx_finished for i in idx_assumption)
    assert sink.events[-1].event == "step_finished"
    assert sink.events[-1].data["step"] == "B1"

    # seq liên tục từ 1
    assert [ev.seq for ev in sink.events] == list(range(1, len(sink.events) + 1))


# ---------------------------------------------------------------------------
# Review Focus: hợp đồng 80 khoản x 1.000 ký tự
# ---------------------------------------------------------------------------


def _make_80_clause_contract() -> str:
    parts: list[str] = []
    for i in range(1, 81):
        parts.append(f"Điều {i}. Khoản số {i}\n1. " + ("nội dung " * 200)[:1000] + "\n")
    return "".join(parts)


def _topic_response(messages: list[object]) -> object:
    # trả topic cho tất cả clause id xuất hiện trong message
    import re

    text = "\n".join(str(getattr(m, "content", m)) for m in messages)
    ids = re.findall(r'<clause id="(c\d+)"', text)
    return FakeLLM.json({"clause_topics": {cid: ["khac"] for cid in ids}})


async def test_80_clauses_makes_1_plus_4_metadata_calls_and_bounds_message_size() -> None:
    contract_text = _make_80_clause_contract()
    n_clauses_estimate = contract_text.count("Điều ")
    assert n_clauses_estimate == 80

    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(_metadata()),
                _topic_response,
                _topic_response,
                _topic_response,
                _topic_response,
            ]
        }
    )
    ctx, _sink = make_ctx(
        llm=llm,
        contract=ContractSource(text=contract_text),
        metadata_max_chars=40000,
        topic_batch_size=25,
    )
    await run_b1(ctx)

    metadata_calls = [c for c in llm.calls if c[0] == "b1.metadata"]
    assert len(metadata_calls) == 1 + 4

    max_len = 40000 + 2000
    for _purpose, messages in llm.calls:
        for message in messages:
            assert len(message.content or "") <= max_len


async def test_topic_batch_size_splits_clauses() -> None:
    contract_text = _make_80_clause_contract()
    seen_batches: list[int] = []

    def _counting_topic_response(messages: list[object]) -> object:
        import re

        text = "\n".join(str(getattr(m, "content", m)) for m in messages)
        ids = re.findall(r'<clause id="(c\d+)"', text)
        seen_batches.append(len(ids))
        return FakeLLM.json({"clause_topics": {cid: ["khac"] for cid in ids}})

    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(_metadata()),
                _counting_topic_response,
                _counting_topic_response,
                _counting_topic_response,
                _counting_topic_response,
            ]
        }
    )
    ctx, _sink = make_ctx(
        llm=llm,
        contract=ContractSource(text=contract_text),
        metadata_max_chars=40000,
        topic_batch_size=25,
    )
    await run_b1(ctx)

    assert seen_batches == [25, 25, 25, 5]


# ---------------------------------------------------------------------------
# Chủ đề
# ---------------------------------------------------------------------------


async def test_unknown_topic_code_maps_to_khac() -> None:
    short_contract = (
        "Điều 1. Thanh toán" + chr(10) + "1. Bên mua thanh toán khi nhận hàng." + chr(10)
    )
    # short contract -> topics gộp vào lời gọi metadata
    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(
                    _metadata(clause_topics={"c1": ["khong_ton_tai_xyz", "thanh_toan"]})
                )
            ]
        }
    )
    ctx, _sink = make_ctx(llm=llm, contract=ContractSource(text=short_contract))
    result = await run_b1(ctx)

    all_topics = {t for v in result.topics.values() for t in v}
    assert "khong_ton_tai_xyz" not in all_topics
    known = set(ctx.deps.codes.clause_topics.keys())
    assert all(t in known for t in all_topics)
    assert "khac" in all_topics


async def test_tool_ctx_updated() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert ctx.tool_ctx.signed_date == result.metadata.signed_date
    assert ctx.tool_ctx.clauses == result.clauses
    assert ctx.tool_ctx.topics == result.topics
    assert ctx.tool_ctx.metadata == result.metadata


# ---------------------------------------------------------------------------
# Lỗi
# ---------------------------------------------------------------------------


async def test_unreadable_file_raises_agent_error() -> None:
    from src.agent.context import AgentError

    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(
        llm=llm, contract=ContractSource(path=str(FIXTURES / "contracts" / "khong_ton_tai.txt"))
    )
    with pytest.raises(AgentError) as exc_info:
        await run_b1(ctx)
    assert exc_info.value.code == "unreadable_file"
    assert exc_info.value.retryable is False


async def test_no_clauses_raises_agent_error() -> None:
    from src.agent.context import AgentError

    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm, contract=ContractSource(text="   \n  "))
    with pytest.raises(AgentError) as exc_info:
        await run_b1(ctx)
    assert exc_info.value.code == "no_clauses"
    assert exc_info.value.retryable is False


# ---------------------------------------------------------------------------
# Hợp đồng .txt mẫu qua đường dẫn file
# ---------------------------------------------------------------------------


async def test_txt_contract_path() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm, contract=ContractSource(path=str(CONTRACT_PATH)))
    result = await run_b1(ctx)

    assert result.clauses
    assert result.contract.chars > 0
    # điều khoản gốc khớp nguyên văn
    for clause in result.clauses:
        assert clause.text in result.contract.text


# ---------------------------------------------------------------------------
# Không rò rỉ nội dung hợp đồng vào summary
# ---------------------------------------------------------------------------


async def test_summaries_do_not_contain_contract_content_or_party_names() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata(signed_date=None))]})
    ctx, sink = make_ctx(llm=llm, role="ben_mua")
    result = await run_b1(ctx)

    names = [p.name for p in result.metadata.parties]
    for ev in sink.events:
        if ev.event in ("tool_call", "tool_result", "step_finished"):
            blob = str(ev.data)
            for name in names:
                assert name not in blob


# ---------------------------------------------------------------------------
# Claude review Task 13
# ---------------------------------------------------------------------------


async def test_unknown_party_role_code_maps_to_auto_not_guessed_role() -> None:
    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(
                    _metadata(
                        parties=[
                            {"id": "x1", "name": "Bên lạ (giả)", "role_code": "chu_dau_tu_xyz"},
                            {"id": "x2", "name": "Bên kia (giả)", "role_code": "ben_mua"},
                        ]
                    )
                )
            ]
        }
    )
    ctx, _sink = make_ctx(llm=llm, role="ben_ban")
    result = await run_b1(ctx)

    unknown = next(p for p in result.metadata.parties if p.name == "Bên lạ (giả)")
    assert unknown.role_code == "auto"
    # role="ben_ban" không khớp bên này
    assert not any(p.is_user for p in result.metadata.parties if p.role_code == "auto")


async def test_missing_party_role_code_maps_to_auto() -> None:
    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(
                    _metadata(parties=[{"id": "x1", "name": "Bên thiếu vai trò (giả)"}])
                )
            ]
        }
    )
    ctx, _sink = make_ctx(llm=llm, role="ben_mua")
    result = await run_b1(ctx)

    assert result.metadata.parties[0].role_code == "auto"
    assert not result.metadata.parties[0].is_user


async def test_party_ids_reassigned_p1_p2_ignoring_llm_ids() -> None:
    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(
                    _metadata(
                        parties=[
                            {"id": "A", "name": "Bên 1 (giả)", "role_code": "ben_ban"},
                            {"id": "A", "name": "Bên 2 (giả)", "role_code": "ben_mua"},
                        ]
                    )
                )
            ]
        }
    )
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    assert [p.id for p in result.metadata.parties] == ["p1", "p2"]


async def test_signed_date_uncertain_but_present_uses_uncertain_text() -> None:
    llm = FakeLLM(
        script={
            "b1.metadata": [
                FakeLLM.json(_metadata(signed_date="2026-03-15", uncertain=["signed_date"]))
            ]
        }
    )
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    signed = [a for a in result.assumptions if a.field == "signed_date"]
    assert len(signed) == 1
    assert result.metadata.signed_date == UPLOAD_DATE
    assert signed[0].value == UPLOAD_DATE.isoformat()
    assert signed[0].text == (
        "Không xác định chắc ngày ký; tạm lấy ngày tải lên "
        + UPLOAD_DATE.strftime("%d/%m/%Y")
        + "."
    )
    assert "không ghi ngày ký" not in signed[0].text


async def test_signed_date_null_uses_not_stated_text() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata(signed_date=None))]})
    ctx, _sink = make_ctx(llm=llm)
    result = await run_b1(ctx)

    signed = [a for a in result.assumptions if a.field == "signed_date"]
    assert signed[0].text == (
        "Hợp đồng không ghi ngày ký; tạm lấy ngày tải lên "
        + UPLOAD_DATE.strftime("%d/%m/%Y")
        + "."
    )


async def test_content_origin_propagated_to_tool_ctx() -> None:
    llm = FakeLLM(script={"b1.metadata": [FakeLLM.json(_metadata())]})
    ctx, _sink = make_ctx(llm=llm)
    ctx.inp.content_origin = "sample"
    await run_b1(ctx)

    assert ctx.tool_ctx.content_origin == "sample"
