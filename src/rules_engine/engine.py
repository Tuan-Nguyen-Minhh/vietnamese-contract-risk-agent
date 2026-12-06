"""`RulesEngine` Protocol + `StubRulesEngine` (spec agent §9.3; plan agent Task 8).

`StubRulesEngine` chỉ dùng cho test: quy tắc giả khớp regex trên `Clause.text`.
Engine thật (`YamlRulesEngine`, plan quy tắc) cài cùng Protocol; `prepare_facts` →
`accept_llm_facts` → `run`. Engine là code thuần: không gọi LLM.
"""

from __future__ import annotations

import asyncio
import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, cast

import yaml

from src.domain.codes import Codes
from src.domain.types import Clause, RoleCode
from src.guardrails.text import nfc
from src.rules_engine.condition import Condition, ConditionError, compile_condition, render_template
from src.rules_engine.facts import accept_llm_facts, applicable_rules, prepare_facts
from src.rules_engine.loader import RuleLoadError, load_rules
from src.rules_engine.models import (
    Fact,
    FactAnswer,
    FactPrep,
    FactSet,
    Rule,
    RuleBasisKind,
    RuleCase,
    RuleCategory,
    RuleHit,
    RuleSeverity,
    normalize_article,
    normalize_law,
)
from src.rules_engine.vn_numbers import format_vn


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


# ---------------------------------------------------------------------------
# Engine thật (plan quy tắc Task 6)
# ---------------------------------------------------------------------------

#: Số tổ hợp tối đa xét cho quy tắc có dữ kiện `scope: contract` (spec §7.2).
MAX_CONTRACT_COMBOS = 25

_UNIT_VN = {"day": "ngày", "week": "tuần", "month": "tháng", "year": "năm"}
_PER_VN = {"day": "/ngày", "month": "/tháng", "year": "/năm"}

_Combo = tuple[Fact | None, ...]


def _display(fact: Fact) -> str:
    """Chuỗi hiển thị của một dữ kiện trong `RuleHit.measured`."""
    if fact.kind == "percent" and fact.value is not None:
        return f"{format_vn(fact.value)}%{_PER_VN.get(fact.per or 'total', '')}"
    if fact.kind == "money" and fact.amount is not None:
        return f"{format_vn(Decimal(fact.amount))} đ"
    if fact.kind == "duration" and fact.value is not None and fact.unit is not None:
        unit = "ngày làm việc" if fact.working_days and fact.unit == "day" else _UNIT_VN[fact.unit]
        return f"{format_vn(fact.value)} {unit}"
    if fact.kind == "amount_pair" and fact.digits is not None and fact.words is not None:
        return f"{format_vn(Decimal(fact.digits))} đ / {format_vn(Decimal(fact.words))} đ"
    return fact.matched or ""


def _combos(lists: list[list[Fact | None]]) -> Iterator[_Combo]:
    """Tổ hợp theo thứ tự vị trí (dữ kiện khai trước đổi chậm nhất); bỏ tổ hợp trùng span."""
    for combo in itertools.product(*lists):
        spans = [(f.clause_id, f.start, f.end) for f in combo if f is not None]
        if len(set(spans)) < len(spans):
            continue
        yield combo


