"""Chuẩn bị dữ kiện cho engine (spec quy tắc §7.1-7.3; plan quy tắc Task 4).

`prepare_facts` chạy bộ trích bằng code, rồi xếp yêu cầu cho LLM ở chỗ code không tìm thấy.
`accept_llm_facts` kiểm câu trả lời của LLM: LLM chỉ ra đoạn, con số luôn do code đọc lại.
Không log, không trace nội dung điều khoản.
"""

from __future__ import annotations

from datetime import date

from src.domain.types import Clause
from src.guardrails.text import locate_verbatim
from src.rules_engine.extractors import extract
from src.rules_engine.models import (
    Fact,
    FactAnswer,
    FactPrep,
    FactRequest,
    FactSet,
    FactSpec,
    Rule,
)
from src.rules_engine.vn_numbers import NumberSpan, find_numbers

__all__ = ["accept_llm_facts", "applicable_rules", "in_scope", "prepare_facts"]

_LLM_KINDS = ("percent", "money", "duration")
_PERIODS = ("day", "month", "year")


def applicable_rules(rules: list[Rule], contract_type: str, on_date: date) -> list[Rule]:
    """Quy tắc áp dụng cho loại hợp đồng và có hiệu lực tại `on_date` (hai đầu đều tính)."""
    return [
        r
        for r in rules
        if (contract_type in r.contract_types or "all" in r.contract_types)
        and r.effective_from <= on_date
        and (r.effective_to is None or on_date <= r.effective_to)
    ]


def in_scope(spec: FactSpec, rule: Rule, clause_topics: list[str]) -> bool:
    """Điều khoản thuộc phạm vi dữ kiện: `topics` của dữ kiện (nếu có) thay `topics` của quy tắc."""
    topics = spec.topics or rule.topics
    return "any" in topics or bool(set(topics) & set(clause_topics))


def prepare_facts(
    rules: list[Rule],
    clauses: list[Clause],
    topics: dict[str, list[str]],
    contract_type: str,
    on_date: date,
) -> FactPrep:
    """Trích dữ kiện bằng code; tạo `FactRequest` khi không có ứng viên mà `llm_fallback` bật.

    `request_id` đánh `r1, r2, ...` theo thứ tự quy tắc, dữ kiện, điều khoản. Dữ kiện
    `scope: contract` chỉ nhờ LLM khi không điều khoản nào trong phạm vi có ứng viên.
    """
    prep = FactPrep()
    counter = 0
    for rule in applicable_rules(rules, contract_type, on_date):
        for name, spec in rule.facts.items():
            scoped = [c for c in clauses if in_scope(spec, rule, topics.get(c.id, []))]
            key = f"{rule.id}:{name}"
            empty: list[Clause] = []
            for clause in scoped:
                found = extract(spec, clause, rule_id=rule.id, name=name)
                if found:
                    prep.facts.items.setdefault(key, []).extend(found)
                    prep.facts.stats.code += len(found)
                else:
                    empty.append(clause)
            if not spec.llm_fallback:
                continue
            if spec.scope == "contract" and len(empty) != len(scoped):
                continue
            for clause in empty:
                counter += 1
                rid = f"r{counter}"
                prep.requests.append(
                    FactRequest(request_id=rid, clause_id=clause.id, kind=spec.kind, hint=spec.hint)
                )
                prep.pending[rid] = (rule.id, name)
    return prep


def _check_answer(
    request: FactRequest, clause: Clause | None, answer: FactAnswer
) -> tuple[Fact, None] | tuple[None, str]:
    """Kiểm một câu trả lời; trả `(fact, None)` nếu đạt, `(None, mã_lý_do)` nếu loại."""
    if not answer.found:
        return None, "not_found"
    if clause is None or not answer.quote:
        return None, "quote_not_found"
    loc = locate_verbatim(clause.text, answer.quote)
    if loc is None:
        return None, "quote_not_found"
    start, end = loc
    kind = request.kind
    if kind not in _LLM_KINDS or answer.value is None:
        return None, "value_mismatch"
    # Đọc số trên cả điều khoản rồi lọc theo đoạn trích, để quote cắt giữa con số ("5%" trong
    # "15%") không bị đọc thành số khác.
    numbers = find_numbers(clause.text)
    if any(n.start < start < n.end or n.start < end < n.end for n in numbers):
        return None, "value_mismatch"
    spans: list[NumberSpan] = [
        n
        for n in numbers
        if n.kind == kind and n.value == answer.value and n.start >= start and n.end <= end
    ]
    if not spans:
        return None, "value_mismatch"
    span = spans[0]
    per_claim = answer.per if kind == "percent" else None
    if per_claim not in (None, "total"):
        # Từ chỉ kỳ phải nằm trong chính đoạn trích (spec §7.3 bước 3).
        in_quote = find_numbers(clause.text[start:end])
        if not any(n.value == span.value and n.per == per_claim for n in in_quote):
            return None, "unit_missing"
    if kind == "percent":
        return (
            Fact(
                rule_id="",
                name="",
                kind="percent",
                clause_id=clause.id,
                start=start,
                end=end,
                extracted_by="llm",
                value=span.value,
                per=span.per or "total",
            ),
            None,
        )
    if kind == "money":
        if span.value != span.value.to_integral_value():
            return None, "value_mismatch"
        return (
            Fact(
                rule_id="",
                name="",
                kind="money",
                clause_id=clause.id,
                start=start,
                end=end,
                extracted_by="llm",
                amount=int(span.value),
            ),
            None,
        )
    return (
        Fact(
            rule_id="",
            name="",
            kind="duration",
            clause_id=clause.id,
            start=start,
            end=end,
            extracted_by="llm",
            value=span.value,
            unit=span.unit,
            working_days=span.working_days,
        ),
        None,
    )


def accept_llm_facts(prep: FactPrep, clauses: list[Clause], answers: list[FactAnswer]) -> FactSet:
    """Kiểm câu trả lời của LLM; trả dữ kiện của code cộng dữ kiện LLM đã được chấp nhận.

    Mỗi yêu cầu được chấp nhận tối đa một lần: câu trả lời thứ hai cho yêu cầu đã chấp nhận
    bị loại như `unknown_request`. Câu trả lời bị loại không làm mất lượt của yêu cầu.
    `prep` không bị sửa.
    """
    out = prep.facts.model_copy(deep=True)
    requests = {r.request_id: r for r in prep.requests}
    by_clause = {c.id: c for c in clauses}
    accepted: set[str] = set()
    for ans in answers:
        rid = ans.request_id
        request = requests.get(rid)
        if request is None or rid in accepted or rid not in prep.pending:
            _reject(out, rid, "unknown_request")
            continue
        fact, reason = _check_answer(request, by_clause.get(request.clause_id), ans)
        if fact is None:
            _reject(out, rid, reason or "value_mismatch")
            continue
        rule_id, name = prep.pending[rid]
        fact = fact.model_copy(update={"rule_id": rule_id, "name": name})
        out.items.setdefault(f"{rule_id}:{name}", []).append(fact)
        out.stats.llm_accepted += 1
        accepted.add(rid)
    return out


def _reject(out: FactSet, request_id: str, reason: str) -> None:
    out.rejections.append((request_id, reason))
    out.stats.llm_rejected += 1
