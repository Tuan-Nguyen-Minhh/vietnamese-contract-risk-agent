"""Test B2 (plan agent Task 14): lập kế hoạch."""

from __future__ import annotations

from datetime import date

import pytest

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import (
    AgentConfig,
    AgentDeps,
    AgentError,
    ContractSource,
    RunContext,
    RunInput,
)
from src.agent.events import Emitter, ListSink
from src.agent.steps.b1 import B1Result
from src.agent.steps.b2 import run_b2
from src.agent.trace import MemoryTraceSink
from src.domain.codes import load_codes
from src.domain.types import Clause, Metadata, Party
from src.llm.client import LLMUnavailable
from src.llm.fake import FakeLLM
from src.prompts.loader import PromptSet
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.tools.read_contract import ContractText
from src.tools.registry import ToolContext, ToolRunner

UPLOAD_DATE = date(2026, 3, 20)

PARTY_NAME_1 = "Công ty Cổ phần Bắc Nam (giả)"
PARTY_NAME_2 = "Công ty TNHH Minh Anh (giả)"

CLAUSES = [
    Clause(
        id="c1",
        label="Điều 1",
        heading="Mục đích hợp đồng",
        text="1. Bên bán giao hàng hóa.\n2. Bên mua thanh toán tiền hàng.",
        start=0,
        end=48,
    ),
    Clause(
        id="c2",
        label="Điều 2",
        heading="Phạt vi phạm",
        text="1. Khi giao hàng chậm, Bên bán phạt 1,5% giá trị đơn hàng mỗi ngày.",
        start=50,
        end=110,
    ),
    Clause(
        id="c3",
        label="Điều 3",
        heading="Giải quyết tranh chấp",
        text="Mọi tranh chấp được giải quyết theo pháp luật.",
        start=112,
        end=155,
    ),
]


def _metadata(contract_type: str = "mua_ban_hang_hoa") -> Metadata:
    return Metadata(
        contract_type=contract_type,
        contract_type_label="Mua bán hàng hóa",
        title="Hợp đồng mua bán hàng hóa",
        signed_date=date(2026, 3, 15),
        value=None,
        parties=[
            Party(id="p1", name=PARTY_NAME_1, role_code="ben_ban", is_user=False),
            Party(id="p2", name=PARTY_NAME_2, role_code="ben_mua", is_user=True),
        ],
        user_party="ben_mua",
    )


def _b1(contract_type: str = "mua_ban_hang_hoa") -> B1Result:
    text = "\n\n".join(c.text for c in CLAUSES)
    return B1Result(
        contract=ContractText(text=text, pages=None, chars=len(text), ocr_used=False),
        clauses=list(CLAUSES),
        metadata=_metadata(contract_type),
        assumptions=[],
        topics={"c1": ["khac"], "c2": ["phat_vi_pham"], "c3": ["giai_quyet_tranh_chap"]},
    )


