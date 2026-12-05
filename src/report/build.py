"""`build_report` (spec agent §13, README §3; plan agent Task 17).

Sắp xếp finding Sai luật theo thứ tự clause, rồi Bất lợi nhóm theo bên:
bên `is_user` trước, rồi theo thứ tự `metadata.parties`; trong nhóm `medium`
trước `low`, rồi thứ tự clause; finding có nhiều bên ở nhóm "cả hai bên" cuối.
`disclaimer` dòng cố định `DISCLAIMER`; `verified_on = metadata.signed_date`.
"""

from __future__ import annotations

import re

from src.domain.types import Assumption, Metadata
from src.report.schema import DISCLAIMER, Finding, Report

_CLAUSE_NUM_RE = re.compile(r"c(\d+)")

_SEVERITY_RANK = {"critical": 0, "medium": 1, "low": 2}

# nhóm "cả hai bên" (finding có nhiều bên) đứng cuối
_MULTI_PARTY_RANK = 1 << 30
_UNKNOWN_PARTY_RANK = 1 << 20


def _clause_sort_key(clause_id: str | None) -> tuple[int, int, str]:
    """Thứ tự clause: `c1`, `c2`, ... `cN` số tăng dần; id lạ sau; `None` cuối."""
    if clause_id is None:
        return (2, 0, "")
    match = _CLAUSE_NUM_RE.fullmatch(clause_id)
    if match:
        return (0, int(match.group(1)), clause_id)
    return (1, 0, clause_id)


def _party_group_rank(metadata: Metadata) -> dict[str, int]:
    """Thứ tự nhóm bên: bên `is_user` trước, rồi theo `metadata.parties`."""
    ordered = sorted(enumerate(metadata.parties), key=lambda item: (not item[1].is_user, item[0]))
    return {party.id: rank for rank, (_index, party) in enumerate(ordered)}


def _severity_rank(finding: Finding) -> int:
    return _SEVERITY_RANK.get(finding.severity, len(_SEVERITY_RANK))


def build_report(
    version: int,
    metadata: Metadata,
    assumptions: list[Assumption],
    findings: list[Finding],
    incomplete_reasons: list[str],
) -> Report:
    """Dựng `Report` đầy đủ một phiên bản (không phải phần chênh lệch)."""
    party_rank = _party_group_rank(metadata)

    illegal = [f for f in findings if f.category == "illegal"]
    illegal.sort(key=lambda f: _clause_sort_key(f.clause_id))

    def unfavorable_key(finding: Finding) -> tuple[int, int, tuple[int, int, str]]:
        parties = finding.disadvantaged_parties
        if len(parties) > 1:
            group_rank = _MULTI_PARTY_RANK
        else:
            group_rank = (
                party_rank.get(parties[0], _UNKNOWN_PARTY_RANK) if parties else _UNKNOWN_PARTY_RANK
            )
        return (group_rank, _severity_rank(finding), _clause_sort_key(finding.clause_id))

    unfavorable = [f for f in findings if f.category == "unfavorable"]
    unfavorable.sort(key=unfavorable_key)

    ordered = [*illegal, *unfavorable]
    reasons = list(incomplete_reasons)
    return Report(
        version=version,
        metadata=metadata,
        assumptions=list(assumptions),
        findings=ordered,
        incomplete=bool(reasons),
        incomplete_reasons=reasons,
        disclaimer=DISCLAIMER,
        verified_on=metadata.signed_date,
    )


__all__ = ["build_report"]
