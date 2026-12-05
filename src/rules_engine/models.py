"""Kiểu dữ liệu rules engine (spec agent §9.3; plan quy tắc Task 1 mở rộng).

Task 8 (plan agent) tạo **dạng tối thiểu**, đúng tên và trường mà plan quy tắc
(`docs/superpowers/plans/2026-12-04-rules.md` Task 1) dùng và mở rộng:
`FactRequest`, `FactAnswer`, `FactSet` (`Fact` là model rỗng tạm), `FactPrep`, `RuleHit`.
Không đổi nghĩa các trường khi mở rộng.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from src.domain.types import RoleCode
from src.retrieval.store import normalize_article, normalize_law

__all__ = [
    "Fact",
    "FactAnswer",
    "FactExtractedBy",
    "FactPrep",
    "FactRequest",
    "FactSet",
    "RoleCode",
    "RuleBasisKind",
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
# Dữ kiện số (dạng tối thiểu; plan quy tắc Task 1 mở rộng)
# ---------------------------------------------------------------------------


class Fact(BaseModel):
    """Một dữ kiện đã trích. Model rỗng tạm; plan quy tắc Task 1 thêm trường."""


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


class FactSet(BaseModel):
    """Tập dữ kiện đã trích; `items` khóa `"{rule_id}:{fact_name}"` (plan quy tắc Task 1)."""

    items: dict[str, list[Fact]] = Field(default_factory=dict)


class FactPrep(BaseModel):
    """Kết quả bước `prepare_facts`: dữ kiện code đã trích + các yêu cầu cần LLM hỗ trợ."""

    facts: FactSet = Field(default_factory=FactSet)
    requests: list[FactRequest] = Field(default_factory=list)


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