def make_ctx(llm: FakeLLM, plan_max_items: int = 15) -> tuple[RunContext, ListSink]:
    sink = ListSink()
    emitter = Emitter(run_id="run-test", sink=sink)
    cfg = BudgetConfig(plan_max_items=plan_max_items)
    budget = Budget(cfg=cfg, clock=lambda: 0.0)
    tool_ctx = ToolContext(
        signed_date=date(2026, 3, 15),
        contract_text="",
        clauses=list(CLAUSES),
        topics={},
        metadata=_metadata(),
        provenance={},
    )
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
    runner = ToolRunner(
        specs=[],
        ctx=tool_ctx,
        emitter=emitter,
        budget=budget,
        trace=deps.trace,
    )
    inp = RunInput(
        run_id="run-test",
        kind="initial",
        contract=ContractSource(text="x"),
        content_origin="sample",
        role="auto",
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


def _script(items: list[dict[str, object]]) -> dict[str, list[object]]:
    return {"b2.plan": [FakeLLM.json({"items": items})]}


# ---------------------------------------------------------------------------
# Lọc clause_ids, bỏ mục rỗng, cắt plan_max_items
# ---------------------------------------------------------------------------


async def test_unknown_clause_ids_are_dropped() -> None:
    llm = FakeLLM(
        script=_script(
            [
                {"clause_ids": ["c99"], "checks": ["illegal"], "reason": "không có"},
                {"clause_ids": ["c1", "c99"], "checks": ["unfavorable"], "reason": "có c1"},
            ]
        )
    )
    ctx, _sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    # mục của LLM giữ nguyên; điều khoản thiếu (c2, c3) được thêm mục soi mặc định
    assert plan.items[0].clause_ids == ["c1"]
    assert plan.items[0].checks == ["unfavorable"]
    assert plan.items[0].reason == "có c1"
    assert plan.items[1].clause_ids == ["c2", "c3"]


async def test_items_empty_after_filtering_are_dropped() -> None:
    llm = FakeLLM(
        script=_script(
            [
                {"clause_ids": [], "checks": ["illegal"], "reason": "rỗng"},
                {"clause_ids": ["c99"], "checks": ["illegal"], "reason": "không tồn tại"},
                {"clause_ids": ["c2"], "checks": ["illegal"], "reason": "giữ"},
            ]
        )
    )
    ctx, _sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    assert plan.items[0].clause_ids == ["c2"]
    assert plan.items[1].clause_ids == ["c1", "c3"]


async def test_twenty_items_truncated_to_plan_max_items() -> None:
    items = [
        {"clause_ids": ["c1", "c2", "c3"], "checks": ["illegal"], "reason": f"mục {i}"}
        for i in range(20)
    ]
    llm = FakeLLM(script=_script(items))
    ctx, _sink = make_ctx(llm, plan_max_items=15)
    plan = await run_b2(ctx, _b1())

    assert len(plan.items) == 15


async def test_items_with_empty_checks_are_dropped_and_checks_deduped() -> None:
    llm = FakeLLM(
        script=_script(
            [
                {"clause_ids": ["c1"], "checks": [], "reason": "không kiểm gì"},
                {"clause_ids": ["c2"], "checks": ["illegal", "illegal"], "reason": "trùng"},
            ]
        )
    )
    ctx, _sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    assert plan.items[0].clause_ids == ["c2"]
    assert plan.items[0].checks == ["illegal"]
    assert plan.items[1].clause_ids == ["c1", "c3"]


async def test_grouped_clauses_stay_in_one_item() -> None:
    llm = FakeLLM(
        script=_script(
            [{"clause_ids": ["c1", "c3"], "checks": ["illegal", "unfavorable"], "reason": "gộp"}]
        )
    )
    ctx, _sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    assert plan.items[0].clause_ids == ["c1", "c3"]
    assert sorted(plan.items[0].checks) == ["illegal", "unfavorable"]
    assert plan.items[1].clause_ids == ["c2"]


# ---------------------------------------------------------------------------
# step_finished.summary chỉ có số liệu, không chứa reason
# ---------------------------------------------------------------------------


async def test_summary_has_only_counts_not_reason() -> None:
    secret_reason = "LÝ DO BÍ MẬT XYZ KHÔNG ĐƯỢC LỘ"
    llm = FakeLLM(
        script=_script(
            [
                {"clause_ids": ["c1", "c2"], "checks": ["illegal"], "reason": secret_reason},
                {"clause_ids": ["c2"], "checks": ["unfavorable"], "reason": secret_reason},
            ]
        )
    )
    ctx, sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    finished = [ev for ev in sink.events if ev.event == "step_finished"]
    assert len(finished) == 1
    summary = finished[0].data["summary"]
    assert finished[0].data["step"] == "B2"
    # 3 điều khoản: c1, c2 do LLM chọn (c2 không đếm trùng) + c3 từ mục soi mặc định
    assert summary.startswith("Sẽ soi 3 điều khoản,")
    assert secret_reason not in summary
    # không reason nào trong toàn bộ sự kiện
    for ev in sink.events:
        assert secret_reason not in str(ev.data)
    # reason của LLM vẫn giữ trong Plan trả về (mục mặc định có reason riêng)
    assert plan.items[0].reason == secret_reason
    assert plan.items[1].reason == secret_reason


async def test_step_events_wrap_b2() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, sink = make_ctx(llm)
    await run_b2(ctx, _b1())

    assert sink.events[0].event == "step_started"
    assert sink.events[0].data["step"] == "B2"
    assert sink.events[-1].event == "step_finished"
    assert sink.events[-1].data["step"] == "B2"


# ---------------------------------------------------------------------------
# Độ phủ: điều khoản LLM bỏ sót được code thêm mục soi mặc định
# ---------------------------------------------------------------------------


async def test_clauses_missing_from_llm_plan_get_default_items() -> None:
    """LLM chỉ chọn c1 -> code thêm mục mặc định cho c2, c3 (cả hai loại kiểm tra)."""
    llm = FakeLLM(
        script=_script([{"clause_ids": ["c1"], "checks": ["illegal"], "reason": "chỉ c1"}])
    )
    ctx, sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    covered = {cid for item in plan.items for cid in item.clause_ids}
    assert covered == {"c1", "c2", "c3"}
    default_items = [item for item in plan.items if item.clause_ids != ["c1"]]
    assert default_items
    assert all(sorted(item.checks) == ["illegal", "unfavorable"] for item in default_items)
    finished = [ev for ev in sink.events if ev.event == "step_finished"]
    assert finished[0].data["summary"].startswith("Sẽ soi 3 điều khoản,")


async def test_empty_llm_plan_still_covers_all_clauses() -> None:
    """LLM trả [] -> mọi điều khoản vẫn vào kế hoạch nhờ mục mặc định."""
    llm = FakeLLM(script=_script([]))
    ctx, _sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1())

    covered = {cid for item in plan.items for cid in item.clause_ids}
    assert covered == {"c1", "c2", "c3"}


