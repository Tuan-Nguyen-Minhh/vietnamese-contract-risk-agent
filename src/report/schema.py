"""Schema `Finding` và `Report` — nguồn sự thật phía backend (spec agent §13, CLAUDE.md §9)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, model_validator

from src.domain.types import Assumption, IllegalGroup, LegalRef, Metadata, UnfavorableGroup

Category = Literal["illegal", "unfavorable"]
Severity = Literal["critical", "medium", "low"]
Confidence = Literal["high", "medium", "low"]
Source = Literal["rule", "checklist", "llm"]

# Dòng miễn trừ trách nhiệm cố định (Global Constraints plan agent, README §3).
DISCLAIMER = "Báo cáo mang tính tham khảo, không thay thế tư vấn của luật sư."

_ILLEGAL_GROUPS = frozenset({"L1", "L2", "L3", "L4", "L5"})
_UNFAVORABLE_GROUPS = frozenset({"B1", "B2", "B3", "B4", "B5"})


class Finding(BaseModel):
    """Một phát hiện trong báo cáo (spec §13): Sai luật (`illegal`) hoặc Bất lợi (`unfavorable`)."""

    id: str
    category: Category
    group: IllegalGroup | UnfavorableGroup
    severity: Severity
    title: str
    clause_id: str | None
    location: str
    quote: str | None
    legal_basis: list[LegalRef]
    disadvantaged_parties: list[str]
    explanation: str
    suggestion: str
    confidence: Confidence
    source: Source
    rule_id: str | None = None

    @model_validator(mode="after")
    def check_cross_field_constraints(self) -> "Finding":
        """Ràng buộc chéo trường (spec §13); quy tắc không thể gán khi khai báo từng trường."""
        if self.category == "illegal":
            if self.group not in _ILLEGAL_GROUPS:
                raise ValueError("Finding Sai luật phải có group L1–L5")
            if self.severity != "critical":
                raise ValueError("Finding Sai luật phải có severity 'critical'")
            if not self.legal_basis:
                raise ValueError("Finding Sai luật phải có legal_basis không rỗng")
            if self.disadvantaged_parties:
                raise ValueError("Finding Sai luật phải có disadvantaged_parties rỗng")
        else:
            if self.group not in _UNFAVORABLE_GROUPS:
                raise ValueError("Finding Bất lợi phải có group B1–B5")
            if self.severity == "critical":
                raise ValueError("Finding Bất lợi chỉ có severity 'medium' hoặc 'low'")
            if not self.disadvantaged_parties:
                raise ValueError("Finding Bất lợi phải có disadvantaged_parties không rỗng")

        if self.quote is None and self.source != "checklist":
            raise ValueError("quote chỉ được null khi source = 'checklist'")
        if self.source == "rule" and self.rule_id is None:
            raise ValueError("source = 'rule' phải có rule_id")
        if (
            self.source == "checklist"
            and self.rule_id is not None
            and not self.rule_id.startswith("checklist:")
        ):
            raise ValueError("rule_id của finding checklist phải bắt đầu bằng 'checklist:'")
        return self


class Report(BaseModel):
    """Báo cáo đầy đủ một phiên bản (không phải phần chênh lệch); `verified_on` = `signed_date`."""

    version: int
    metadata: Metadata
    assumptions: list[Assumption]
    findings: list[Finding]
    incomplete: bool
    incomplete_reasons: list[str]
    disclaimer: str
    verified_on: date
