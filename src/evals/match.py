"""Khớp finding–nhãn eval theo `MatchResult`, không đoán khi vị trí/người không rõ."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel, Field

from src.domain.types import Party
from src.evals.dataset import Acceptable, ContractCase, Label, PartySpec
from src.guardrails.text import normalize_for_match
from src.report.schema import Finding
from src.retrieval.store import normalize_article, normalize_law

MatchKind = Literal["matched", "group_mismatch", "acceptable", "false_positive"]

MIN_COMMON_SUBSTRING = 12
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}


class PairResult(BaseModel):
    label_id: str
    finding_id: str
    basis_ok: bool | None
    parties_ok: bool | None
    parties_missing: list[str]
    parties_extra: list[str]
    severity_ok: bool | None
    extra_basis: int


class MatchResult(BaseModel):
    pairs: list[PairResult] = Field(default_factory=list)
    unmatched_labels: list[str] = Field(default_factory=list)
    group_mismatch: list[tuple[str, str]] = Field(default_factory=list)
    acceptable: list[str] = Field(default_factory=list)
    false_positives: list[str] = Field(default_factory=list)
    negatives_hit: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class _Candidate:
    rank: int
    confidence_order: int
    label_index: int
    finding_index: int
    label: Label
    finding: Finding


def _normalized_name(name: str | None) -> str:
    return normalize_for_match(name or "").casefold()


def party_map(case: ContractCase, parties: list[Party]) -> dict[str, str]:
    """`PartySpec.key -> Party.id`, chỉ trả key khi ghép không mơ hồ.

    Luôn thử `role_code`. Nếu nhiều bên cùng `role_code` ở một hoặc hai phía,
    hoặc chỉ nhiều `PartySpec` ở phía khái niệm hoặc `Party` ở phía thực tế,
    chọn ứng viên khi cả hai phía có đúng một `name` sau `normalize_for_match`
    + `casefold`. Không ghép theo thứ tự, không đoán khi tên trùng/thiếu,
    không chọn một id khi có nhiều ứng viên.
    """
    case_parties = case.manifest.parties
    role_specs: dict[str, list[PartySpec]] = {}
    role_parties: dict[str, list[Party]] = {}
    for spec in case_parties:
        role_specs.setdefault(spec.role_code, []).append(spec)
    for party in parties:
        role_parties.setdefault(party.role_code, []).append(party)

    result: dict[str, str] = {}
    for spec in case_parties:
        same_role_specs = role_specs.get(spec.role_code, [])
        same_role_parties = role_parties.get(spec.role_code, [])

        if len(same_role_specs) == 1 and len(same_role_parties) == 1:
            result[spec.key] = same_role_parties[0].id
            continue

        name = _normalized_name(spec.name)
        if not name:
            continue
        matching_specs = [item for item in same_role_specs if _normalized_name(item.name) == name]
        matching_parties = [
            item for item in same_role_parties if _normalized_name(item.name) == name
        ]
        if len(matching_specs) == 1 and len(matching_parties) == 1:
            result[spec.key] = matching_parties[0].id

    return result


def _anchor_loc_ok(anchor: str, finding: Finding, clauses: dict[str, str]) -> bool:
    normalized_anchor = normalize_for_match(anchor)
    if not normalized_anchor:
        return False

    clause_id = finding.clause_id
    in_clause = clause_id is not None and normalized_anchor in clauses.get(clause_id, "")
    if in_clause:
        return True

    normalized_quote = normalize_for_match(finding.quote or "")
    if not normalized_quote:
        return False
    longest = SequenceMatcher(
        None, normalized_quote, normalized_anchor, autojunk=False
    ).find_longest_match(
        0,
        len(normalized_quote),
        0,
        len(normalized_anchor),
    )
    return longest.size >= MIN_COMMON_SUBSTRING


def _loc_ok(label: Label, finding: Finding, clauses: dict[str, str]) -> bool:
    if label.anchor is not None:
        return _anchor_loc_ok(label.anchor, finding, clauses)
    topic = label.checklist_topic
    if topic is None:
        return False
    return finding.source == "checklist" and finding.rule_id == f"checklist:{topic}"


def _matches_acceptable(item: Acceptable, finding: Finding, clauses: dict[str, str]) -> bool:
    return (
        _anchor_loc_ok(item.anchor, finding, clauses)
        and finding.category == item.category
        and finding.group == item.group
    )


def _norm_basis(law: str, article: str) -> tuple[str, str]:
    return normalize_law(law), normalize_article(article)


def _pair_result(label: Label, finding: Finding, key_to_id: dict[str, str]) -> PairResult:
    if label.category == "illegal":
        label_basis = {_norm_basis(basis.law, basis.article) for basis in label.legal_basis}
        finding_basis = {_norm_basis(basis.law, basis.article) for basis in finding.legal_basis}
        basis_ok = label_basis.issubset(finding_basis)
        extra_basis = len(finding_basis - label_basis)
        parties_ok = None
        parties_missing: list[str] = []
        parties_extra: list[str] = []
        severity_ok = None
    else:
        basis_ok = None
        extra_basis = 0
        disadvantaged = list(label.disadvantaged)
        if disadvantaged:
            expected = {key_to_id[key] for key in disadvantaged if key in key_to_id}
            unmapped = [key for key in disadvantaged if key not in key_to_id]
        else:
            expected = set(key_to_id.values())
            unmapped = []

        actual = set(finding.disadvantaged_parties)
        parties_missing = sorted((expected - actual) | set(unmapped))
        parties_extra = sorted(actual - expected)
        keys_mapped = all(key in key_to_id for key in disadvantaged)
        parties_ok = not parties_missing and not parties_extra and keys_mapped
        severity_ok = finding.severity == label.severity

    return PairResult(
        label_id=label.id,
        finding_id=finding.id,
        basis_ok=basis_ok,
        parties_ok=parties_ok,
        parties_missing=parties_missing,
        parties_extra=parties_extra,
        severity_ok=severity_ok,
        extra_basis=extra_basis,
    )


def match_findings(
    case: ContractCase,
    findings: list[Finding],
    parties: list[Party],
    clauses: dict[str, str],
) -> MatchResult:
    """Khớp finding với nhãn `reviewed`, đúng plan §7.1; chỉ đọc, không sửa finding."""
    manifest = case.manifest
    scored_entries = [
        (index, label) for index, label in enumerate(manifest.labels) if label.status == "reviewed"
    ]

    candidates: list[_Candidate] = []
    for label_index, label in scored_entries:
        for finding_index, finding in enumerate(findings):
            if label.category != finding.category:
                continue
            if not _loc_ok(label, finding, clauses):
                continue
            same_group = finding.group == label.group or finding.group in label.also_accept_groups
            rank = 0 if same_group else 1
            candidates.append(
                _Candidate(
                    rank=rank,
                    confidence_order=CONFIDENCE_ORDER[finding.confidence],
                    label_index=label_index,
                    finding_index=finding_index,
                    label=label,
                    finding=finding,
                )
            )

    candidates.sort(
        key=lambda candidate: (
            candidate.rank,
            candidate.confidence_order,
            candidate.label_index,
            candidate.finding_index,
        )
    )

    key_to_id = party_map(case, parties)
    pairs: list[PairResult] = []
    group_mismatch: list[tuple[str, str]] = []
    consumed_labels: set[int] = set()
    consumed_findings: set[int] = set()
    matched_labels: set[int] = set()

    for candidate in candidates:
        if candidate.label_index in consumed_labels or candidate.finding_index in consumed_findings:
            continue
        consumed_labels.add(candidate.label_index)
        consumed_findings.add(candidate.finding_index)
        if candidate.rank == 0:
            matched_labels.add(candidate.label_index)
            pairs.append(_pair_result(candidate.label, candidate.finding, key_to_id))
        else:
            group_mismatch.append((candidate.label.id, candidate.finding.id))

    acceptable: list[str] = []
    false_positives: list[str] = []
    for finding_index, finding in enumerate(findings):
        if finding_index in consumed_findings:
            continue
        if any(_matches_acceptable(item, finding, clauses) for item in manifest.acceptable):
            acceptable.append(finding.id)
        else:
            false_positives.append(finding.id)

    negatives_hit: list[str] = []
    for negative in manifest.negatives:
        # Nhận diện negative trên toàn bộ finding đầu vào, kể cả finding đã consumed.
        if any(
            finding.rule_id == negative.rule_id
            and _anchor_loc_ok(negative.anchor, finding, clauses)
            for finding in findings
        ):
            negatives_hit.append(negative.rule_id)

    unmatched_labels = [
        label.id
        for original_index, label in enumerate(manifest.labels)
        if label.status == "reviewed" and original_index not in matched_labels
    ]
    # `consumed_labels` khác `matched_labels`: rank1/group_mismatch không làm nhãn đã khớp.
    return MatchResult(
        pairs=pairs,
        unmatched_labels=unmatched_labels,
        group_mismatch=group_mismatch,
        acceptable=acceptable,
        false_positives=false_positives,
        negatives_hit=negatives_hit,
    )


__all__ = ["MatchKind", "MatchResult", "PairResult", "match_findings", "party_map"]
