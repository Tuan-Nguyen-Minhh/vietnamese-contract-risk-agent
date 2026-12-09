"""Chỉ số chấm dataset eval, khớp `MatchResult`, tổng hợp trung bình/min/max."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.agent.events import RunStats
from src.domain.types import Party
from src.evals.dataset import ContractCase, Label
from src.evals.match import MatchResult, match_findings
from src.evals.runlog import RunLog
from src.guardrails.text import normalize_for_match
from src.report.schema import Finding

ILLEGAL_GROUPS = ("L1", "L2", "L3", "L4", "L5")
UNFAVORABLE_GROUPS = ("B1", "B2", "B3", "B4", "B5")
GROUPS = ILLEGAL_GROUPS + UNFAVORABLE_GROUPS
CATEGORIES = ("illegal", "unfavorable")
SOURCES = ("rule", "checklist", "llm")

MatchStatus = Literal["done", "incomplete", "error", "unfinished"]


class RunScore(BaseModel):
    contract_id: str
    index: int
    status: MatchStatus
    match: MatchResult
    pre_b5: MatchResult
    assumptions_expected_hit: int
    assumptions_unexpected: int
    guardrail_counts: dict[str, dict[str, int]]
    retract_correct: int
    retract_wrong: int
    downgrade_correct: int
    downgrade_total: int
    l1_drops_on_labels: list[str]
    stats: RunStats | None

    # Các counter phụ trợ output Summary; mặc định cho test dựng RunScore tay.
    findings_all_count: int = 0
    illegal_findings_all_count: int = 0
    findings_final_count: int = 0
    bm25_only: int = 0
    finding_registry: dict[str, Finding] = Field(default_factory=dict)


class GroupStat(BaseModel):
    group: str
    n_labels: int
    tp: int
    fn: int
    fp: int
    recall: float | None
    precision: float | None


class Agg(BaseModel):
    mean: float | None
    min: float | None
    max: float | None


class GroupAgg(BaseModel):
    n_labels: int
    recall: Agg
    precision: Agg


class SummaryEntry(BaseModel):
    """Một mục của danh sách mục 10 báo cáo: chỉ `id` và vị trí, không nguyên văn."""

    id: str
    contract_id: str | None = None
    location: str | None = None


class Summary(BaseModel):
    eval_id: str
    config: dict[str, Any]
    contracts: list[str]
    per_group: dict[str, GroupAgg]
    illegal_precision: Agg
    recall_by_category: dict[str, Agg]
    precision_by_category: dict[str, Agg]
    macro_recall: Agg
    clean_fp_per_contract: dict[str, Agg]
    negatives_hit_rate: Agg
    group_mismatch_rate: Agg
    recall_by_source: dict[str, Agg]
    recall_by_contract_type: dict[str, Agg]
    stability: dict[str, int]
    pre_b5: dict[str, Agg]
    post_b5: dict[str, Agg]
    retract: dict[str, int]
    citations: dict[str, Agg]
    assumptions: dict[str, int]
    ops: dict[str, Agg]
    demo_samples: dict[str, Agg]
    judge: dict[str, Any] | None = None
    retrieval: dict[str, Any] | None = None
    # Danh sách mục 10 của báo cáo (spec eval 10.2); chỉ id + location, xem SummaryEntry.
    unmatched_labels: list[SummaryEntry] = Field(default_factory=list)
    false_positives: list[SummaryEntry] = Field(default_factory=list)


def _agg(values: Iterable[float | None]) -> Agg:
    """Mean/min/max qua `N`, bỏ `None`, rỗng -> `Agg(None,None,None)`."""
    present = [value for value in values if value is not None]
    if not present:
        return Agg(mean=None, min=None, max=None)
    return Agg(mean=sum(present) / len(present), min=min(present), max=max(present))


def _rate(numerator: int | float, denominator: int | float) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def _scored(case: ContractCase) -> list[Label]:
    return case.manifest.scored_labels


def _in_group(case: ContractCase, group: str) -> list[Label]:
    return [label for label in _scored(case) if label.group == group]


def _label_by_id(case: ContractCase) -> dict[str, Label]:
    return {label.id: label for label in _scored(case)}


def _match_one(
    case: ContractCase,
    finding: Finding,
    parties: list[Party],
    clauses: dict[str, str],
) -> MatchResult:
    return match_findings(case, [finding], parties, clauses)


def _match_source(score: RunScore, finding_id: str) -> Finding | None:
    return score.finding_registry.get(finding_id)


def _n_findings_final(score: RunScore) -> int:
    if score.findings_final_count:
        return score.findings_final_count
    return (
        len(score.match.pairs)
        + len(score.match.group_mismatch)
        + len(score.match.acceptable)
        + len(score.match.false_positives)
    )


def _check_action_counts(score: RunScore) -> Counter[tuple[str, str]]:
    counts: Counter[tuple[str, str]] = Counter()
    for check, actions in score.guardrail_counts.items():
        for action, count in actions.items():
            counts[(check, action)] += count
    return counts


def score_run(case: ContractCase, log: RunLog, clauses: dict[str, str]) -> RunScore:
    """Chấm một lượt; `error` / `unfinished` không ném, chấm finding đã phát."""
    scored_labels = _scored(case)
    match = match_findings(case, log.findings_final, log.parties, clauses)
    pre_b5 = match_findings(case, log.findings_pre_b5, log.parties, clauses)

    expected_fields = {item.field for item in case.manifest.expected_assumptions}
    actual_fields = [assumption.field for assumption in log.assumptions]
    assumptions_expected_hit = sum(1 for field in expected_fields if field in actual_fields)
    assumptions_unexpected = sum(1 for field in actual_fields if field not in expected_fields)

    guardrail_counts: dict[str, dict[str, int]] = {}
    for row in log.guardrail:
        check = row.get("check")
        action = row.get("action")
        if not isinstance(check, str) or not isinstance(action, str):
            continue
        by_action = guardrail_counts.setdefault(check, {})
        by_action[action] = by_action.get(action, 0) + 1

    finding_by_id: dict[str, Finding] = {}
    for finding in log.findings_all:
        finding_by_id.setdefault(finding.id, finding)

    retract_correct = 0
    retract_wrong = 0
    downgrade_correct = 0
    downgrade_total = 0
    for finding_id, replaced_by in log.retracted.items():
        old_finding = finding_by_id.get(finding_id)
        if old_finding is None:
            continue

        if replaced_by is None:
            if _match_one(case, old_finding, log.parties, clauses).pairs:
                retract_wrong += 1
            else:
                retract_correct += 1
            continue

        if replaced_by not in finding_by_id:
            continue
        new_finding = finding_by_id[replaced_by]
        if old_finding.category == new_finding.category:
            continue
        if old_finding.category == "illegal" and new_finding.category == "unfavorable":
            downgrade_total += 1
            if _match_one(case, new_finding, log.parties, clauses).pairs:
                downgrade_correct += 1
        # `unfavorable -> *`, `illegal -> illegal`, confidence/other replacement không tính.

    matched_label_ids = {pair.label_id for pair in match.pairs}
    l1_drops_on_labels: list[str] = []
    normalized_drop_clauses = [
        (clause_id, clauses.get(clause_id, "")) for clause_id in log.llm_l1_drops
    ]
    for label in scored_labels:
        if label.group != "L1" or label.id in matched_label_ids or label.anchor is None:
            continue  # checklist_topic không có anchor, bỏ qua.
        normalized_anchor = normalize_for_match(label.anchor)
        if not normalized_anchor:
            continue
        if any(
            normalized_anchor in clause_text
            for _clause_id, clause_text in normalized_drop_clauses
        ):
            l1_drops_on_labels.append(label.id)

    finding_registry = {finding.id: finding for finding in log.findings_final}
    return RunScore(
        contract_id=case.manifest.id,
        index=log.index,
        status=log.status,
        match=match,
        pre_b5=pre_b5,
        assumptions_expected_hit=assumptions_expected_hit,
        assumptions_unexpected=assumptions_unexpected,
        guardrail_counts=guardrail_counts,
        retract_correct=retract_correct,
        retract_wrong=retract_wrong,
        downgrade_correct=downgrade_correct,
        downgrade_total=downgrade_total,
        l1_drops_on_labels=l1_drops_on_labels,
        stats=log.stats,
        findings_all_count=len(log.findings_all),
        illegal_findings_all_count=sum(
            finding.category == "illegal" for finding in log.findings_all
        ),
        findings_final_count=len(log.findings_final),
        bm25_only=log.bm25_only,
        finding_registry=finding_registry,
    )


def _group_stat(case: ContractCase, score: RunScore, group: str, n_labels: int = 0) -> GroupStat:
    contract_labels = _in_group(case, group)
    label_by_id = _label_by_id(case)
    tp = sum(
        (label := label_by_id.get(pair.label_id)) is not None and label.group == group
        for pair in score.match.pairs
    )
    fn = len(contract_labels) - tp
    fp = sum(
        (finding := score.finding_registry.get(finding_id)) is not None and finding.group == group
        for finding_id in score.match.false_positives
    )
    return GroupStat(
        group=group,
        n_labels=n_labels,
        tp=tp,
        fn=fn,
        fp=fp,
        recall=_rate(tp, tp + fn) if contract_labels else None,
        precision=_rate(tp, tp + fp),
    )


def _macro_recall(case: ContractCase, score: RunScore) -> float | None:
    groups = sorted({label.group for label in _scored(case)})
    if not groups:
        return None
    recalls = [_group_stat(case, score, group).recall for group in groups]
    present = [value for value in recalls if value is not None]
    return sum(present) / len(present) if present else None


def _category_stats(
    case: ContractCase, score: RunScore, category: str
) -> tuple[float | None, float | None]:
    total = sum(label.category == category for label in _scored(case))
    label_by_id = _label_by_id(case)
    tp = sum(
        (label := label_by_id.get(pair.label_id)) is not None and label.category == category
        for pair in score.match.pairs
    )
    fp = sum(
        (finding := score.finding_registry.get(finding_id)) is not None
        and finding.category == category
        for finding_id in score.match.false_positives
    )
    return _rate(tp, total), _rate(tp, tp + fp)


def _recall(score: RunScore, case: ContractCase, match: MatchResult | None = None) -> float | None:
    total = len(_scored(case))
    if total == 0:
        return None
    chosen = score.match if match is None else match
    return len(chosen.pairs) / total


def _stat_values(scores: list[RunScore], name: str) -> list[float]:
    values: list[float] = []
    for score in scores:
        if score.stats is None:
            continue
        value = getattr(score.stats, name, None)
        if value is not None:
            values.append(float(value))
    return values


def summarize(
    eval_id: str,
    config: dict[str, Any],
    cases: list[ContractCase],
    scores: list[RunScore],
    demo_ids: set[str],
) -> Summary:
    """Tổng hợp per contract/run, `Agg` bỏ `None`; không micro trộn trước khi `Agg`.

    `per_group`: `n_labels` tổng scored labels toàn bộ cases. Mỗi run tính
    TP/FN/FP, recall trên run contract có label group, precision khi TP+FP>0;
    `mẫu số 0 -> None`. Các output khác implement passed formulas Task4:
    `illegal_precision`, `recall/precision_by_category`, macro, source, type,
    pre/post B5, stability `all/some/none`, clean FP, negatives, `group_mismatch`
    `len(group_mismatch)/len(findings_final)`, `findings_all`, retraction,
    guardrail `check/action`, assumptions, ops, demo. `judge`,`retrieval=None`.
    """
    case_by_id = {case.manifest.id: case for case in cases}
    scores_by_contract: dict[str, list[RunScore]] = {case.manifest.id: [] for case in cases}
    for score in scores:
        scores_by_contract.setdefault(score.contract_id, []).append(score)
    for contract_scores in scores_by_contract.values():
        contract_scores.sort(key=lambda item: item.index)

    per_group: dict[str, GroupAgg] = {}
    for group in GROUPS:
        if not any(_in_group(case, group) for case in cases):
            continue
        n_labels = sum(len(_in_group(case, group)) for case in cases)
        recalls: list[float | None] = []
        precisions: list[float | None] = []
        for case in cases:
            for score in scores_by_contract.get(case.manifest.id, []):
                stat = _group_stat(case, score, group)
                recalls.append(stat.recall)
                precisions.append(stat.precision)
        per_group[group] = GroupAgg(
            n_labels=n_labels, recall=_agg(recalls), precision=_agg(precisions)
        )

    illegal_precision_values: list[float | None] = []
    recall_by_category_values: dict[str, list[float | None]] = {
        category: [] for category in CATEGORIES
    }
    precision_by_category_values: dict[str, list[float | None]] = {
        category: [] for category in CATEGORIES
    }
    macro_recall_values: list[float | None] = []
    recall_by_source_values: dict[str, list[float | None]] = {source: [] for source in SOURCES}
    recall_by_contract_type_values: dict[str, list[float | None]] = {}
    pre_b5_values: list[float | None] = []
    post_b5_values: list[float | None] = []
    negatives_hit_values: list[float | None] = []
    group_mismatch_values: list[float | None] = []
    citations_quote_values: list[float | None] = []
    citations_basis_values: list[float | None] = []
    retract = {"correct": 0, "wrong": 0, "downgrade_correct": 0, "downgrade_total": 0}
    assumptions = {"expected_hit": 0, "unexpected": 0}

    for case in cases:
        contract_id = case.manifest.id
        case_scores = scores_by_contract.get(contract_id, [])
        total_scored = len(_scored(case))
        contract_type_values = recall_by_contract_type_values.setdefault(
            case.manifest.contract_type, []
        )

        for score in case_scores:
            tp_illegal = sum(
                (label := _label_by_id(case).get(pair.label_id)) is not None
                and label.category == "illegal"
                for pair in score.match.pairs
            )
            fp_illegal = sum(
                (finding := score.finding_registry.get(finding_id)) is not None
                and finding.category == "illegal"
                for finding_id in score.match.false_positives
            )
            illegal_precision_values.append(_rate(tp_illegal, tp_illegal + fp_illegal))

            for category in CATEGORIES:
                recall, precision = _category_stats(case, score, category)
                recall_by_category_values[category].append(recall)
                precision_by_category_values[category].append(precision)

            macro_recall_values.append(_macro_recall(case, score))
            pre_b5_values.append(_recall(score, case, score.pre_b5))
            post_b5_values.append(_recall(score, case, score.match))

            matched_source: Counter[str] = Counter()
            for pair in score.match.pairs:
                finding = _match_source(score, pair.finding_id)
                if finding is not None:
                    matched_source[finding.source] += 1
            for source in SOURCES:
                recall_by_source_values[source].append(
                    matched_source[source] / total_scored if total_scored else None
                )
            contract_type_values.append(_macro_recall(case, score))

            if case.manifest.negatives:
                negatives_hit_values.append(
                    len(score.match.negatives_hit) / len(case.manifest.negatives)
                )
            else:
                negatives_hit_values.append(None)

            n_findings_final = _n_findings_final(score)
            group_mismatch_values.append(
                len(score.match.group_mismatch) / n_findings_final if n_findings_final else None
            )

            retract["correct"] += score.retract_correct
            retract["wrong"] += score.retract_wrong
            retract["downgrade_correct"] += score.downgrade_correct
            retract["downgrade_total"] += score.downgrade_total

            check_action = _check_action_counts(score)
            findings_all_count = score.findings_all_count or _n_findings_final(score)
            citations_quote_values.append(
                _rate(check_action[("quote", "retract")], findings_all_count)
            )
            basis_fail = sum(
                count
                for (check, action), count in check_action.items()
                if check == "legal_basis" and action != "keep"
            )
            citations_basis_values.append(_rate(basis_fail, score.illegal_findings_all_count))

            assumptions["expected_hit"] += score.assumptions_expected_hit
            assumptions["unexpected"] += score.assumptions_unexpected

    stability = {"all": 0, "some": 0, "none": 0}
    for case in cases:
        case_scores = scores_by_contract.get(case.manifest.id, [])
        n_runs = len(case_scores)
        hit_counts: Counter[str] = Counter(
            pair.label_id for score in case_scores for pair in score.match.pairs
        )
        for label in _scored(case):
            count = hit_counts[label.id]
            if n_runs > 0 and count == n_runs:
                stability["all"] += 1
            elif count == 0:
                stability["none"] += 1
            else:
                stability["some"] += 1

    clean_fp_per_contract: dict[str, Agg] = {}
    for case in cases:
        if case.manifest.kind != "clean":
            continue
        clean_fp_per_contract[case.manifest.id] = _agg(
            float(len(score.match.false_positives))
            for score in scores_by_contract.get(case.manifest.id, [])
        )

    ops = {
        "duration_ms": _agg(_stat_values(scores, "duration_ms")),
        "llm_calls": _agg(_stat_values(scores, "llm_calls")),
        "tokens_in": _agg(_stat_values(scores, "tokens_in")),
        "tokens_out": _agg(_stat_values(scores, "tokens_out")),
        "incomplete_rate": _agg([1.0 if score.status == "incomplete" else 0.0 for score in scores]),
        "error_rate": _agg([1.0 if score.status == "error" else 0.0 for score in scores]),
        "bm25_only": _agg([float(score.bm25_only) for score in scores]),
    }

    demo_samples: dict[str, Agg] = {}
    for contract_id in sorted(demo_ids):
        demo_case = case_by_id.get(contract_id)
        if demo_case is None:
            continue
        demo_samples[contract_id] = _agg(
            _recall(score, demo_case, score.match)
            for score in scores_by_contract.get(contract_id, [])
        )

    return Summary(
        eval_id=eval_id,
        config=config,
        contracts=[case.manifest.id for case in cases],
        per_group=per_group,
        illegal_precision=_agg(illegal_precision_values),
        recall_by_category={key: _agg(values) for key, values in recall_by_category_values.items()},
        precision_by_category={
            key: _agg(values) for key, values in precision_by_category_values.items()
        },
        macro_recall=_agg(macro_recall_values),
        clean_fp_per_contract=clean_fp_per_contract,
        negatives_hit_rate=_agg(negatives_hit_values),
        group_mismatch_rate=_agg(group_mismatch_values),
        recall_by_source={key: _agg(values) for key, values in recall_by_source_values.items()},
        recall_by_contract_type={
            key: _agg(values) for key, values in recall_by_contract_type_values.items()
        },
        stability=stability,
        pre_b5={"recall": _agg(pre_b5_values)},
        post_b5={"recall": _agg(post_b5_values)},
        retract=retract,
        citations={
            "quote_retract_rate": _agg(citations_quote_values),
            "basis_fail_rate": _agg(citations_basis_values),
        },
        assumptions=assumptions,
        ops=ops,
        demo_samples=demo_samples,
        judge=None,
        retrieval=None,
    )


__all__ = [
    "Agg",
    "GroupAgg",
    "GroupStat",
    "MatchResult",
    "RunScore",
    "Summary",
    "SummaryEntry",
    "match_findings",
    "score_run",
    "summarize",
]