async def test_coverage_fill_respects_plan_max_items() -> None:
    """Còn chỗ trong plan_max_items mới thêm mục mặc định; hết chỗ thì giữ nguyên."""
    llm = FakeLLM(
        script=_script([{"clause_ids": ["c1"], "checks": ["illegal"], "reason": "chỉ c1"}])
    )
    ctx, _sink = make_ctx(llm, plan_max_items=1)
    plan = await run_b2(ctx, _b1())

    assert len(plan.items) == 1
    assert plan.items[0].clause_ids == ["c1"]


# ---------------------------------------------------------------------------
# prefer_laws từ rules/law_priority.yaml
# ---------------------------------------------------------------------------


async def test_prefer_laws_from_law_priority() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1(contract_type="lao_dong"))

    assert plan.prefer_laws == [
        "45/2019/QH14",
        "145/2020/NĐ-CP",
        "293/2025/NĐ-CP",
        "91/2015/QH13",
        "91/2025/QH15",
        "356/2025/NĐ-CP",
    ]
    summary = sink.events[-1].data["summary"]
    assert "6 văn bản luật ưu tiên" in summary


async def test_prefer_laws_empty_for_unknown_contract_type() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, sink = make_ctx(llm)
    plan = await run_b2(ctx, _b1(contract_type="khac"))

    assert plan.prefer_laws == []
    assert "0 văn bản luật ưu tiên" in sink.events[-1].data["summary"]


# ---------------------------------------------------------------------------
# User message: metadata không kèm tên bên, kèm clause + wrap_clauses
# ---------------------------------------------------------------------------


async def test_user_message_has_no_party_names() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, _sink = make_ctx(llm)
    await run_b2(ctx, _b1())

    calls = [c for c in llm.calls if c[0] == "b2.plan"]
    assert len(calls) == 1
    _purpose, messages = calls[0]
    blob = "\n".join(m.content or "" for m in messages)
    assert PARTY_NAME_1 not in blob
    assert PARTY_NAME_2 not in blob


async def test_party_name_matching_tag_does_not_break_xml_structure() -> None:
    """Tên bên trùng 'clause' không làm hỏng thẻ `<clause>` của wrap_clauses."""
    b1 = _b1()
    b1.metadata.parties[0].name = "clause"
    b1.metadata.parties[1].name = "label"
    llm = FakeLLM(script=_script([]))
    ctx, _sink = make_ctx(llm)
    await run_b2(ctx, b1)

    _purpose, messages = llm.calls[0]
    user = next(m.content or "" for m in messages if m.role == "user")
    n = len(CLAUSES)
    assert user.count("<clause") == n
    assert user.count("</clause") == n
    assert user.count("<contract_data") == 1
    assert user.count("</contract_data>") == 1
    # nội dung điều khoản vẫn nguyên văn
    for clause in CLAUSES:
        assert clause.text in user


async def test_user_message_contains_metadata_and_clauses_and_wrapped_content() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, _sink = make_ctx(llm)
    await run_b2(ctx, _b1())

    _purpose, messages = llm.calls[0]
    user = next(m.content or "" for m in messages if m.role == "user")
    # metadata không kèm tên bên
    assert "mua_ban_hang_hoa" in user
    assert "2026-03-15" in user
    assert "ben_mua" in user
    # danh sách clause id/label/heading/chủ đề
    assert "c1" in user and "c2" in user and "c3" in user
    assert "Phạt vi phạm" in user
    assert "phat_vi_pham" in user
    # nội dung trong thẻ dữ liệu không tin cậy
    assert "<contract_data" in user
    assert "<clause" in user


async def test_exactly_one_llm_call_with_response_model_and_no_tools() -> None:
    llm = FakeLLM(script=_script([]))
    ctx, _sink = make_ctx(llm)
    await run_b2(ctx, _b1())

    calls = [c for c in llm.calls if c[0] == "b2.plan"]
    assert len(calls) == 1
    assert len(llm.calls) == 1


# ---------------------------------------------------------------------------
# Lỗi LLM -> AgentError
# ---------------------------------------------------------------------------


async def test_llm_unavailable_maps_to_agent_error() -> None:
    llm = FakeLLM(script={"b2.plan": [LLMUnavailable("all providers failed")]})
    ctx, _sink = make_ctx(llm)

    with pytest.raises(AgentError) as exc_info:
        await run_b2(ctx, _b1())
    assert exc_info.value.code == "llm_unavailable"
    assert exc_info.value.message == "Không gọi được mô hình ngôn ngữ"
    assert exc_info.value.retryable is True


async def test_llm_bad_output_maps_to_agent_error() -> None:
    llm = FakeLLM(script={"b2.plan": [FakeLLM.json({"items": "không phải danh sách"})]})
    ctx, _sink = make_ctx(llm)

    with pytest.raises(AgentError) as exc_info:
        await run_b2(ctx, _b1())
    assert exc_info.value.code == "llm_unavailable"
    assert exc_info.value.retryable is True
