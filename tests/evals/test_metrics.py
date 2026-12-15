"""Test chỉ số eval per-run + summarize."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from src.domain.types import Party
from src.evals.dataset import (
    ContractCase,
    Frame,
    Label,
    LegalRefLabel,
    Manifest,
    Negative,
    PartySpec,
)
from src.evals.match import MatchResult, PairResult
from src.evals.metrics import Agg, RunScore, _agg, score_run, summarize
from src.evals.runlog import RunLog, load_run
from src.guardrails.text import normalize_for_match
from src.report.schema import Finding

REPO_ROOT = Path(__file__).resolve().parents[2]


def parties() -> list[Party]:
    return [
        Party(id="party-a", name="A", role_code="ben_ban", is_user=False),
        Party(id="party-b", name="B", role_code="ben_mua", is_user=True),
    ]


def make_label(
    label_id: str,
    *,
    group: str = "L1",
    category: str = "illegal",
    anchor: str | None = "Điều khoản kiểm tra",
    status: str = "reviewed",
    **overrides: Any,
) -> Label:
    data: dict[str, Any] = {
        "id": label_id,
        "category": category,
        "group": group,
        "anchor": anchor,
        "severity": "critical" if category == "illegal" else "medium",
        "rationale": "Kiểm thử.",
        "status": status,
    }
    if category == "illegal":
        data["legal_basis"] = [LegalRefLabel(law="01/2026/TEST", article="1")]
    else:
        data["disadvantaged"] = ["A"]
    data.update(overrides)
    return Label.model_validate(data)


def make_case(
    contract_id: str,
    labels: list[Label] | None = None,
    *,
    kind: str = "seeded",
    contract_type: str = "mua_ban_hang_hoa",
    negatives: list[Negative] | None = None,
    expected_assumptions: list[Any] | None = None,
) -> ContractCase:
    return ContractCase(
        manifest=Manifest(
            id=contract_id,
            split="dev",
            kind=kind,  # type: ignore[arg-type]
            contract_type=contract_type,
            run_role="ben_mua",
            signed_date=None,
            upload_date=date(2026, 10, 1),
            frame=Frame(kind="llm_frame", ref="Khung kiểm thử"),
            parties=[
                PartySpec(key="A", role_code="ben_ban"),
                PartySpec(key="B", role_code="ben_mua"),
            ],
            labels=[] if labels is None else labels,
            negatives=[] if negatives is None else negatives,
            expected_assumptions=[] if expected_assumptions is None else expected_assumptions,
        ),
        dir=Path("."),
        text="Điều khoản kiểm tra.",
        input_path=Path("contract.txt"),
    )


def make_finding(
    finding_id: str,
    *,
    category: str = "illegal",
    group: str = "L1",
    clause_id: str | None = "c1",
    quote: str | None = "Điều khoản kiểm tra",
    disadvantaged_parties: list[str] | None = None,
    severity: str = "critical",
    source: str = "llm",
    rule_id: str | None = None,
    confidence: str = "high",
    anchor: str | None = None,
) -> Finding:
    quote = quote if anchor is None else anchor
    if category == "illegal":
        legal_basis = [{"law": "01/2026/TEST", "article": "1", "label": ""}]
        disadvantaged: list[str] = []
    else:
        legal_basis = []
        disadvantaged = ["party-a"] if disadvantaged_parties is None else disadvantaged_parties
    return Finding.model_validate(
        {
            "id": finding_id,
            "category": category,
            "group": group,
            "severity": severity,
            "title": finding_id,
            "clause_id": clause_id,
            "location": "Điều khoản",
            "quote": quote,
            "legal_basis": legal_basis,
            "disadvantaged_parties": disadvantaged,
            "explanation": "Kiểm thử.",
            "suggestion": "Kiểm thử.",
            "confidence": confidence,
            "source": source,
            "rule_id": rule_id,
        }
    )


def make_log(
    contract_id: str,
    index: int,
    *,
    findings_final: list[Finding] | None = None,
    findings_pre_b5: list[Finding] | None = None,
    findings_all: list[Finding] | None = None,
    status: str = "done",
    retracted: dict[str, str | None] | None = None,
    guardrail: list[dict[str, Any]] | None = None,
    llm_l1_drops: list[str] | None = None,
    assumptions: list[Any] | None = None,
    bm25_only: int = 0,
) -> RunLog:
    final = [] if findings_final is None else findings_final
    return RunLog(
        contract_id=contract_id,
        index=index,
        status=status,  # type: ignore[arg-type]
        error_code=None,
        findings_all=final if findings_all is None else findings_all,
        findings_pre_b5=final if findings_pre_b5 is None else findings_pre_b5,
        findings_final=final,
        retracted={} if retracted is None else retracted,
        parties=parties(),
        assumptions=[] if assumptions is None else assumptions,
        stats=None,
        guardrail=[] if guardrail is None else guardrail,
        llm_l1_drops=[] if llm_l1_drops is None else llm_l1_drops,
        bm25_only=bm25_only,
    )


def clauses_for(anchor: str = "Điều khoản kiểm tra") -> dict[str, str]:
    return {"c1": normalize_for_match(anchor)}


def run(
    case: ContractCase,
    index: int,
    findings: list[Finding],
    **kwargs: Any,
) -> RunScore:
    labels = case.manifest.scored_labels
    anchor = next((label.anchor for label in labels if label.anchor), "Điều khoản kiểm tra")
    clauses = kwargs.pop("clauses", clauses_for(anchor or ""))
    log = make_log(
        case.manifest.id,
        index,
        findings_final=findings,
        findings_all=findings,
        findings_pre_b5=findings,
        **kwargs,
    )
    return score_run(case, log, clauses)


def test_score_run_matches_pre_b5_final_guardrail_and_assumptions() -> None:
    from src.evals.dataset import ExpectedAssumption

    label = make_label("label-1")
    case = make_case("x", [label], expected_assumptions=[ExpectedAssumption(field="signed_date")])
    old = make_finding("old", anchor=label.anchor)
    assumptions = [
        {"id": "a", "field": "signed_date", "value": "x", "text": "x"},
        {"id": "b", "field": "user_party", "value": "x", "text": "x"},
        {"id": "c", "field": "user_party", "value": "x", "text": "x"},
    ]
    log = make_log(
        "x",
        0,
        findings_pre_b5=[old],
        findings_final=[],
        findings_all=[old],
        retracted={"old": None},
        guardrail=[
            {"check": "quote", "action": "retract"},
            {"check": "quote", "action": "retract"},
            {"check": "legal_basis", "action": "downgrade"},
            {"check": "ok", "action": "keep"},
        ],
        assumptions=assumptions,
    )

    score = score_run(case, log, clauses_for(label.anchor or ""))

    assert score.pre_b5.pairs
    assert score.match.pairs == []
    assert score.guardrail_counts == {
        "quote": {"retract": 2},
        "legal_basis": {"downgrade": 1},
        "ok": {"keep": 1},
    }
    assert score.assumptions_expected_hit == 1
    assert score.assumptions_unexpected == 2
    assert score.retract_wrong == 1


def test_retract_correct_wrong_downgrade_and_confidence_replacement() -> None:
    anchor = "Điều khoản kiểm tra"
    labels = [
        make_label("l1", group="L1", anchor=anchor),
        make_label("l2", group="L2", anchor=anchor),
        make_label("l3", group="L3", anchor=anchor),
        make_label(
            "unfav",
            group="B1",
            category="unfavorable",
            anchor=anchor,
            severity="low",
            disadvantaged=["A"],
        ),
    ]
    case = make_case("x", labels)
    old_downgrade = make_finding("old-downgrade", group="L1", anchor=anchor)
    new_downgrade = make_finding(
        "new-downgrade",
        category="unfavorable",
        group="B1",
        quote=anchor,
        disadvantaged_parties=["party-a"],
        severity="low",
    )
    old_retract_wrong = make_finding("old-retract-wrong", group="L2", anchor=anchor)
    old_retract_correct = make_finding(
        "old-retract-correct", group="L3", clause_id="missing", quote="x"
    )
    confidence_old = make_finding("confidence-old", group="L3", anchor=anchor)
    confidence_new = make_finding("confidence-new", group="L3", anchor=anchor, confidence="low")
    log = make_log(
        "x",
        0,
        findings_all=[
            old_downgrade,
            new_downgrade,
            old_retract_wrong,
            old_retract_correct,
            confidence_old,
            confidence_new,
        ],
        findings_final=[],
        retracted={
            "old-downgrade": "new-downgrade",
            "old-retract-wrong": None,
            "old-retract-correct": None,
            "confidence-old": "confidence-new",
        },
    )

    score = score_run(case, log, clauses_for(anchor))

    assert score.downgrade_total == 1
    assert score.downgrade_correct == 1
    assert score.retract_wrong == 1
    assert score.retract_correct == 1


def test_missing_replacement_does_not_count() -> None:
    label = make_label("l1")
    case = make_case("x", [label])
    old = make_finding("old", anchor=label.anchor)
    log = make_log("x", 0, findings_all=[old], findings_final=[], retracted={"old": "missing"})
    score = score_run(case, log, clauses_for(label.anchor or ""))
    assert score.retract_correct == 0
    assert score.retract_wrong == 0
    assert score.downgrade_total == 0


def test_l1_drops_on_labels_and_checklist_skipped() -> None:
    anchor = "Điều khoản kiểm tra"
    l1 = make_label("l1-drop", anchor=anchor)
    checklist = make_label(
        "checklist-drop",
        category="unfavorable",
        group="B2",
        anchor=None,
        checklist_topic="bao_hanh",
    )
    case = make_case("x", [l1, checklist])
    clauses = {"c1": normalize_for_match(anchor), "c2": "khác"}
    log = make_log("x", 0, findings_final=[], llm_l1_drops=["c1"])
    score = score_run(case, log, clauses)
    assert score.l1_drops_on_labels == ["l1-drop"]


def test_summarize_two_contracts_two_runs_per_group_recall_mean_075() -> None:
    anchor_a = "Điều khoản A"
    anchor_b = "Điều khoản B"
    case1 = make_case("case-a", [make_label("a-l1", anchor=anchor_a)])
    case2 = make_case("case-b", [make_label("b-l1", anchor=anchor_b)])

    correct_a1 = make_finding("a-f1", anchor=anchor_a)
    correct_a2 = make_finding("a-f2", anchor=anchor_a)
    correct_b = make_finding("b-f1", anchor=anchor_b)
    fp = make_finding("b-fp", clause_id="c2", quote="x")
    scores = [
        run(case1, 0, [correct_a1], clauses=clauses_for(anchor_a)),
        run(case1, 1, [correct_a2], clauses=clauses_for(anchor_a)),
        run(case2, 0, [correct_b], clauses=clauses_for(anchor_b)),
        run(case2, 1, [fp], clauses={"c1": normalize_for_match(anchor_b), "c2": "x"}),
    ]

    assert scores[-1].match.false_positives == ["b-fp"]
    summary = summarize("test", {}, [case1, case2], scores, set())
    assert summary.per_group["L1"].recall.mean == 0.75
    assert summary.per_group["L1"].n_labels == 2


def test_illegal_precision_min_half() -> None:
    label = make_label("l1")
    case = make_case("x", [label])
    anchor = label.anchor or ""
    clauses = clauses_for(anchor)
    correct_a = make_finding("ok-a", anchor=anchor)
    correct_b = make_finding("ok-b", anchor=anchor)
    fp = make_finding("fp-b", clause_id="missing", quote="x")

    scores = [
        score_run(
            case, make_log("x", 0, findings_final=[correct_a], findings_all=[correct_a]), clauses
        ),
        score_run(
            case,
            make_log("x", 1, findings_final=[correct_b, fp], findings_all=[correct_b, fp]),
            clauses,
        ),
    ]
    summary = summarize("test", {}, [case], scores, set())
    assert summary.illegal_precision.min == 0.5
    assert summary.illegal_precision.max == 1


def test_stability_all_some_none_two_contracts_two_runs() -> None:
    case1 = make_case("case-a", [make_label("a-all"), make_label("a-none", group="L2")])
    case2 = make_case("case-b", [make_label("b-all"), make_label("b-some", group="L2")])

    def score(case: ContractCase, index: int, matched_label_ids: set[str]) -> RunScore:
        pairs = [
            PairResult(
                label_id=label_id,
                finding_id=f"{label_id}-finding",
                basis_ok=True,
                parties_ok=None,
                parties_missing=[],
                parties_extra=[],
                severity_ok=None,
                extra_basis=0,
            )
            for label_id in sorted(matched_label_ids)
        ]
        return RunScore(
            contract_id=case.manifest.id,
            index=index,
            status="done",
            match=MatchResult(pairs=pairs),
            pre_b5=MatchResult(),
            assumptions_expected_hit=0,
            assumptions_unexpected=0,
            guardrail_counts={},
            retract_correct=0,
            retract_wrong=0,
            downgrade_correct=0,
            downgrade_total=0,
            l1_drops_on_labels=[],
            stats=None,
        )

    scores = [
        score(case1, 0, {"a-all"}),
        score(case1, 1, {"a-all"}),
        score(case2, 0, {"b-all", "b-some"}),
        score(case2, 1, {"b-all"}),
    ]
    summary = summarize("test", {}, [case1, case2], scores, set())
    assert summary.stability == {"all": 2, "some": 1, "none": 1}


def test_error_run_still_scores_emitted_findings_and_ops_error_rate(tmp_path: Path) -> None:
    label = make_label("l1")
    case = make_case("x", [label])
    anchor = label.anchor or ""
    finding = make_finding("emitted", anchor=anchor)
    extra = make_finding("extra", clause_id="missing", quote="x")
    events = [
        _event("run_started", 1, {}),
        _event("finding", 2, finding.model_dump(mode="json")),
        _event("finding", 3, extra.model_dump(mode="json")),
        _event("error", 4, {"code": "llm_unavailable", "message": "x", "retryable": True}),
    ]
    _write_events(tmp_path, events)
    log = load_run(tmp_path, contract_id="x", index=0)
    score = score_run(case, log, clauses_for(anchor))  # không ném
    assert score.status == "error"
    assert score.match.pairs
    assert score.match.false_positives

    summary = summarize("test", {}, [case], [score], set())
    assert summary.ops["error_rate"].mean == 1.0
    assert summary.ops["error_rate"].min == 1.0
    assert summary.ops["error_rate"].max == 1.0
    assert summary.ops["incomplete_rate"].mean == 0.0


def test_unfinished_recall_zero_and_not_throw(tmp_path: Path) -> None:
    case = make_case("x", [make_label("l1"), make_label("l2", group="L2")])
    _write_events(tmp_path, [_event("run_started", 1, {})])
    log = load_run(tmp_path, contract_id="x", index=0)
    score = score_run(case, log, {})  # không ném
    assert score.status == "unfinished"
    assert score.match.pairs == []
    assert len(score.match.unmatched_labels) == 2
    assert len(score.match.pairs) / len(case.manifest.scored_labels) == 0

    summary = summarize("test", {}, [case], [score], set())
    assert summary.macro_recall.mean == 0
    assert summary.recall_by_category["illegal"].mean == 0
    assert summary.pre_b5["recall"].mean == 0
    assert summary.post_b5["recall"].mean == 0


def test_zero_denominators_and_agg_skips_none() -> None:
    empty_case = make_case("x", [])
    score = score_run(empty_case, make_log("x", 0), {})
    summary = summarize("test", {}, [empty_case], [score], set())

    assert summary.illegal_precision == Agg(mean=None, min=None, max=None)
    assert summary.macro_recall.mean is None
    assert summary.negatives_hit_rate.mean is None
    assert summary.group_mismatch_rate.mean is None
    assert summary.pre_b5["recall"].mean is None
    assert _agg([1.0, None, 3.0]) == Agg(mean=2.0, min=1.0, max=3.0)
    assert _agg([None, None]) == Agg(mean=None, min=None, max=None)
    assert _agg([]) == Agg(mean=None, min=None, max=None)


def test_clean_fp_per_contract() -> None:
    case = make_case("clean-1", kind="clean")
    score0 = score_run(case, make_log(case.manifest.id, 0, findings_final=[]), {})
    score1 = score_run(case, make_log(case.manifest.id, 1, findings_final=[]), {})
    summary = summarize("test", {}, [case], [score0, score1], set())
    assert summary.clean_fp_per_contract[case.manifest.id].mean == 0


def test_demo_samples_ops_citations_contract_type_and_config() -> None:
    label = make_label("l1")
    case = make_case("demo", [label], contract_type="dich_vu")
    finding = make_finding("f1", anchor=label.anchor)
    log = make_log(
        case.manifest.id,
        0,
        findings_final=[finding],
        findings_all=[finding],
        findings_pre_b5=[finding],
        guardrail=[
            {"check": "quote", "action": "retract"},
            {"check": "legal_basis", "action": "retract"},
            {"check": "legal_basis", "action": "keep"},
            {"check": "ok", "action": "keep"},
        ],
        bm25_only=2,
    )
    score = score_run(case, log, clauses_for(label.anchor or ""))
    summary = summarize("test", {"x": 1}, [case], [score], {"demo"})

    assert summary.config == {"x": 1}
    assert summary.contracts == [case.manifest.id]
    assert summary.demo_samples[case.manifest.id].mean == 1
    assert summary.recall_by_contract_type[case.manifest.contract_type].mean == 1
    assert summary.recall_by_source["llm"].mean == 1
    assert summary.ops["bm25_only"].mean == 2
    assert summary.ops["duration_ms"].mean is None
    assert summary.ops["llm_calls"].mean is None
    assert summary.ops["tokens_in"].mean is None
    assert summary.ops["tokens_out"].mean is None
    assert summary.citations["quote_retract_rate"].mean == 1
    assert summary.citations["basis_fail_rate"].mean == 1
    assert summary.judge is None
    assert summary.retrieval is None


def test_ops_stats_from_run_finished_fixture() -> None:
    label = make_label("l1")
    case = make_case("tst-01", [label])
    log = load_run(
        REPO_ROOT / "tests" / "fixtures" / "evals" / "runs" / "run-1",
        contract_id="tst-01",
        index=0,
    )
    score = score_run(case, log, clauses_for(label.anchor or ""))
    assert score.stats is not None
    summary = summarize("test", {}, [case], [score], set())
    assert summary.ops["duration_ms"].mean == 1234
    assert summary.ops["llm_calls"].mean == 3
    assert summary.ops["tokens_in"].mean == 100
    assert summary.ops["tokens_out"].mean == 50


def _event(name: str, seq: int, data: dict[str, Any]) -> dict[str, Any]:
    return {"event": name, "run_id": "test", "seq": seq, "data": data}


def _write_events(dir: Path, events: list[dict[str, Any]]) -> None:
    dir.mkdir(parents=True, exist_ok=True)
    with (dir / "events.jsonl").open("w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
