"""`RulesEngine` Protocol + `StubRulesEngine` (spec agent §9.3; plan agent Task 8).

`StubRulesEngine` chỉ dùng cho test: quy tắc giả khớp regex trên `Clause.text`.
Engine thật (`YamlRulesEngine`, plan quy tắc) cài cùng Protocol; `prepare_facts` →
`accept_llm_facts` → `run`. Engine là code thuần: không gọi LLM.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol, cast

import yaml

from src.domain.types import Clause, RoleCode
from src.guardrails.text import nfc
from src.rules_engine.models import (
    FactAnswer,
    FactPrep,
    FactSet,
    RuleBasisKind,
    RuleCategory,
    RuleHit,
    RuleSeverity,
    normalize_article,
    normalize_law,
)


class RulesEngine(Protocol):
    """Engine quy tắc cứng (spec agent §9.3)."""

    def prepare_facts(
        self, clauses: list[Clause], topics: dict[str, list[str]], contract_type: str, on_date: date
    ) -> FactPrep:
        """Trích dữ kiện bằng code; trả các yêu cầu `FactRequest` cần LLM hỗ trợ."""
        ...

    def accept_llm_facts(
        self, prep: FactPrep, clauses: list[Clause], answers: list[FactAnswer]
    ) -> FactSet:
        """Nhận trả lời LLM; code đọc lại con số từ `quote`; trả `FactSet` đầy đủ."""
        ...

    async def run(
        self,
        clauses: list[Clause],
        topics: dict[str, list[str]],
        contract_type: str,
        on_date: date,
        category: RuleCategory,
        facts: FactSet,
    ) -> list[RuleHit]:
        """Chạy các quy tắc `category`, lọc hiệu lực tại `on_date`, trả `RuleHit`."""
        ...


@dataclass
class _StubRule:
    """Quy tắc giả trong fixture: regex `pattern` khớp `Clause.text`."""

    id: str
    category: RuleCategory
    group: str
    title: str
    description: str
    pattern: str
    severity: RuleSeverity
    suggestion: str
    legal_basis: list[tuple[str, str]]
    basis_kind: RuleBasisKind
    effective_from: date
    effective_to: date | None
    disadvantaged_role: RoleCode | None
    measured: dict[str, str] = field(default_factory=dict)


def _parse_date(value: Any, default: date | None = None) -> date | None:
    if value is None:
        return default
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"Không đọc được ngày: {value!r}")


def _as_legal_basis(value: Any) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for item in value or []:
        if isinstance(item, dict):
            law = normalize_law(str(item["law"]))
            article = normalize_article(str(item["article"]))
            result.append((law, article))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            result.append((normalize_law(str(item[0])), normalize_article(str(item[1]))))
        else:
            raise ValueError(f"legal_basis không hợp lệ: {item!r}")
    return result


class StubRulesEngine:
    """Bản giả chỉ cho test: khớp regex `pattern`, `confidence="high"`, `extracted_by="code"`."""

    def __init__(self, rules: list[_StubRule]) -> None:
        self._rules: list[_StubRule] = rules

    @classmethod
    def load(cls, path: Path) -> StubRulesEngine:
        """Nạp danh sách quy tắc giả từ YAML, NFC mọi chuỗi."""
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or []
        rules: list[_StubRule] = []
        for raw in data:
            category = str(raw.get("category", "illegal"))
            if category not in ("illegal", "unfavorable"):
                raise ValueError(f"category không hợp lệ: {category!r}")
            default_severity = "critical" if category == "illegal" else "medium"
            severity = str(raw.get("severity", default_severity))
            basis_kind = str(raw.get("basis_kind", "none"))
            disadvantaged_role = raw.get("disadvantaged_role")
            measured_raw = raw.get("measured") or {}
            effective_from = _parse_date(raw.get("effective_from"), default=date.min) or date.min
            rules.append(
                _StubRule(
                    id=nfc(str(raw["id"])),
                    category=cast(RuleCategory, category),
                    group=nfc(str(raw.get("group", ""))),
                    title=nfc(str(raw.get("title", ""))),
                    description=nfc(str(raw.get("description", ""))),
                    pattern=nfc(str(raw["pattern"])),
                    severity=cast(RuleSeverity, severity),
                    suggestion=nfc(str(raw.get("suggestion", ""))),
                    legal_basis=_as_legal_basis(raw.get("legal_basis")),
                    basis_kind=cast(RuleBasisKind, basis_kind),
                    effective_from=effective_from,
                    effective_to=_parse_date(raw.get("effective_to")),
                    disadvantaged_role=(
                        None
                        if disadvantaged_role is None
                        else cast(RoleCode, str(disadvantaged_role))
                    ),
                    measured={nfc(str(k)): nfc(str(v)) for k, v in dict(measured_raw).items()},
                )
            )
        return cls(rules=rules)

    def prepare_facts(
        self, clauses: list[Clause], topics: dict[str, list[str]], contract_type: str, on_date: date
    ) -> FactPrep:
        """Bản giả: `FactPrep` rỗng."""
        return FactPrep(facts=FactSet(), requests=[])

    def accept_llm_facts(
        self, prep: FactPrep, clauses: list[Clause], answers: list[FactAnswer]
    ) -> FactSet:
        """Bản giả: trả lại `prep.facts`."""
        return prep.facts

    async def run(
        self,
        clauses: list[Clause],
        topics: dict[str, list[str]],
        contract_type: str,
        on_date: date,
        category: RuleCategory,
        facts: FactSet,
    ) -> list[RuleHit]:
        """Mỗi match regex trên mỗi clause -> `RuleHit`; lọc `category` + hiệu lực `on_date`."""
        hits: list[RuleHit] = []
        for rule in self._rules:
            if rule.category != category:
                continue
            if rule.effective_from > on_date:
                continue
            if rule.effective_to is not None and on_date > rule.effective_to:
                continue
            compiled = re.compile(rule.pattern)
            for clause in clauses:
                for match in compiled.finditer(clause.text):
                    hits.append(
                        RuleHit(
                            rule_id=rule.id,
                            clause_id=clause.id,
                            category=rule.category,
                            group=rule.group,
                            severity=rule.severity,
                            title=rule.title,
                            description=rule.description,
                            explanation=rule.description,
                            suggestion=rule.suggestion,
                            legal_basis=list(rule.legal_basis),
                            quote_start=match.start(),
                            quote_end=match.end(),
                            measured=dict(rule.measured),
                            disadvantaged_role=rule.disadvantaged_role,
                            confidence="high",
                            extracted_by="code",
                            basis_kind=rule.basis_kind,
                        )
                    )
        return hits
