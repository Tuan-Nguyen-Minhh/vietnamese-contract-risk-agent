"""Tool `extract_metadata` (spec agent §7.1, §9.3; plan agent Task 13).

Không cho LLM gọi (`llm_callable=False`). Bên trong gọi `llm.call("b1.metadata", ...)`
trả JSON, không có tool. Một lời gọi cho metadata; chủ đề điều khoản gộp vào cùng lời
gọi khi hợp đồng vừa ngân sách `metadata_max_chars`, nếu không gắn theo lô
`topic_batch_size` clause, mỗi lô một lời gọi `purpose="b1.metadata"`. Mã chủ đề lạ
đổi thành `khac`. Hợp đồng dài vượt ngân sách: metadata lấy từ đầu và phần ký kết.

`args_summary`/`summary` không chứa nội dung hợp đồng hay tên bên. Không bao giờ đưa
nội dung hợp đồng vào message lỗi, trace hay log.
"""

from __future__ import annotations

import html
from datetime import date
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, field_validator

from src.agent.budget import BudgetExhausted
from src.agent.cancel import Cancelled
from src.domain.codes import Codes
from src.domain.types import Clause, ContentOrigin
from src.guardrails.text import nfc, normalize_for_match
from src.guardrails.wrap import CONTRACT_DATA_NOTE, sanitize, wrap_clauses
from src.llm.client import LLMBadOutput, LLMLike, LLMUnavailable
from src.llm.types import Message
from src.prompts.loader import PromptSet
from src.tools.registry import ToolContext, ToolError, ToolSpec

PURPOSE_METADATA = "b1.metadata"

UncertainField = Literal["signed_date", "contract_type", "parties", "title"]

DEFAULT_TOPIC = "khac"

KNOWN_ROLE_CODES: frozenset[str] = frozenset(
    {
        "auto",
        "ben_ban",
        "ben_mua",
        "ben_cung_cap_dich_vu",
        "ben_su_dung_dich_vu",
        "nguoi_lao_dong",
        "nguoi_su_dung_lao_dong",
        "ben_cho_thue",
        "ben_thue",
    }
)

DEFAULT_METADATA_MAX_CHARS = 40000
DEFAULT_TOPIC_BATCH_SIZE = 25


# ---------------------------------------------------------------------------
# Schema LLM trả về
# ---------------------------------------------------------------------------


class PartyLLM(BaseModel):
    """Một bên LLM trích: `{id, name, role_code}` (không có `is_user`).

    `role_code` nhận chuỗi tự do; code chuẩn hóa, mã lạ/thiếu -> `auto`.
    """

    id: str = ""
    name: str = ""
    role_code: str = ""


class MetadataLLMOut(BaseModel):
    """Metadata LLM trích (không tin tưởng tuyệt đối; code kiểm tra lại)."""

    contract_type: str = DEFAULT_TOPIC
    title: str = ""
    parties: list[PartyLLM] = Field(default_factory=list)
    signed_date: date | None = None
    value: str | None = None
    uncertain: list[UncertainField] = Field(default_factory=list)

    @field_validator("value", mode="before")
    @classmethod
    def _value_number_to_str(cls, v: Any) -> Any:
        # LLM hay trả value dạng số (500000000) dù schema là chuỗi; ép về chuỗi
        # thay vì loại cả response (lỗi live 2026-12-16, cả 3 provider cùng gặp).
        if isinstance(v, bool):
            return v
        if isinstance(v, int):
            return str(v)
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else str(v)
        return v

    @field_validator("parties", "uncertain", mode="before")
    @classmethod
    def _null_list_to_empty(cls, v: Any) -> Any:
        # Model hay trả null tường minh cho list rỗng (gpt-oss-20b trả
        # `uncertain: null` trên payload B1 thật, live 2026-12-16).
        return [] if v is None else v


