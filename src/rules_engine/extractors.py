"""Trích ứng viên dữ kiện theo `kind` (spec quy tắc §7.2; plan quy tắc Task 3).

Hàm thuần, không gọi LLM. Offset của `Fact` chỉ vào `clause.text`, vốn đã NFC
(CLAUDE.md §8); văn bản không NFC thì offset theo bản NFC của nó.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from src.domain.types import Clause
from src.rules_engine.models import Fact, FactSpec
from src.rules_engine.vn_numbers import NumberSpan, find_numbers, parse_digits, parse_words

__all__ = ["extract"]

_NEGATION_WINDOW = 45
_PAIR_GAP = 5
# Chữ số, rồi (tùy chọn) đơn vị tiền tệ nguyên từ, rồi "(".
_UNIT_PAREN_RE = re.compile(r"[ \t]*(?:(?:đồng|đ|vnđ|vnd)(?!\w))?[ \t]*\(", re.IGNORECASE)
_NEGATION_RE = re.compile(r"(?<!\w)(?:không|cấm|nghiêm\s+cấm)(?!\w)", re.IGNORECASE)
_DIGIT_NUM_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
_WORDS_PREFIX_RE = re.compile(r"^\s*bằng\s+chữ\s*:?", re.IGNORECASE)
_DOT_SLASH_RE = re.compile(r"\./\.")


def _lower(s: str) -> str:
    """`lower()` giữ nguyên độ dài, để offset của bản thường trùng bản gốc."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in s)


_BOUNDARY_RE = re.compile(r"[;\n]|[.!?](?=\s|$)")


def _near_ok(
    text: str, start: int, end: int, keyword_spans: list[tuple[int, int]], window: int
) -> bool:
    """Từ khóa tính cho con số khi cách nhau <= `window` ký tự (hai phía) và giữa hai bên
    không có ranh giới câu (`;`, xuống dòng, `.`/`!`/`?` trước khoảng trắng hoặc hết văn bản)."""
    for ks, ke in keyword_spans:
        if ke <= start:
            gap = (ke, start)
        elif end <= ks:
            gap = (end, ks)
        else:
            gap = (0, 0)
        if gap[1] - gap[0] <= window and _BOUNDARY_RE.search(text, *gap) is None:
            return True
    return False


def _keyword_spans(text: str, near: list[str]) -> list[tuple[int, int]]:
    low = _lower(text)
    spans: list[tuple[int, int]] = []
    for kw in near:
        k = _lower(unicodedata.normalize("NFC", kw))
        if not k:
            continue
        pos = low.find(k)
        while pos != -1:
            spans.append((pos, pos + len(k)))
            pos = low.find(k, pos + 1)
    return spans


def _numeric_facts(
    spec: FactSpec, text: str, clause_id: str, rule_id: str, name: str
) -> list[Fact]:
    spans: list[NumberSpan] = [s for s in find_numbers(text) if s.kind == spec.kind]
    if spec.near:
        kws = _keyword_spans(text, spec.near)
        spans = [s for s in spans if _near_ok(text, s.start, s.end, kws, spec.window)]
    out: list[Fact] = []
    for s in spans:
        if spec.kind == "percent":
            per = s.per or spec.default_per
            if per is None:
                continue
            out.append(
                Fact(
                    rule_id=rule_id,
                    name=name,
                    kind=spec.kind,
                    clause_id=clause_id,
                    start=s.start,
                    end=s.end,
                    extracted_by="code",
                    value=s.value,
                    per=per,
                )
            )
        elif spec.kind == "money":
            if s.value != s.value.to_integral_value():
                continue
            out.append(
                Fact(
                    rule_id=rule_id,
                    name=name,
                    kind=spec.kind,
                    clause_id=clause_id,
                    start=s.start,
                    end=s.end,
                    extracted_by="code",
                    amount=int(s.value),
                )
            )
        else:
            out.append(
                Fact(
                    rule_id=rule_id,
                    name=name,
                    kind=spec.kind,
                    clause_id=clause_id,
                    start=s.start,
                    end=s.end,
                    extracted_by="code",
                    value=s.value,
                    unit=s.unit,
                    working_days=s.working_days,
                )
            )
    return out


def _as_int(value: Decimal | None) -> int | None:
    if value is None or value != value.to_integral_value():
        return None
    return int(value)


def _pair_facts(text: str, clause_id: str, rule_id: str, name: str) -> list[Fact]:
    out: list[Fact] = []
    for m in _DIGIT_NUM_RE.finditer(text):
        digits = _as_int(parse_digits(m.group()))
        if digits is None:
            continue
        unit = _UNIT_PAREN_RE.match(text, m.end())
        if unit is not None:
            open_pos = unit.end() - 1
        else:
            open_pos = text.find("(", m.end(), m.end() + _PAIR_GAP + 1)
            if open_pos == -1 or "\n" in text[m.end() : open_pos]:
                continue
        close_pos = text.find(")", open_pos)
        if close_pos == -1 or "(" in text[open_pos + 1 : close_pos]:
            continue
        inner = _WORDS_PREFIX_RE.sub("", text[open_pos + 1 : close_pos])
        inner = _DOT_SLASH_RE.sub(" ", inner)
        words = _as_int(parse_words(inner))
        if words is None:
            continue
        out.append(
            Fact(
                rule_id=rule_id,
                name=name,
                kind="amount_pair",
                clause_id=clause_id,
                start=m.start(),
                end=close_pos + 1,
                extracted_by="code",
                digits=digits,
                words=words,
            )
        )
    return out


def _phrase_facts(spec: FactSpec, text: str, clause_id: str, rule_id: str, name: str) -> list[Fact]:
    seen: set[tuple[int, int]] = set()
    out: list[Fact] = []
    for phrase in spec.phrases:
        p = unicodedata.normalize("NFC", phrase).strip()
        if not p:
            continue
        pattern = r"(?<!\w)" + r"\s+".join(re.escape(w) for w in p.split()) + r"(?!\w)"
        for m in re.finditer(pattern, text, re.IGNORECASE):
            if (m.start(), m.end()) in seen:
                continue
            lo = max(0, m.start() - _NEGATION_WINDOW)
            if any(
                n.end() <= m.start() and _BOUNDARY_RE.search(text, n.end(), m.start()) is None
                for n in _NEGATION_RE.finditer(text, lo, m.start())
            ):
                continue
            seen.add((m.start(), m.end()))
            out.append(
                Fact(
                    rule_id=rule_id,
                    name=name,
                    kind="phrase",
                    clause_id=clause_id,
                    start=m.start(),
                    end=m.end(),
                    extracted_by="code",
                    matched=phrase,
                )
            )
    return out


def extract(spec: FactSpec, clause: Clause, *, rule_id: str, name: str) -> list[Fact]:
    """Ứng viên của một dữ kiện trong một điều khoản, theo vị trí.

    `near` rỗng thì mọi con số cùng loại; khác rỗng thì con số phải cách một lần xuất hiện
    của từ khóa (không phân biệt hoa thường, hai phía) không quá `window` ký tự.
    """
    text = unicodedata.normalize("NFC", clause.text)
    if spec.kind == "amount_pair":
        facts = _pair_facts(text, clause.id, rule_id, name)
    elif spec.kind == "phrase":
        facts = _phrase_facts(spec, text, clause.id, rule_id, name)
    else:
        facts = _numeric_facts(spec, text, clause.id, rule_id, name)
    facts.sort(key=lambda f: (f.start, f.end))
    return facts
