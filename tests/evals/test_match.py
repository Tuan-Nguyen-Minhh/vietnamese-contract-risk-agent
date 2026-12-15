"""Test khớp finding–nhãn eval."""

from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from src.domain.types import LegalRef, Party
from src.evals.clauses import clause_table
from src.evals.dataset import (
    Acceptable,
    ContractCase,
    Label,
    Negative,
    PartySpec,
    load_dataset,
)
from src.evals.match import MatchResult, match_findings
from src.guardrails.text import normalize_for_match
from src.report.schema import Finding

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "evals" / "dataset"


def fixture_case() -> ContractCase:
    return next(case for case in load_dataset(FIXTURE) if case.manifest.id == "tst-01")


def test_clause_table_reads_segments_and_normalizes_fixture() -> None:
    table = clause_table(fixture_case())
    assert table
    assert all(value == normalize_for_match(value) for value in table.values())


def make_finding(**overrides: Any) -> Finding:
    data: dict[str, Any] = {
        "id": "finding-1",
        "category": "illegal",
        "group": "L1",
        "severity": "critical",
        "title": "Kiểm thử",
        "clause_id": None,
        "location": "Kiểm thử",
        "quote": "Điều khoản kiểm tra",
        "legal_basis": [LegalRef(law="01/2026/TEST", article="1", label="Điều giả")],
        "disadvantaged_parties": [],
        "explanation": "Kiểm thử.",
        "suggestion": "Kiểm thử.",
        "confidence": "high",
        "source": "llm",
        "rule_id": None,
    }
    data.update(overrides)
    return Finding.model_validate(data)


def base_parties() -> list[Party]:
    return [
        Party(id="party-a", name="Công ty Thử Nghiệm A", role_code="ben_ban", is_user=False),
        Party(id="party-b", name="Công ty Thử Nghiệm B", role_code="ben_mua", is_user=True),
    ]


def case_with(
    *,
    labels: list[Label] | None = None,
    acceptable: list[Acceptable] | None = None,
    negatives: list[Negative] | None = None,
    parties: list[PartySpec] | None = None,
) -> ContractCase:
    case = fixture_case()
    manifest = case.manifest.model_copy(
        update={
            "labels": case.manifest.labels if labels is None else labels,
            "acceptable": [] if acceptable is None else acceptable,
            "negatives": [] if negatives is None else negatives,
            "parties": case.manifest.parties if parties is None else parties,
        }
    )
    return case.model_copy(update={"manifest": manifest})


def label_with_id(group: str, label_id: str = "label-1") -> Label:
    original = next(label for label in fixture_case().manifest.labels if label.group == group)
    return original.model_copy(update={"id": label_id})


def clause_for_anchor(anchor: str, clauses: dict[str, str]) -> str:
    normalized_anchor = normalize_for_match(anchor)
    return next(
        clause_id
        for clause_id, clause_text in clauses.items()
        if normalized_anchor in clause_text
    )


def match_one(
    case: ContractCase, finding: Finding, clauses: dict[str, str] | None = None
) -> MatchResult:
    clauses = clause_table(case) if clauses is None else clauses
    return match_findings(case, [finding], base_parties(), clauses)


def test_correct_location_and_group_makes_one_pair_with_valid_basis() -> None:
    label = label_with_id("L1")
    assert label.anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    finding = make_finding(
        clause_id=clause_for_anchor(label.anchor, clauses),
        quote=label.anchor,
    )

    result = match_one(case, finding, clauses)

    assert len(result.pairs) == 1
    pair = result.pairs[0]
    assert pair.label_id == label.id
    assert pair.finding_id == finding.id
    assert pair.basis_ok is True
    assert pair.extra_basis == 0
    assert result.unmatched_labels == []
    assert result.false_positives == []