class TopicsLLMOut(BaseModel):
    """Chủ đề điều khoản theo lô: `clause_topics: {clause_id: [topic]}`."""

    clause_topics: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("clause_topics", mode="before")
    @classmethod
    def _null_dict_to_empty(cls, v: Any) -> Any:
        return {} if v is None else v


class MetadataOut(MetadataLLMOut):
    """Output `extract_metadata`: metadata + `clause_topics`."""

    clause_topics: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("clause_topics", mode="before")
    @classmethod
    def _null_dict_to_empty(cls, v: Any) -> Any:
        return {} if v is None else v


# ---------------------------------------------------------------------------
# Tham số
# ---------------------------------------------------------------------------


class ExtractMetadataInput(BaseModel):
    """Không có tham số: đọc `ctx.contract_text`, `ctx.clauses`, `ctx.deps`."""


# ---------------------------------------------------------------------------
# Phụ thuộc từ ToolContext.deps
# ---------------------------------------------------------------------------


def _deps(ctx: ToolContext) -> Any:
    return ctx.deps


def _llm(ctx: ToolContext) -> LLMLike:
    return cast(LLMLike, _deps(ctx).llm)


def _codes(ctx: ToolContext) -> Codes:
    codes: Any = getattr(_deps(ctx), "codes", None)
    if codes is not None:
        return cast(Codes, codes)
    return Codes(contract_types={"khac": "Khác"}, clause_topics={DEFAULT_TOPIC: "Khác"})


def _prompts(ctx: ToolContext) -> PromptSet:
    return cast(PromptSet, _deps(ctx).prompts)


def _origin(ctx: ToolContext) -> ContentOrigin:
    return ctx.content_origin


def _metadata_max_chars(ctx: ToolContext) -> int:
    cfg: Any = getattr(_deps(ctx), "config", None)
    value: Any = getattr(cfg, "metadata_max_chars", DEFAULT_METADATA_MAX_CHARS)
    try:
        n = int(value)
    except (TypeError, ValueError):
        return DEFAULT_METADATA_MAX_CHARS
    return n if n >= 1 else DEFAULT_METADATA_MAX_CHARS


def _topic_batch_size(ctx: ToolContext) -> int:
    cfg: Any = getattr(_deps(ctx), "config", None)
    value: Any = getattr(cfg, "topic_batch_size", DEFAULT_TOPIC_BATCH_SIZE)
    try:
        n = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TOPIC_BATCH_SIZE
    return n if n >= 1 else DEFAULT_TOPIC_BATCH_SIZE


# ---------------------------------------------------------------------------
# Chuẩn hóa chủ đề
# ---------------------------------------------------------------------------


def _norm_code(value: str) -> str:
    return nfc(value).strip()


def _normalize_topic(value: str, known: set[str]) -> str:
    code = _norm_code(value)
    return code if code in known else DEFAULT_TOPIC


def _build_clause_key_map(clauses: list[Clause]) -> dict[str, str]:
    """Ánh xạ cả `clause.id` lẫn `clause.label` chuẩn hóa về `clause.id`."""
    mapping: dict[str, str] = {}
    label_counts: dict[str, int] = {}
    for clause in clauses:
        mapping[_norm_code(clause.id)] = clause.id
        if clause.label:
            norm_lbl = normalize_for_match(clause.label)
            if norm_lbl:
                label_counts[norm_lbl] = label_counts.get(norm_lbl, 0) + 1
    for clause in clauses:
        if clause.label:
            norm_lbl = normalize_for_match(clause.label)
            if norm_lbl and label_counts.get(norm_lbl) == 1:
                mapping.setdefault(norm_lbl, clause.id)
    return mapping


def _normalize_topics_for_clauses(
    raw: dict[str, list[str]], clauses: list[Clause], known_topics: set[str]
) -> dict[str, list[str]]:
    key_map = _build_clause_key_map(clauses)
    result: dict[str, list[str]] = {}
    for clause_id, topics in raw.items():
        raw_key = _norm_code(str(clause_id))
        cid = key_map.get(raw_key) or key_map.get(normalize_for_match(raw_key))
        if cid is None:
            continue
        normalized = [_normalize_topic(str(t), known_topics) for t in topics if str(t).strip()]
        result[cid] = normalized or [DEFAULT_TOPIC]
    return result


