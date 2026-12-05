"""B1 — Hiểu hợp đồng (spec agent §7.1, plan agent Task 13).

Code gọi `read_contract`, `segment_clauses`, `extract_metadata`. Giả định đúng bảng
spec §7.1. Cập nhật `ctx.tool_ctx`. Phát `metadata` rồi từng `assumption`.

Lỗi `read_contract` -> `AgentError("unreadable_file", ...)`; không có clause nào ->
`AgentError("no_clauses", ...)`. Không bao giờ đưa nội dung hợp đồng vào summary/log.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel

from src.agent.context import AgentError, RunContext
from src.domain.types import (
    Assumption,
    AssumptionField,
    Clause,
    Metadata,
    Party,
    RoleCode,
)
from src.guardrails.text import nfc
from src.tools.extract_metadata import MetadataOut
from src.tools.read_contract import ContractText
from src.tools.segment_clauses import SegmentOutput

B1_ALLOWED: frozenset[str] = frozenset(
    {"read_contract", "segment_clauses", "extract_metadata"}
)

# Nhãn vai trò (không có nguồn khác; `rules/codes.yaml` chỉ có mã loại hợp đồng + chủ đề).
ROLE_LABELS: dict[str, str] = {
    "auto": "Tự xác định",
    "ben_ban": "Bên bán",
    "ben_mua": "Bên mua",
    "ben_cung_cap_dich_vu": "Bên cung cấp dịch vụ",
    "ben_su_dung_dich_vu": "Bên sử dụng dịch vụ",
    "nguoi_lao_dong": "Người lao động",
    "nguoi_su_dung_lao_dong": "Người sử dụng lao động",
    "ben_cho_thue": "Bên cho thuê",
    "ben_thue": "Bên thuê",
}

UNREADABLE_FILE_MESSAGE = "Không đọc được file hợp đồng"
NO_CLAUSES_MESSAGE = "Không tìm thấy nội dung hợp đồng"
LLM_UNAVAILABLE_MESSAGE = "Không gọi được mô hình ngôn ngữ"

# khoá text file có thể đọc trực tiếp (read_contract chỉ nhận .docx/.pdf hoặc text=).
_TEXT_SUFFIXES = frozenset({".txt", ".md", ".text", ""})

# contract_type luôn `khac` khi không khớp; nhãn lấy từ codes.
_FALLBACK_CONTRACT_TYPE = "khac"


class B1Result(BaseModel):
    """Kết quả B1."""

    contract: ContractText
    clauses: list[Clause]
    metadata: Metadata
    assumptions: list[Assumption]
    topics: dict[str, list[str]]


def _role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)


def _read_args_for(ctx: RunContext) -> dict[str, Any]:
    contract = ctx.inp.contract
    if contract.text is not None:
        return {"text": contract.text}
    if contract.path is not None:
        path = Path(contract.path)
        suffix = path.suffix.lower()
        if suffix in _TEXT_SUFFIXES:
            try:
                raw = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                raise AgentError("unreadable_file", UNREADABLE_FILE_MESSAGE, False) from e
            return {"text": nfc(raw)}
        return {"path": contract.path}
    raise AgentError("unreadable_file", UNREADABLE_FILE_MESSAGE, False)


def _norm_role(value: str, known: set[str]) -> RoleCode | None:
    code = nfc(value).strip()
    if code in known:
        return cast(RoleCode, code)
    return None


async def run_b1(ctx: RunContext) -> B1Result:
    """Chạy B1: đọc hợp đồng, tách điều khoản, trích metadata + chủ đề, đặt giả định."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()

    async with ctx.step("B1"):
        # -- read_contract -------------------------------------------------
        read_args = _read_args_for(ctx)
        read_outcome = await ctx.runner.run(
            "read_contract", read_args, step="B1", by="code", allowed=B1_ALLOWED
        )
        if not read_outcome.ok or read_outcome.output is None:
            raise AgentError("unreadable_file", UNREADABLE_FILE_MESSAGE, False)
        contract = read_outcome.output
        if not isinstance(contract, ContractText):
            raise AgentError("unreadable_file", UNREADABLE_FILE_MESSAGE, False)
        contract_text = nfc(contract.text)
        ctx.tool_ctx.contract_text = contract_text

        # -- segment_clauses -----------------------------------------------
        seg_outcome = await ctx.runner.run(
            "segment_clauses", {}, step="B1", by="code", allowed=B1_ALLOWED
        )
        clauses: list[Clause] = []
        if seg_outcome.ok and isinstance(seg_outcome.output, SegmentOutput):
            clauses = list(seg_outcome.output.clauses)
        if not clauses:
            raise AgentError("no_clauses", NO_CLAUSES_MESSAGE, False)
        ctx.tool_ctx.clauses = clauses

        # ngữ cảnh cho extract_metadata
        ctx.tool_ctx.deps = ctx.deps
        # truyền content_origin cho llm.call (provider routing)
        ctx.tool_ctx.content_origin = ctx.inp.content_origin

        # -- extract_metadata ----------------------------------------------
        meta_outcome = await ctx.runner.run(
            "extract_metadata", {}, step="B1", by="code", allowed=B1_ALLOWED
        )
        if not meta_outcome.ok or meta_outcome.output is None:
            raise AgentError("llm_unavailable", LLM_UNAVAILABLE_MESSAGE, True)
        meta = meta_outcome.output
        if not isinstance(meta, MetadataOut):
            raise AgentError("llm_unavailable", LLM_UNAVAILABLE_MESSAGE, True)

        metadata, assumptions, topics = _build_metadata_and_assumptions(
            ctx, contract_text, meta, clauses
        )

        # -- cập nhật ctx.tool_ctx -----------------------------------------
        ctx.tool_ctx.signed_date = metadata.signed_date
        ctx.tool_ctx.clauses = clauses
        ctx.tool_ctx.topics = topics
        ctx.tool_ctx.metadata = metadata

        # -- phát sự kiện --------------------------------------------------
        ctx.emitter.emit("metadata", metadata)
        for assumption in assumptions:
            ctx.emitter.emit("assumption", assumption)

        ctx.step_summary = (
            f"{len(clauses)} điều khoản, {len(metadata.parties)} bên, {len(assumptions)} giả định"
        )

        return B1Result(
            contract=contract,
            clauses=clauses,
            metadata=metadata,
            assumptions=assumptions,
            topics=topics,
        )