def test_different_group_allowed_by_also_accept_groups() -> None:
    label = label_with_id("L1").model_copy(update={"also_accept_groups": ["L2"]})
    assert label.anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    finding = make_finding(
        group="L2",
        clause_id=clause_for_anchor(label.anchor, clauses),
        quote=label.anchor,
    )

    result = match_one(case, finding, clauses)

    assert len(result.pairs) == 1
    assert result.pairs[0].label_id == label.id
    assert result.group_mismatch == []
    assert result.false_positives == []


def test_different_group_without_also_accept_is_group_mismatch_not_false_positive() -> None:
    label = label_with_id("L1")
    assert label.anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    finding = make_finding(
        group="L2",
        clause_id=clause_for_anchor(label.anchor, clauses),
        quote=label.anchor,
    )

    result = match_one(case, finding, clauses)

    assert result.pairs == []
    assert result.group_mismatch == [(label.id, finding.id)]
    assert result.unmatched_labels == [label.id]
    assert result.false_positives == []
    assert result.acceptable == []


def test_two_findings_for_one_label_choose_high_confidence_and_false_positive_rest() -> None:
    label = label_with_id("L1")
    assert label.anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    clause_id = clause_for_anchor(label.anchor, clauses)
    medium = make_finding(
        id="finding-medium", confidence="medium", clause_id=clause_id, quote=label.anchor
    )
    high = make_finding(
        id="finding-high", confidence="high", clause_id=clause_id, quote=label.anchor
    )

    result = match_findings(case, [medium, high], base_parties(), clauses)

    assert len(result.pairs) == 1
    assert result.pairs[0].finding_id == high.id
    assert result.false_positives == [medium.id]
    assert result.unmatched_labels == []


def test_unused_finding_matching_acceptable_is_acceptable() -> None:
    label = label_with_id("L1")
    anchor = label.anchor
    assert anchor is not None
    acceptable = Acceptable(anchor=anchor, category="illegal", group="L1")
    case = case_with(labels=[], acceptable=[acceptable])
    clauses = clause_table(case)
    finding = make_finding(clause_id=clause_for_anchor(anchor, clauses), quote=anchor)

    result = match_one(case, finding, clauses)

    assert result.pairs == []
    assert result.acceptable == [finding.id]
    assert result.false_positives == []


def test_checklist_topic_matches_checklist_finding() -> None:
    label = label_with_id("B2")
    assert label.checklist_topic == "bao_hanh"
    case = case_with(labels=[label])
    finding = make_finding(
        id="checklist-bao-hanh",
        category="unfavorable",
        group="B2",
        severity=label.severity,
        source="checklist",
        rule_id="checklist:bao_hanh",
        quote=None,
        legal_basis=[],
        disadvantaged_parties=[base_parties()[1].id],
        clause_id=None,
    )

    result = match_one(case, finding, {})

    assert len(result.pairs) == 1
    assert result.pairs[0].label_id == label.id
    assert result.false_positives == []


def test_checklist_match_fields_parties_and_severity() -> None:
    from src.evals.match import party_map

    label = label_with_id("B2")
    case = case_with(labels=[label])
    pmap = party_map(case, base_parties())
    disadvantaged_key = label.disadvantaged[0] if label.disadvantaged else next(iter(pmap))
    if disadvantaged_key in pmap:
        expected_party_ids = [pmap[disadvantaged_key]]
    else:
        expected_party_ids = [next(iter(pmap.values()))]
    finding = make_finding(
        id="checklist-bao-hanh",
        category="unfavorable",
        group="B2",
        severity=label.severity,
        source="checklist",
        rule_id="checklist:bao_hanh",
        quote=None,
        legal_basis=[],
        disadvantaged_parties=expected_party_ids,
    )

    result = match_one(case, finding, clause_table(case))

    assert len(result.pairs) == 1
    pair = result.pairs[0]
    assert pair.basis_ok is None
    assert pair.extra_basis == 0
    assert pair.parties_ok is True
    assert pair.parties_missing == []
    assert pair.parties_extra == []
    assert pair.severity_ok is True