class YamlRulesEngine:
    """Engine quy tắc YAML: code thuần, không gọi LLM, không đọc file trong `run`."""

    def __init__(self, rules: list[Rule], conditions: dict[str, Condition]) -> None:
        self._rules = rules
        self._conditions = conditions

    @property
    def rules(self) -> list[Rule]:
        return list(self._rules)

    @classmethod
    def load(cls, rules_dir: Path, codes: Codes) -> YamlRulesEngine:
        """Nạp `rules_dir` rồi biên dịch mọi `condition`; lỗi gom vào một `RuleLoadError`."""
        rules = load_rules(rules_dir, codes)
        return cls._build(rules, rules_dir)

    @classmethod
    def from_rules(cls, rules: list[Rule]) -> YamlRulesEngine:
        """Dựng từ `Rule` đã có (test); `RuleLoadError` nếu `condition` không biên dịch được."""
        return cls._build(rules, Path("."))

    @classmethod
    def _build(cls, rules: list[Rule], rules_dir: Path) -> YamlRulesEngine:
        conditions: dict[str, Condition] = {}
        errors: list[str] = []
        for rule in rules:
            try:
                conditions[rule.id] = compile_condition(
                    rule.condition, set(rule.facts), set(rule.params)
                )
            except ConditionError as exc:
                path = rules_dir / rule.category / f"{rule.id}.yaml"
                errors.append(f"{path}: condition: {exc}")
        if errors:
            raise RuleLoadError(rules_dir, errors)
        return cls(rules, conditions)

    def prepare_facts(
        self, clauses: list[Clause], topics: dict[str, list[str]], contract_type: str, on_date: date
    ) -> FactPrep:
        return prepare_facts(self._rules, clauses, topics, contract_type, on_date)

    def accept_llm_facts(
        self, prep: FactPrep, clauses: list[Clause], answers: list[FactAnswer]
    ) -> FactSet:
        return accept_llm_facts(prep, clauses, answers)

    async def run(
        self,
        clauses: list[Clause],
        topics: dict[str, list[str]],
        contract_type: str,
        on_date: date,
        category: RuleCategory,
        facts: FactSet,
    ) -> list[RuleHit]:
        """Chạy quy tắc `category` có hiệu lực tại `on_date`; một hit tối đa mỗi (quy tắc, clause).

        Quy tắc có dữ kiện `scope: contract` bị cắt còn 25 tổ hợp đầu mỗi lượt xét; khi đó
        `facts.stats.truncated_rules` được thêm `rule.id` (hàm này ghi vào `facts`).
        """
        order = {c.id: i for i, c in enumerate(clauses)}
        by_id = {c.id: c for c in clauses}
        hits: list[RuleHit] = []
        for rule in applicable_rules(self._rules, contract_type, on_date):
            if rule.category == category:
                hits.extend(self._run_rule(rule, clauses, order, by_id, facts))
        return hits

    def _run_rule(
        self,
        rule: Rule,
        clauses: list[Clause],
        order: dict[str, int],
        by_id: dict[str, Clause],
        facts: FactSet,
    ) -> list[RuleHit]:
        names = list(rule.facts)
        pos = {n: i for i, n in enumerate(names)}
        has_contract = any(s.scope == "contract" for s in rule.facts.values())
        cond = self._conditions[rule.id]
        unknown = len(order)

        def key(f: Fact) -> tuple[int, int, int]:
            return (order.get(f.clause_id, unknown), f.start, f.end)

        pool = {
            n: sorted(
                (f for f in facts.items.get(f"{rule.id}:{n}", []) if f.clause_id in order), key=key
            )
            for n in names
        }
        hit_clauses: set[str] = set()
        hits: list[RuleHit] = []
        # Quy tắc chỉ có dữ kiện contract: một lượt trên toàn hợp đồng; ngược lại mỗi điều khoản
        # một lượt (dữ kiện clause giới hạn ở điều khoản đó, dữ kiện contract lấy cả hợp đồng).
        passes: list[Clause | None] = (
            [None]
            if (has_contract and not any(s.scope == "clause" for s in rule.facts.values()))
            else list(clauses)
        )
        for current in passes:
            lists: list[list[Fact | None]] = []
            for n in names:
                scope = rule.facts[n].scope
                cand: list[Fact | None] = [
                    f
                    for f in pool[n]
                    if scope == "contract" or (current is not None and f.clause_id == current.id)
                ]
                lists.append(cand or [None])
            if lists[pos[rule.anchor_name]] == [None]:
                continue
            truncated = False
            taken = 0
            for combo in _combos(lists):
                if has_contract and taken >= MAX_CONTRACT_COMBOS:
                    truncated = True
                    break
                taken += 1
                anchor = combo[pos[rule.anchor_name]]
                if anchor is None or anchor.clause_id in hit_clauses:
                    continue
                binding = dict(zip(names, combo, strict=True))
                if not cond.evaluate(binding, rule.params):
                    continue
                hit_clauses.add(anchor.clause_id)
                hits.append(self._make_hit(rule, binding, anchor, by_id))
                if not has_contract:
                    break
            if truncated and rule.id not in facts.stats.truncated_rules:
                facts.stats.truncated_rules.append(rule.id)
        return hits

    @staticmethod
    def _make_hit(
        rule: Rule, binding: dict[str, Fact | None], anchor: Fact, by_id: dict[str, Clause]
    ) -> RuleHit:
        measured: dict[str, str] = {}
        for name, fact in binding.items():
            if fact is None:
                continue
            if fact.clause_id != anchor.clause_id and fact.clause_id in by_id:
                measured[name] = by_id[fact.clause_id].label
            else:
                measured[name] = _display(fact)
        llm = any(f is not None and f.extracted_by == "llm" for f in binding.values())
        return RuleHit(
            rule_id=rule.id,
            clause_id=anchor.clause_id,
            category=rule.category,
            group=rule.group,
            severity=rule.severity,
            title=rule.title,
            description=rule.title,
            explanation=render_template(rule.explanation, binding, rule.params),
            suggestion=render_template(rule.suggestion, binding, rule.params),
            legal_basis=[(ref.law, ref.article) for ref in rule.legal_basis],
            quote_start=anchor.start,
            quote_end=anchor.end,
            measured=measured,
            disadvantaged_role=rule.disadvantaged_role,
            confidence="medium" if rule.confidence == "medium" or llm else "high",
            extracted_by="llm" if llm else "code",
            basis_kind=rule.basis_kind,
        )


def run_case(engine: YamlRulesEngine, rule: Rule, case: RuleCase) -> list[RuleHit]:
    """Chạy một `tests:` của quy tắc, chỉ dữ kiện do code trích (không LLM)."""
    sources = (
        [(c.text, c.topics) for c in case.clauses]
        if case.clauses is not None
        else [(case.text or "", case.topics)]
    )
    clauses = [
        Clause(id=f"c{i}", label=f"Điều {i}", heading=None, text=t, start=0, end=len(t))
        for i, (t, _) in enumerate(sources, start=1)
    ]
    topics = {f"c{i}": list(tp) for i, (_, tp) in enumerate(sources, start=1)}
    first = rule.contract_types[0]
    contract_type = case.contract_type or (first if first != "all" else "khac")
    on_date = case.on_date or rule.effective_from
    prep = engine.prepare_facts(clauses, topics, contract_type, on_date)
    facts = engine.accept_llm_facts(prep, clauses, [])
    hits = asyncio.run(engine.run(clauses, topics, contract_type, on_date, rule.category, facts))
    return [h for h in hits if h.rule_id == rule.id]