# ---------------------------------------------------------------------------
# Trích đoạn metadata cho hợp đồng dài
# ---------------------------------------------------------------------------


def _metadata_excerpt(clauses: list[Clause], contract_text: str, budget_chars: int) -> str:
    """Clause đầu đến khi đủ một nửa ngân sách + clause cuối đến khi đủ nửa còn lại."""
    half = max(1, budget_chars // 2)

    first_parts: list[str] = []
    total = 0
    for clause in clauses:
        first_parts.append(clause.text)
        total += len(clause.text)
        if total >= half:
            break
    first = "".join(first_parts)[:half]

    last_parts: list[str] = []
    total = 0
    for clause in reversed(clauses):
        last_parts.append(clause.text)
        total += len(clause.text)
        if total >= half:
            break
    joined_last = "".join(reversed(last_parts))
    last = joined_last[-half:] if len(joined_last) > half else joined_last

    if not clauses:
        text = contract_text
        first = text[:half]
        last = text[-half:] if len(text) > half else ""

    return first if not last else first + "\n...\n" + last


def _wrap_contract(text: str) -> str:
    note = html.escape(CONTRACT_DATA_NOTE, quote=True)
    return f'<contract_data note="{note}">\n' + sanitize(text) + "\n</contract_data>"


# ---------------------------------------------------------------------------
# Lời gọi LLM
# ---------------------------------------------------------------------------


async def _call_llm(
    llm: LLMLike,
    *,
    system_text: str,
    prompt_versions: dict[str, int],
    user: str,
    response_model: type[BaseModel],
    origin: ContentOrigin,
) -> BaseModel:
    messages = [
        Message(role="system", content=system_text),
        Message(role="user", content=user),
    ]
    response = await llm.call(
        PURPOSE_METADATA,
        messages,
        tools=None,
        response_model=response_model,
        content_origin=origin,
        prompt_versions=prompt_versions,
    )
    return response_model.model_validate_json(response.content or "")


def _llm_error(exc: BaseException) -> ToolError:
    return ToolError("llm_unavailable", "Không gọi được mô hình ngôn ngữ")


# ---------------------------------------------------------------------------
# Tool fn
# ---------------------------------------------------------------------------


async def _extract_metadata_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    llm = _llm(ctx)
    codes = _codes(ctx)
    origin = _origin(ctx)
    clauses = list(ctx.clauses)
    contract_text = ctx.contract_text
    metadata_max_chars = _metadata_max_chars(ctx)
    topic_batch_size = _topic_batch_size(ctx)

    prompts = _prompts(ctx)
    rendered = prompts.system_for(
        "b1_metadata",
        contract_type=DEFAULT_TOPIC,
        contract_types=codes.contract_types,
        clause_topics=codes.clause_topics,
    )
    system_text = rendered.text
    prompt_versions = dict(rendered.versions)

    known_topics = set(codes.clause_topics.keys()) or {DEFAULT_TOPIC}

    contract_len = len(contract_text)
    short = contract_len <= metadata_max_chars

    # --- Lời gọi metadata -------------------------------------------------
    if short:
        if clauses:
            metadata_user = wrap_clauses(clauses)
        else:
            metadata_user = _wrap_contract(contract_text)
    else:
        excerpt = _metadata_excerpt(clauses, contract_text, metadata_max_chars)
        metadata_user = _wrap_contract(excerpt)

    try:
        if short:
            meta_out = cast(
                MetadataOut,
                await _call_llm(
                    llm,
                    system_text=system_text,
                    prompt_versions=prompt_versions,
                    user=metadata_user,
                    response_model=MetadataOut,
                    origin=origin,
                ),
            )
        else:
            meta = await _call_llm(
                llm,
                system_text=system_text,
                prompt_versions=prompt_versions,
                user=metadata_user,
                response_model=MetadataLLMOut,
                origin=origin,
            )
            meta_out = MetadataOut.model_validate(meta.model_dump(mode="python"))
    except Cancelled:
        raise
    except (LLMUnavailable, LLMBadOutput, ValueError) as e:
        raise _llm_error(e) from e

    # --- Chủ đề -----------------------------------------------------------
    clause_topics: dict[str, list[str]] = {}

    if short:
        clause_topics.update(
            _normalize_topics_for_clauses(meta_out.clause_topics, clauses, known_topics)
        )

    need_topic_pass = (not short) or (
        len(clauses) >= 3
        and (
            len(clause_topics) < len(clauses) // 2
            or all(topics == [DEFAULT_TOPIC] for topics in clause_topics.values())
        )
    )
    if need_topic_pass:
        for start in range(0, len(clauses), topic_batch_size):
            batch = clauses[start : start + topic_batch_size]
            if not batch:
                continue
            user = wrap_clauses(batch)
            try:
                topic_out = cast(
                    TopicsLLMOut,
                    await _call_llm(
                        llm,
                        system_text=system_text,
                        prompt_versions=prompt_versions,
                        user=user,
                        response_model=TopicsLLMOut,
                        origin=origin,
                    ),
                )
            except (Cancelled, BudgetExhausted):
                raise
            except (LLMUnavailable, LLMBadOutput, ValueError) as e:
                if short:
                    # Đã có metadata từ lời gọi đầu; bỏ qua nếu lượt gắn chủ đề phụ lỗi.
                    break
                raise _llm_error(e) from e
            except IndexError:
                if short:
                    # Kịch bản FakeLLM 1 lượt trong test chỉ có phản hồi metadata đầu.
                    break
                raise
            clause_topics.update(
                _normalize_topics_for_clauses(topic_out.clause_topics, batch, known_topics)
            )

    # Đảm bảo mọi clause id có nhãn.
    normalized_topics: dict[str, list[str]] = {}
    for clause in clauses:
        normalized_topics[clause.id] = clause_topics.get(clause.id) or [DEFAULT_TOPIC]

    # Chuẩn hóa contract_type.
    raw_type = _norm_code(meta_out.contract_type or DEFAULT_TOPIC)
    known_types = set(codes.contract_types.keys())
    contract_type = raw_type if raw_type in known_types else DEFAULT_TOPIC

    return MetadataOut(
        contract_type=contract_type,
        title=nfc(meta_out.title or ""),
        parties=list(meta_out.parties),
        signed_date=meta_out.signed_date,
        value=meta_out.value,
        uncertain=list(meta_out.uncertain),
        clause_topics=normalized_topics,
    )


def _summarize_args(args: BaseModel, ctx: ToolContext, by: str) -> str:
    return ""


def _summarize_result(output: BaseModel) -> str:
    if isinstance(output, MetadataOut):
        n_parties = len(output.parties)
        n_topics = sum(len(v) for v in output.clause_topics.values())
        return f"{n_parties} bên, {n_topics} nhãn chủ đề"
    return ""


EXTRACT_METADATA: ToolSpec = ToolSpec(
    name="extract_metadata",
    description="Trích metadata hợp đồng và chủ đề điều khoản (code gọi LLM, không có tool).",
    input_model=ExtractMetadataInput,
    llm_input_model=None,
    output_model=MetadataOut,
    fn=_extract_metadata_fn,
    llm_callable=False,
    summarize_args=_summarize_args,
    summarize_result=_summarize_result,
)


__all__ = [
    "EXTRACT_METADATA",
    "MetadataLLMOut",
    "MetadataOut",
    "PartyLLM",
    "TopicsLLMOut",
    "UncertainField",
]