def test_other_checklist_topic_is_false_positive_and_label_unmatched() -> None:
    label = label_with_id("B2")
    case = case_with(labels=[label])
    finding = make_finding(
        id="checklist-other",
        category="unfavorable",
        group="B2",
        severity=label.severity,
        source="checklist",
        rule_id="checklist:no_such_topic",
        quote=None,
        legal_basis=[],
        disadvantaged_parties=[base_parties()[0].id],
    )

    result = match_one(case, finding, clause_table(case))

    assert result.pairs == []
    assert result.false_positives == [finding.id]
    assert result.unmatched_labels == [label.id]


def test_anchor_in_other_clause_without_shared_quote_does_not_match() -> None:
    label = label_with_id("L1")
    anchor = label.anchor
    assert anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    containing_clause = clause_for_anchor(anchor, clauses)
    other_clause = next(clause_id for clause_id in clauses if clause_id != containing_clause)
    normalized_anchor = normalize_for_match(anchor)
    quote = "x"
    longest = SequenceMatcher(None, quote, normalized_anchor, autojunk=False).find_longest_match(
        0, len(quote), 0, len(normalized_anchor)
    )
    assert longest.size < 12
    assert normalized_anchor not in clauses[other_clause]
    finding = make_finding(clause_id=other_clause, quote=quote)

    result = match_one(case, finding, clauses)

    assert result.pairs == []
    assert result.group_mismatch == []
    assert result.false_positives == [finding.id]
    assert result.unmatched_labels == [label.id]


def test_anchor_split_across_clauses_matches_with_15_shared_quote_chars() -> None:
    anchor = "a" * 15 + "b" * 15
    quote = "a" * 15
    clauses = {"c1": "a" * 12, "c2": "a" * 3 + "b" * 15}
    precondition = SequenceMatcher(None, quote, anchor, autojunk=False).find_longest_match(
        0, len(quote), 0, len(anchor)
    )
    assert precondition.size == 15
    assert anchor not in clauses["c1"]

    label = make_label(
        id="split-anchor",
        category="illegal",
        group="L1",
        anchor=anchor,
        legal_basis=[{"law": "01/2026/TEST", "article": "1"}],
        severity="critical",
    )
    case = case_with(labels=[label])
    finding = make_finding(clause_id="c1", quote=quote)

    result = match_one(case, finding, clauses)

    assert len(result.pairs) == 1
    assert result.pairs[0].label_id == label.id


def make_label(**overrides: Any) -> Label:
    data: dict[str, Any] = {
        "id": "label-1",
        "category": "unfavorable",
        "group": "B1",
        "anchor": "Điều khoản kiểm tra",
        "severity": "medium",
        "rationale": "Kiểm thử.",
        "status": "reviewed",
    }
    data.update(overrides)
    return Label.model_validate(data)


def test_duplicate_role_code_matches_name_casefold_and_parties_ok() -> None:
    from src.evals.match import party_map

    anchor = "Điều khoản phí thuê hàng tháng."
    label = make_label(
        id="rent-b1",
        group="B1",
        anchor=anchor,
        disadvantaged=["thue-a"],
    )
    case_parties = [
        PartySpec(key="thue-a", role_code="ben_thue", name="Bên Thuê Một"),
        PartySpec(key="thue-b", role_code="ben_thue", name="Bên Thuê Hai"),
    ]
    case = case_with(labels=[label], parties=case_parties)
    actual_parties = [
        Party(id="party-rent-1", name="bên thuê một", role_code="ben_thue", is_user=True),
        Party(id="party-rent-2", name="BÊN THUÊ HAI", role_code="ben_thue", is_user=False),
    ]

    mapping = party_map(case, actual_parties)
    assert mapping == {"thue-a": "party-rent-1", "thue-b": "party-rent-2"}

    finding = make_finding(
        id="rent-finding",
        category="unfavorable",
        group="B1",
        severity="medium",
        clause_id="c1",
        quote=anchor,
        legal_basis=[],
        disadvantaged_parties=["party-rent-1"],
    )
    result = match_findings(case, [finding], actual_parties, {"c1": normalize_for_match(anchor)})

    assert len(result.pairs) == 1
    assert result.pairs[0].parties_ok is True
    assert result.pairs[0].parties_missing == []
    assert result.pairs[0].parties_extra == []


