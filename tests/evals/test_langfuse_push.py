"""Test đẩy score lên Langfuse (plan eval Task 9 Step 1; FakeLangfuse, không mạng)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from src.evals.dataset import (
    ContractCase,
    Frame,
    Label,
    LegalRefLabel,
    Manifest,
    PartySpec,
)
from src.evals.judge import JudgeItem
from src.evals.langfuse_push import SCORE_NAMES, push_scores
from src.evals.match import MatchResult, PairResult
from src.evals.metrics import RunScore
from src.report.schema import Finding
from tests.fakes.langfuse import FakeLangfuse


def _label(label_id: str, category: str, group: str) -> Label:
    data: dict[str, Any] = {
        "id": label_id,
        "category": category,
        "group": group,
        "anchor": f"Neo {label_id}",
        "severity": "critical" if category == "illegal" else "medium",
        "rationale": "Kiểm thử.",
        "status": "reviewed",
    }
    if category == "illegal":
        data["legal_basis"] = [LegalRefLabel(law="01/2026/TEST", article="1")]
    else:
        data["disadvantaged"] = ["A"]
    return Label.model_validate(data)


def _case() -> ContractCase:
    return ContractCase(
        manifest=Manifest(
            id="tst-x",
            split="dev",
            kind="seeded",
            contract_type="mua_ban_hang_hoa",
            run_role="ben_mua",
            signed_date=None,
            upload_date=date(2026, 10, 1),
            frame=Frame(kind="llm_frame", ref="Khung kiểm thử"),
            parties=[
                PartySpec(key="A", role_code="ben_ban"),
                PartySpec(key="B", role_code="ben_mua"),
            ],
            labels=[_label("l-illegal", "illegal", "L1"), _label("l-unfav", "unfavorable", "B1")],
        ),
        dir=Path("."),
        text="Neo l-illegal. Neo l-unfav.",
        input_path=Path("contract.txt"),
    )


def _finding(finding_id: str, category: str, group: str) -> Finding:
    if category == "illegal":
        legal_basis: list[dict[str, str]] = [{"law": "01/2026/TEST", "article": "1", "label": ""}]
        disadvantaged: list[str] = []
        severity = "critical"
    else:
        legal_basis = []
        disadvantaged = ["party-a"]
        severity = "medium"
    return Finding.model_validate(
        {
            "id": finding_id,
            "category": category,
            "group": group,
            "severity": severity,
            "title": finding_id,
            "clause_id": "c1",
            "location": "Điều 1",
            "quote": "Neo kiểm thử",
            "legal_basis": legal_basis,
            "disadvantaged_parties": disadvantaged,
            "explanation": "Kiểm thử.",
            "suggestion": "Kiểm thử.",
            "confidence": "high",
            "source": "llm",
            "rule_id": None,
        }
    )


def _score(index: int) -> RunScore:
    registry = {
        "f-illegal": _finding("f-illegal", "illegal", "L1"),
        "f-unfav": _finding("f-unfav", "unfavorable", "B1"),
        "f-fp": _finding("f-fp", "illegal", "L2"),
    }
    pairs = [
        PairResult(
            label_id="l-illegal",
            finding_id="f-illegal",
            basis_ok=True,
            parties_ok=None,
            parties_missing=[],
            parties_extra=[],
            severity_ok=None,
            extra_basis=0,
        ),
        PairResult(
            label_id="l-unfav",
            finding_id="f-unfav",
            basis_ok=None,
            parties_ok=True,
            parties_missing=[],
            parties_extra=[],
            severity_ok=True,
            extra_basis=0,
        ),
    ]
    return RunScore(
        contract_id="tst-x",
        index=index,
        status="done",
        match=MatchResult(pairs=pairs, false_positives=["f-fp"]),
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
        finding_registry=registry,
    )


def _judge(index: int, explanation: int, suggestion: int) -> JudgeItem:
    return JudgeItem(
        eval_id="eval-1",
        contract_id="tst-x",
        run_index=index,
        label_id="l-illegal",
        finding_id="f-illegal",
        status="ok",
        explanation_score=explanation,
        suggestion_score=suggestion,
        model="model_b",
        cost_usd=0.1,
    )


def test_push_scores_sends_seven_per_run_with_runner_trace_id() -> None:
    fake = FakeLangfuse()
    scores = [_score(0), _score(1)]
    judge = [_judge(0, 2, 3)]

    errors = push_scores(fake, "eval-1", scores, judge, cases=[_case()])

    assert errors == 0
    calls = [call for call in fake.calls if call["method"] == "score"]
    assert len(calls) == 7 * len(scores)
    assert SCORE_NAMES == (
        "recall_illegal",
        "recall_unfavorable",
        "precision_illegal",
        "precision_unfavorable",
        "false_positives",
        "judge_explanation_mean",
        "judge_suggestion_mean",
    )
    values = {(call["trace_id"], call["name"]): call["value"] for call in calls}
    trace0 = "eval-eval-1-tst-x-0"
    trace1 = "eval-eval-1-tst-x-1"
    assert {name for trace, name in values if trace == trace0} == set(SCORE_NAMES)
    assert {name for trace, name in values if trace == trace1} == set(SCORE_NAMES)
    assert values[(trace0, "recall_illegal")] == 1.0
    assert values[(trace0, "recall_unfavorable")] == 1.0
    assert values[(trace0, "precision_illegal")] == 0.5
    assert values[(trace0, "precision_unfavorable")] == 1.0
    assert values[(trace0, "false_positives")] == 1.0
    assert values[(trace0, "judge_explanation_mean")] == 2.0
    assert values[(trace0, "judge_suggestion_mean")] == 3.0
    assert values[(trace1, "judge_explanation_mean")] == 0.0


def test_push_scores_failure_counts_errors_without_raising() -> None:
    fake = FakeLangfuse(fail=RuntimeError("mạng hỏng"))

    errors = push_scores(fake, "eval-1", [_score(0)], [], cases=[_case()])

    assert errors > 0
    assert errors == 7
