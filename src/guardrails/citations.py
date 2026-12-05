"""Guardrail đầu ra B5 `check_findings` (spec agent §7.5, §16; plan agent Task 17).

Hàm thuần, không gọi LLM, không I/O. Với từng finding chạy đúng 6 kiểm tra theo
thứ tự (spec §7.5); kiểm tra trước không đạt thì bỏ các kiểm tra sau cho finding
đó. `check`: `schema`, `quote`, `legal_basis`, `parties`, `duplicate`,
`overlap_illegal` (`keep` → `check="ok"`). `reason` câu tiếng Việt cố định, không
chứa nội dung hợp đồng. Hạ cấp `downgrade` (finding Sai luật -> Bất lợi) chỉ khi
`fallbacks` có id đó; không thì rút. Trùng lặp `(clause_id, category, group)`:
giữ bản `rule` > `checklist` > `llm`.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ValidationError

from src.agent.context import Fallback
from src.domain.types import Clause
from src.guardrails.text import contains_verbatim, normalize_for_match
from src.report.schema import Finding
from src.retrieval.store import Article, normalize_article, normalize_law

DecisionAction = Literal["keep", "retract", "downgrade"]

# Mã kiểm tra (spec §7.5)
CHECK_SCHEMA = "schema"
CHECK_QUOTE = "quote"
CHECK_LEGAL_BASIS = "legal_basis"
CHECK_PARTIES = "parties"
CHECK_DUPLICATE = "duplicate"
CHECK_OVERLAP_ILLEGAL = "overlap_illegal"
CHECK_OK = "ok"

# `reason` câu tiếng Việt cố định; không chứa nội dung hợp đồng
REASON_SCHEMA = "Finding không hợp lệ"
REASON_QUOTE = "Trích dẫn không khớp nguyên văn hợp đồng"
REASON_LEGAL_BASIS = "Không tìm được căn cứ còn hiệu lực"
REASON_PARTIES = "Bên chịu thiệt không có trong hợp đồng"
REASON_DUPLICATE = "Trùng với một mục khác"
REASON_OVERLAP_ILLEGAL = "Đã nêu trong phần Sai luật"

# Độ tin cậy nguồn khi trùng lặp: rule > checklist > llm (spec §7.5)
_SOURCE_RANK = {"rule": 0, "checklist": 1, "llm": 2}
_CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}


class Decision(BaseModel):
    """Kết quả kiểm tra một finding; `reason` tiếng Việt cố định, không chứa hợp đồng."""

    finding_id: str
    action: DecisionAction
    check: str
    reason: str


def _schema_ok(finding: Finding) -> bool:
    """Kiểm tra 1: schema `Finding` hợp lệ (kiểm lại từ dữ liệu đã dump)."""
    try:
        Finding.model_validate(finding.model_dump(mode="json"))
    except (ValidationError, ValueError, TypeError):
        return False
    return True


def _quote_ok(finding: Finding, clauses: dict[str, Clause]) -> bool:
    """Kiểm tra 2: `quote` khớp nguyên văn điều khoản `clause_id`; `quote=None` bỏ qua."""
    if finding.quote is None:
        return finding.source == "checklist"
    if finding.clause_id is None:
        return False
    clause = clauses.get(finding.clause_id)
    if clause is None:
        return False
    return contains_verbatim(clause.text, finding.quote)


def _legal_basis_ok(
    finding: Finding, signed_date: date, provenance: dict[tuple[str, str], Article]
) -> bool:
    """Kiểm tra 3: mọi `legal_basis` có trong `provenance` + còn hiệu lực tại `signed_date`."""
    if not finding.legal_basis:
        return False
    for ref in finding.legal_basis:
        key = (normalize_law(ref.law), normalize_article(ref.article))
        article = provenance.get(key)
        if article is None:
            return False
        if article.effective_from > signed_date:
            return False
        if article.effective_to is not None and signed_date > article.effective_to:
            return False
    return True


def _parties_ok(finding: Finding, party_ids: set[str]) -> bool:
    """Kiểm tra 4: `disadvantaged_parties` không rỗng + mọi id bên có thật."""
    if not finding.disadvantaged_parties:
        return False
    return all(party_id in party_ids for party_id in finding.disadvantaged_parties)


def _duplicate_key(finding: Finding) -> tuple[str | None, str, str]:
    return (finding.clause_id, finding.category, finding.group)


def _quote_key(finding: Finding) -> str:
    return normalize_for_match(finding.quote or "")


def check_findings(
    findings: list[Finding],
    *,
    clauses: dict[str, Clause],
    signed_date: date,
    provenance: dict[tuple[str, str], Article],
    party_ids: set[str],
    fallbacks: dict[str, Fallback],
) -> list[Decision]:
    """Chạy 6 kiểm tra theo thứ tự cho từng finding; trả `Decision` giữ nguyên thứ tự input."""
    decisions: dict[int, Decision] = {}
    # (vị trí input, finding) qua kiểm tra 1-4, chưa kiểm tra trùng
    survivors: list[tuple[int, Finding]] = []

    for index, finding in enumerate(findings):
        finding_id = finding.id
        # kiểm tra 1: schema
        if not _schema_ok(finding):
            decisions[index] = Decision(
                finding_id=finding_id, action="retract", check=CHECK_SCHEMA, reason=REASON_SCHEMA
            )
            continue
        # kiểm tra 2: quote nguyên văn
        if not _quote_ok(finding, clauses):
            decisions[index] = Decision(
                finding_id=finding_id, action="retract", check=CHECK_QUOTE, reason=REASON_QUOTE
            )
            continue
        # kiểm tra 3: căn cứ pháp lý (finding Sai luật)
        if finding.category == "illegal" and not _legal_basis_ok(finding, signed_date, provenance):
            action: DecisionAction = (
                "downgrade" if fallbacks.get(finding_id) is not None else "retract"
            )
            decisions[index] = Decision(
                finding_id=finding_id,
                action=action,
                check=CHECK_LEGAL_BASIS,
                reason=REASON_LEGAL_BASIS,
            )
            continue
        # kiểm tra 4: bên chịu thiệt (finding Bất lợi)
        if finding.category == "unfavorable" and not _parties_ok(finding, party_ids):
            decisions[index] = Decision(
                finding_id=finding_id, action="retract", check=CHECK_PARTIES, reason=REASON_PARTIES
            )
            continue
        survivors.append((index, finding))

    # kiểm tra 5: trùng lặp trên các finding đã qua kiểm tra 1-4
    removed: set[int] = set()
    groups: dict[tuple[str | None, str, str], list[tuple[int, Finding]]] = {}
    for index, finding in survivors:
        if finding.clause_id is None:
            continue  # finding không gắn điều khoản không tính trùng
        groups.setdefault(_duplicate_key(finding), []).append((index, finding))
    for members in groups.values():
        if len(members) < 2:
            continue
        ranked = sorted(
            members,
            key=lambda item: (
                _SOURCE_RANK.get(item[1].source, len(_SOURCE_RANK)),
                _CONFIDENCE_RANK.get(item[1].confidence, len(_CONFIDENCE_RANK)),
                item[0],
            ),
        )
        for index, finding in ranked[1:]:
            removed.add(index)
            decisions[index] = Decision(
                finding_id=finding.id,
                action="retract",
                check=CHECK_DUPLICATE,
                reason=REASON_DUPLICATE,
            )

    kept = [(index, finding) for index, finding in survivors if index not in removed]

    # kiểm tra 6: Bất lợi trùng quote finding Sai luật trên cùng điều khoản
    illegal_quotes: dict[str, set[str]] = {}
    for _index, finding in kept:
        if finding.category != "illegal":
            continue
        if finding.clause_id is None or finding.quote is None:
            continue
        illegal_quotes.setdefault(finding.clause_id, set()).add(_quote_key(finding))
    for index, finding in kept:
        if finding.category != "unfavorable":
            continue
        if finding.clause_id is None or finding.quote is None:
            continue
        if _quote_key(finding) in illegal_quotes.get(finding.clause_id, set()):
            decisions[index] = Decision(
                finding_id=finding.id,
                action="retract",
                check=CHECK_OVERLAP_ILLEGAL,
                reason=REASON_OVERLAP_ILLEGAL,
            )

    results: list[Decision] = []
    for index, finding in enumerate(findings):
        results.append(
            decisions.get(
                index,
                Decision(finding_id=finding.id, action="keep", check=CHECK_OK, reason=""),
            )
        )
    return results


__all__ = [
    "CHECK_DUPLICATE",
    "CHECK_LEGAL_BASIS",
    "CHECK_OK",
    "CHECK_OVERLAP_ILLEGAL",
    "CHECK_PARTIES",
    "CHECK_QUOTE",
    "CHECK_SCHEMA",
    "Decision",
    "DecisionAction",
    "REASON_DUPLICATE",
    "REASON_LEGAL_BASIS",
    "REASON_OVERLAP_ILLEGAL",
    "REASON_PARTIES",
    "REASON_QUOTE",
    "REASON_SCHEMA",
    "check_findings",
]