def test_ambiguous_duplicate_name_leaves_key_absent() -> None:
    from src.evals.match import party_map

    case_parties = [
        PartySpec(key="a", role_code="ben_thue", name="Bên Thuê"),
        PartySpec(key="b", role_code="ben_thue", name="bên   thuê"),
    ]
    case = case_with(labels=[], parties=case_parties)
    actual_parties = [
        Party(id="p1", name="BÊN THUÊ", role_code="ben_thue", is_user=True),
        Party(id="p2", name="Bên Thuê", role_code="ben_thue", is_user=False),
    ]

    mapping = party_map(case, actual_parties)

    assert mapping == {}


def test_negative_hit_rule_id_and_location_but_finding_still_false_positive() -> None:
    negative = Negative(anchor="Bên mua phải chịu phạt vi phạm 5%", rule_id="TEST-PENALTY")
    # Lấy anchor negative thật trong fixture tst-01 thay vì dùng anchor minh họa.
    original = fixture_case().manifest.negatives[0]
    negative = original
    case = case_with(labels=[], negatives=[negative])
    clauses = clause_table(case)
    finding = make_finding(
        id="negative-finding",
        category="unfavorable",
        group="B1",
        severity="low",
        source="rule",
        rule_id=negative.rule_id,
        clause_id=clause_for_anchor(negative.anchor, clauses),
        quote=negative.anchor,
        legal_basis=[],
        disadvantaged_parties=[base_parties()[0].id],
    )

    result = match_one(case, finding, clauses)

    assert result.negatives_hit == [negative.rule_id]
    assert result.pairs == []
    assert result.acceptable == []
    assert result.false_positives == [finding.id]


def test_draft_labels_are_ignored_and_finding_becomes_false_positive() -> None:
    reviewed = label_with_id("L1", label_id="reviewed-l1")
    assert reviewed.anchor is not None
    draft = reviewed.model_copy(update={"status": "draft"})
    case = case_with(labels=[draft])
    clauses = clause_table(case)
    finding = make_finding(
        clause_id=clause_for_anchor(reviewed.anchor, clauses),
        quote=reviewed.anchor,
    )

    result = match_one(case, finding, clauses)

    assert result.pairs == []
    assert result.unmatched_labels == []
    assert result.false_positives == [finding.id]


def test_basis_missing_and_extra_basis_are_reported() -> None:
    label = label_with_id("L1")
    assert label.anchor is not None
    case = case_with(labels=[label])
    clauses = clause_table(case)
    finding = make_finding(
        clause_id=clause_for_anchor(label.anchor, clauses),
        quote=label.anchor,
        legal_basis=[LegalRef(law="01/2026/TEST", article="1", label="")],
    )

    extra_finding = finding.model_copy(
        update={
            "legal_basis": [
                *finding.legal_basis,
                LegalRef(law="99/2026/TEST", article="1", label=""),
            ]
        }
    )
    extra = match_one(case, extra_finding, clauses)
    assert extra.pairs[0].basis_ok is True
    assert extra.pairs[0].extra_basis == 1

    missing_finding = finding.model_copy(
        update={"legal_basis": [LegalRef(law="01/2026/TEST", article="999", label="")]}
    )
    missing = match_one(case, missing_finding, clauses)
    assert len(missing.pairs) == 1
    assert missing.pairs[0].basis_ok is False
    assert missing.pairs[0].extra_basis == 1