def _build_metadata_and_assumptions(
    ctx: RunContext, contract_text: str, meta: MetadataOut, clauses: list[Clause]
) -> tuple[Metadata, list[Assumption], dict[str, list[str]]]:
    codes = ctx.deps.codes
    role = ctx.inp.role
    known_roles = set(ROLE_LABELS.keys())

    assumptions: list[Assumption] = []
    counter = 0

    def new_assumption(field: AssumptionField, value: str, text: str) -> Assumption:
        nonlocal counter
        counter += 1
        return Assumption(id=f"a{counter}", field=field, value=value, text=text, editable=True)

    # -- signed_date -------------------------------------------------------
    llm_signed: date | None = meta.signed_date
    signed_uncertain = "signed_date" in meta.uncertain
    upload = ctx.inp.upload_date
    upload_str = upload.strftime("%d/%m/%Y")
    if llm_signed is None:
        signed_date = upload
        assumptions.append(
            new_assumption(
                "signed_date",
                signed_date.isoformat(),
                "Hợp đồng không ghi ngày ký; tạm lấy ngày tải lên " + upload_str + ".",
            )
        )
    elif signed_uncertain:
        signed_date = upload
        assumptions.append(
            new_assumption(
                "signed_date",
                signed_date.isoformat(),
                "Không xác định chắc ngày ký; tạm lấy ngày tải lên " + upload_str + ".",
            )
        )
    else:
        signed_date = llm_signed

    # -- contract_type -----------------------------------------------------
    known_types = set(codes.contract_types.keys())
    raw_type = nfc(meta.contract_type or _FALLBACK_CONTRACT_TYPE).strip()
    type_uncertain = "contract_type" in meta.uncertain
    if raw_type not in known_types:
        contract_type = _FALLBACK_CONTRACT_TYPE
    else:
        contract_type = raw_type
    contract_type_label = codes.contract_types.get(contract_type, "Khác")

    if (
        raw_type not in known_types
        or contract_type == _FALLBACK_CONTRACT_TYPE
        or type_uncertain
    ):
        assumptions.append(
            new_assumption(
                "contract_type",
                contract_type,
                f"Không xác định chắc loại hợp đồng; tạm xếp là {contract_type_label}.",
            )
        )

    # -- parties + user_party ----------------------------------------------
    parties: list[Party] = []
    for idx, p in enumerate(meta.parties, start=1):
        # Vai trò lạ / thiếu -> `auto` (chưa xác định), KHÔNG đoán mã khác.
        role_code = _norm_role(p.role_code, known_roles) or "auto"
        # id luôn gán lại `p1`, `p2`… theo thứ tự; bỏ qua id của LLM.
        parties.append(
            Party(
                id=f"p{idx}",
                name=nfc(p.name or "").strip(),
                role_code=role_code,
                is_user=False,
            )
        )

    user_party: RoleCode
    user_party_guessed = False
    if role == "auto":
        user_party = "auto"
    else:
        user_party = role
        matches = [party for party in parties if party.role_code == role]
        if len(matches) == 1:
            chosen = matches[0]
            for party in parties:
                party.is_user = party is chosen or party.id == chosen.id
        else:
            user_party_guessed = True
            assumptions.append(
                new_assumption(
                    "user_party",
                    "",
                    (
                        "Không tìm thấy bên nào khớp vai trò "
                        + _role_label(role)
                        + "; phần Bất lợi được nhóm theo từng bên."
                    ),
                )
            )

    metadata = Metadata(
        contract_type=contract_type,
        contract_type_label=contract_type_label,
        title=nfc(meta.title or "").strip(),
        signed_date=signed_date,
        value=meta.value,
        parties=parties,
        user_party=user_party,
        user_party_guessed=user_party_guessed,
    )

    topics = {k: list(v) for k, v in meta.clause_topics.items()}
    # đảm bảo mọi clause có nhãn
    for clause in clauses:
        topics.setdefault(clause.id, ["khac"])

    return metadata, assumptions, topics


__all__ = ["B1Result", "run_b1", "B1_ALLOWED", "ROLE_LABELS"]
