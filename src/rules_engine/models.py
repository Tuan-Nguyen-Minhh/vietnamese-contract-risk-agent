"""Kiểu dữ liệu rules engine (spec agent §9.3; plan quy tắc Task 1 mở rộng).

Task 8 (plan agent) tạo dạng tối thiểu; plan quy tắc Task 1 mở rộng (mô hình quy tắc,
`Fact`, `FactSet`, `FactPrep`) mà không đổi nghĩa các trường cũ.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.domain.types import RoleCode
from src.retrieval.store import normalize_article, normalize_law

__all__ = [
    "CaseClause",
    "CaseExpect",
    "DurationUnit",
    "Fact",
    "FactAnswer",
    "FactExtractedBy",
    "FactKind",
    "FactPrep",
    "FactRequest",
    "FactSet",
    "FactSpec",
    "FactStats",
    "LegalRefSpec",
    "Per",
    "Review",
    "RoleCode",
    "Rule",
    "RuleBasisKind",
    "RuleCase",
    "RuleCategory",
    "RuleHit",
    "RuleSeverity",
    "normalize_article",
    "normalize_law",
]

# `RuleHit.category`, `RulesEngine.run(category=...)`. Tách khỏi `AgentStep` (CLAUDE.md §6).
RuleCategory = Literal["illegal", "unfavorable"]

# `RuleHit.basis_kind`: ngưỡng Sai luật lấy từ quy định bắt buộc, Bất lợi từ mặc định luật.
RuleBasisKind = Literal["mandatory", "default", "none"]

RuleSeverity = Literal["critical", "medium", "low"]

# Kiểu trích dữ kiện: `code` trích sẵn, `llm` chỉ ra đoạn rồi code đọc lại con số (CLAUDE.md §7).
FactExtractedBy = Literal["code", "llm"]

# ---------------------------------------------------------------------------
# Quy tắc YAML (spec quy tắc §8)
# ---------------------------------------------------------------------------

FactKind = Literal["percent", "money", "duration", "amount_pair", "phrase"]
Per = Literal["total", "day", "month", "year"]
DurationUnit = Literal["day", "week", "month", "year"]

_ILLEGAL_GROUPS = ("L1", "L2", "L3", "L4", "L5")
# B2 thuộc checklist, không phải quy tắc (spec §8.2).
_UNFAVORABLE_RULE_GROUPS = ("B1", "B3", "B4", "B5")
_LLM_FALLBACK_KINDS = ("percent", "money", "duration")

_STRICT = ConfigDict(extra="forbid")


class FactSpec(BaseModel):
    """Khai báo một dữ kiện cần trích (spec §7.2, §8.2)."""

    model_config = _STRICT

    kind: FactKind
    scope: Literal["clause", "contract"] = "clause"
    topics: list[str] | None = None
    near: list[str] = Field(default_factory=list)
    window: int = Field(default=80, gt=0)
    hint: str = ""
    llm_fallback: bool = False
    default_per: Per | None = "total"
    phrases: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.kind == "phrase" and not self.phrases:
            raise ValueError("phrases: bắt buộc không rỗng khi kind là phrase")
        if self.kind != "phrase" and self.phrases:
            raise ValueError("phrases: chỉ dùng được khi kind là phrase")
        if self.llm_fallback and self.kind not in _LLM_FALLBACK_KINDS:
            raise ValueError(f"llm_fallback: không dùng được với kind {self.kind}")
        return self


class LegalRefSpec(BaseModel):
    """Căn cứ pháp lý `{law, article}`; chuẩn hóa như kho luật."""

    model_config = _STRICT

    law: str
    article: str

    @field_validator("law", mode="before")
    @classmethod
    def _norm_law(cls, v: object) -> str:
        return normalize_law(str(v))

    @field_validator("article", mode="before")
    @classmethod
    def _norm_article(cls, v: object) -> str:
        return normalize_article(str(v))


class CaseClause(BaseModel):
    model_config = _STRICT

    text: str
    topics: list[str]


class CaseExpect(BaseModel):
    model_config = _STRICT

    hit: bool
    measured: dict[str, str] | None = None
    confidence: Literal["high", "medium"] | None = None


class RuleCase(BaseModel):
    """Một test trong YAML: `text` + `topics` (một điều khoản) hoặc `clauses`."""

    model_config = _STRICT

    text: str | None = None
    topics: list[str] = Field(default_factory=list)
    clauses: list[CaseClause] | None = None
    contract_type: str | None = None
    on_date: date | None = None
    expect: CaseExpect

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.text is None) == (self.clauses is None):
            raise ValueError("tests: cần đúng một trong text, clauses")
        return self


class Review(BaseModel):
    model_config = _STRICT

    reviewed_by: str | None = None
    reviewed_at: date | None = None
    sources: list[str] = Field(default_factory=list)


class Rule(BaseModel):
    """Một quy tắc cứng (spec §8.2). Ràng buộc cần mã dùng chung nằm ở `loader.py`."""

    model_config = _STRICT

    id: str = Field(pattern=r"^[A-Z0-9-]+$")
    category: RuleCategory
    group: str
    title: str
    contract_types: list[str] = Field(min_length=1)
    topics: list[str] = Field(min_length=1)
    severity: RuleSeverity
    confidence: Literal["high", "medium"]
    legal_basis: list[LegalRefSpec] = Field(default_factory=list)
    basis_kind: RuleBasisKind
    effective_from: date
    effective_to: date | None = None
    disadvantaged_role: RoleCode | None = None
    params: dict[str, Decimal] = Field(default_factory=dict)
    facts: dict[str, FactSpec]
    anchor: str | None = None
    condition: str
    explanation: str
    suggestion: str
    tests: list[RuleCase]
    review: Review | None = None

    @property
    def anchor_name(self) -> str:
        """Dữ kiện quyết định chỗ gắn hit: `anchor` hoặc dữ kiện đầu tiên."""
        return self.anchor or next(iter(self.facts))

    @model_validator(mode="after")
    def _check(self) -> Self:
        errors: list[str] = []
        if self.category == "illegal":
            if self.group not in _ILLEGAL_GROUPS:
                errors.append(f"group: {self.group} không hợp với category illegal (L1-L5)")
            if self.basis_kind != "mandatory":
                errors.append("basis_kind: category illegal chỉ nhận mandatory")
            if self.severity != "critical":
                errors.append("severity: category illegal chỉ nhận critical")
            if self.disadvantaged_role is not None:
                errors.append("disadvantaged_role: chỉ dùng cho category unfavorable")
        else:
            if self.group not in _UNFAVORABLE_RULE_GROUPS:
                errors.append(
                    f"group: {self.group} không hợp với category unfavorable "
                    "(B1, B3, B4, B5; B2 thuộc checklist)"
                )
            if self.basis_kind == "mandatory":
                errors.append("basis_kind: category unfavorable chỉ nhận default hoặc none")
            if self.severity == "critical":
                errors.append("severity: category unfavorable chỉ nhận medium hoặc low")
        if self.basis_kind in ("mandatory", "default") and not self.legal_basis:
            errors.append(f"legal_basis: bắt buộc khi basis_kind là {self.basis_kind}")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            errors.append("effective_to: trước effective_from")
        if not self.facts:
            errors.append("facts: cần ít nhất một dữ kiện")
        elif self.anchor is not None and self.anchor not in self.facts:
            errors.append(f"anchor: {self.anchor} không có trong facts")
        if not self.condition.strip():
            errors.append("condition: không được rỗng")
        if not any(c.expect.hit for c in self.tests):
            errors.append("tests: thiếu test dương (hit: true)")
        if not any(not c.expect.hit for c in self.tests):
            errors.append("tests: thiếu test âm (hit: false)")
        if errors:
            raise ValueError("; ".join(errors))
        return self


# ---------------------------------------------------------------------------
# Dữ kiện đã trích
# ---------------------------------------------------------------------------


class Fact(BaseModel):
    """Một dữ kiện đã trích; `clause.text[start:end]` là đoạn nguồn."""

    rule_id: str
    name: str
    kind: FactKind
    clause_id: str
    start: int
    end: int
    extracted_by: FactExtractedBy
    value: Decimal | None = None
    per: Per | None = None
    amount: int | None = None
    unit: DurationUnit | None = None
    working_days: bool = False
    digits: int | None = None
    words: int | None = None
    matched: str | None = None


class FactRequest(BaseModel):
    """Yêu cầu trích một dữ kiện khi code không tìm thấy ứng viên; LLM `b3.extract` chỉ ra đoạn."""

    request_id: str
    clause_id: str
    kind: str
    hint: str


class FactAnswer(BaseModel):
    """Trả lời của LLM cho `FactRequest`; code đọc lại con số từ `quote`, không tin `value`."""

    request_id: str
    found: bool
    quote: str | None = None
    value: Decimal | None = None
    per: str | None = None


class FactStats(BaseModel):
    code: int = 0
    llm_accepted: int = 0
    llm_rejected: int = 0
    # `id` quy tắc `scope: contract` mà `run` chỉ xét 25 tổ hợp đầu (spec §7.2); `run` ghi vào.
    truncated_rules: list[str] = Field(default_factory=list)


class FactSet(BaseModel):
    """Tập dữ kiện đã trích; `items` khóa `"{rule_id}:{fact_name}"`."""

    items: dict[str, list[Fact]] = Field(default_factory=dict)
    stats: FactStats = Field(default_factory=FactStats)
    rejections: list[tuple[str, str]] = Field(default_factory=list)


class FactPrep(BaseModel):
    """Kết quả `prepare_facts`: dữ kiện code đã trích + yêu cầu cần LLM.

    `pending`: `request_id` -> `(rule_id, fact_name)`.
    """

    facts: FactSet = Field(default_factory=FactSet)
    requests: list[FactRequest] = Field(default_factory=list)
    pending: dict[str, tuple[str, str]] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Kết quả một quy tắc
# ---------------------------------------------------------------------------


class RuleHit(BaseModel):
    """Một vi phạm quy tắc đã xác định bằng code; kết quả định lượng do engine quyết định.

    `quote_start`/`quote_end` là vị trí đoạn trích trong `clause.text`;
    `clause.text[quote_start:quote_end]` không rỗng.
    `disadvantaged_role is None` với hit Bất lợi nghĩa là mọi bên.
    """

    rule_id: str
    clause_id: str
    category: RuleCategory
    group: str
    severity: RuleSeverity
    title: str
    description: str
    explanation: str
    suggestion: str
    legal_basis: list[tuple[str, str]]
    quote_start: int
    quote_end: int
    measured: dict[str, str]
    disadvantaged_role: RoleCode | None
    confidence: Literal["high", "medium"]
    extracted_by: FactExtractedBy
    basis_kind: RuleBasisKind
