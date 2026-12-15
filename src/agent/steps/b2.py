"""B2 — Lập kế hoạch (spec agent §7.2, plan agent Task 14).

Đúng **một** lời gọi LLM `b2.plan`, trả JSON `PlanLLMOut`, không tool. Đầu vào:
metadata (KHÔNG kèm tên bên), danh sách điều khoản (`id`/`label`/`heading`/chủ đề)
và nội dung điều khoản trong thẻ dữ liệu `wrap_clauses`. Code kiểm tra kết quả:

- bỏ `clause_ids` không tồn tại;
- bỏ mục rỗng sau khi lọc;
- cắt tối đa `plan_max_items`;
- điều khoản LLM bỏ sót được thêm mục soi mặc định (cả hai loại kiểm tra) cho tới
  khi đủ `plan_max_items`: model free hay chọn thiếu điều khoản, code bảo đảm độ phủ
  để B3/B4 không bỏ sót điều khoản nào chỉ vì LLM lập kế hoạch thiếu;
- `reason` do LLM viết, có thể chứa nội dung hợp đồng: KHÔNG đưa vào
  `step_finished.summary`, trace hay log. `step_finished.summary` chỉ ghi số liệu.

`prefer_laws` lấy từ `rules/law_priority.yaml` theo `contract_type` (nguồn duy nhất,
cùng chỗ `search_law` dùng). Không đưa `name` của bên vào message gửi LLM.
`LLMUnavailable`/`LLMBadOutput` -> `AgentError("llm_unavailable", ...)`.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel

from src.agent.context import AgentError, RunContext
from src.agent.steps.b1 import B1Result
from src.domain.types import Clause, Metadata
from src.guardrails.wrap import wrap_clauses
from src.llm.client import LLMBadOutput, LLMUnavailable
from src.llm.types import Message
from src.tools.law_tools import prefer_laws_for

LLM_UNAVAILABLE_MESSAGE = "Không gọi được mô hình ngôn ngữ"

#: Một mục kế hoạch có thể yêu cầu kiểm tra sai luật, bất lợi, hoặc cả hai.
CheckKind = Literal["illegal", "unfavorable"]




class PlanItem(BaseModel):
    """Một mục kế hoạch: nhóm điều khoản liên quan + loại kiểm tra + lý do ngắn."""

    clause_ids: list[str]
    checks: list[CheckKind]
    reason: str


class PlanLLMOut(BaseModel):
    """Đầu ra LLM của `b2.plan`."""

    items: list[PlanItem]


class Plan(BaseModel):
    """Kế hoạch B2 sau khi code lọc; `prefer_laws` là số hiệu văn bản ưu tiên."""

    items: list[PlanItem]
    prefer_laws: list[str]


# ---------------------------------------------------------------------------
# User message (metadata không kèm tên bên; không lộ nội dung vào summary/log)
# ---------------------------------------------------------------------------


def _metadata_for_prompt(meta: Metadata) -> dict[str, object]:
    """Metadata cho LLM, KHÔNG kèm `name` của bên (CLAUDE.md §7; không lộ tên bên)."""
    return {
        "contract_type": meta.contract_type,
        "contract_type_label": meta.contract_type_label,
        "title": meta.title,
        "signed_date": meta.signed_date.isoformat(),
        "value": meta.value,
        "user_party": meta.user_party,
        "user_party_guessed": meta.user_party_guessed,
        "parties": [
            {
                "id": party.id,
                "role_code": party.role_code,
                "is_user": party.is_user,
            }
            for party in meta.parties
        ],
    }


def _clause_rows(clauses: list[Clause], topics: dict[str, list[str]]) -> list[dict[str, object]]:
    """Danh sách điều khoản `id`/`label`/`heading`/chủ đề (không tên bên)."""
    return [
        {
            "id": clause.id,
            "label": clause.label,
            "heading": clause.heading,
            "topics": list(topics.get(clause.id, [])),
        }
        for clause in clauses
    ]


def _build_user_message(b1: B1Result) -> str:
    """Metadata không kèm tên bên; nội dung điều khoản nguyên văn trong thẻ dữ liệu."""
    meta = b1.metadata
    sections = [
        "## Metadata\n" + json.dumps(_metadata_for_prompt(meta), ensure_ascii=False),
        "## Điều khoản\n"
        + json.dumps(_clause_rows(b1.clauses, b1.topics), ensure_ascii=False),
        "## Nội dung điều khoản\n" + wrap_clauses(b1.clauses),
    ]
    return "\n\n".join(sections)


# ---------------------------------------------------------------------------
# Lọc kết quả LLM
# ---------------------------------------------------------------------------


def _filter_items(out: PlanLLMOut, known_clause_ids: set[str], max_items: int) -> list[PlanItem]:
    """Bỏ `clause_ids` không tồn tại, bỏ mục rỗng sau khi lọc, cắt `max_items`."""
    items: list[PlanItem] = []
    for item in out.items:
        seen: set[str] = set()
        clause_ids: list[str] = []
        for clause_id in item.clause_ids:
            if clause_id in known_clause_ids and clause_id not in seen:
                seen.add(clause_id)
                clause_ids.append(clause_id)
        # lọc checks trùng; bỏ mục rỗng (không còn clause hoặc không còn check)
        checks = list(dict.fromkeys(item.checks))
        if not clause_ids or not checks:
            continue
        items.append(
            PlanItem(
                clause_ids=clause_ids,
                checks=checks,
                reason=item.reason,
            )
        )
    return items[:max_items]


def _ensure_coverage(
    items: list[PlanItem], clauses: list[Clause], max_items: int, group_size: int
) -> list[PlanItem]:
    """Thêm mục soi mặc định cho điều khoản chưa có trong kế hoạch của LLM.

    Gộp điều khoản thiếu thành nhóm `group_size` id/mục, kiểm tra cả sai luật lẫn
    bất lợi, chỉ thêm khi còn chỗ trong `plan_max_items`. Điều khoản vẫn thiếu sau
    khi hết chỗ chỉ được quy tắc/checklist quét (spec §7.2).
    """
    covered = {clause_id for item in items for clause_id in item.clause_ids}
    missing = [clause.id for clause in clauses if clause.id not in covered]
    result = list(items)
    step = max(1, group_size)
    for i in range(0, len(missing), step):
        if len(result) >= max_items:
            break
        result.append(
            PlanItem(
                clause_ids=missing[i : i + step],
                checks=["illegal", "unfavorable"],
                reason="Soi mặc định: điều khoản chưa có trong kế hoạch do LLM lập.",
            )
        )
    return result


# ---------------------------------------------------------------------------
# B2
# ---------------------------------------------------------------------------


async def run_b2(ctx: RunContext, b1: B1Result) -> Plan:
    """Chạy B2: một lời gọi `b2.plan`, lọc kết quả, dựng `Plan`."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()

    meta = b1.metadata
    max_items = ctx.budget.cfg.plan_max_items
    system = ctx.deps.prompts.system_for(
        "b2_plan",
        meta.contract_type,
        plan_max_items=max_items,
    )
    user_message = _build_user_message(b1)
    messages = [
        Message(role="system", content=system.text),
        Message(role="user", content=user_message),
    ]

    async with ctx.step("B2"):
        try:
            response = await ctx.deps.llm.call(
                "b2.plan",
                messages,
                response_model=PlanLLMOut,
                content_origin=ctx.inp.content_origin,
                prompt_versions=system.versions,
            )
        except (LLMUnavailable, LLMBadOutput) as exc:
            raise AgentError("llm_unavailable", LLM_UNAVAILABLE_MESSAGE, True) from exc

        parsed = response.parsed if isinstance(response.parsed, PlanLLMOut) else None
        if parsed is None:
            # `FakeLLM` để `parsed=None` khi JSON sai; tự kiểm lại -> AgentError.
            try:
                parsed = PlanLLMOut.model_validate_json(response.content or "")
            except Exception as exc:
                raise AgentError("llm_unavailable", LLM_UNAVAILABLE_MESSAGE, True) from exc

        known_clause_ids = {clause.id for clause in b1.clauses}
        items = _filter_items(parsed, known_clause_ids, max_items)
        items = _ensure_coverage(items, b1.clauses, max_items, ctx.budget.cfg.batch_size)
        prefer_laws = prefer_laws_for(meta.contract_type)

        n_clauses = len({clause_id for item in items for clause_id in item.clause_ids})
        # chỉ số liệu; KHÔNG chứa `reason`, không chứa nội dung hợp đồng.
        ctx.step_summary = (
            f"Sẽ soi {n_clauses} điều khoản, {len(prefer_laws)} văn bản luật ưu tiên"
        )

        return Plan(items=items, prefer_laws=prefer_laws)


__all__ = ["CheckKind", "Plan", "PlanItem", "PlanLLMOut", "run_b2"]
