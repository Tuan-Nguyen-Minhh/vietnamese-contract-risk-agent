"""Đẩy score từng lượt eval lên Langfuse (plan eval Task 9; spec eval 9.5).

Mỗi lượt gửi một bộ 7 score trên `trace_id = run_id`, với quy ước của runner
Task 7: `eval-<eval_id>-<contract_id>-<index>`. Lỗi đẩy chỉ đếm, không ném,
để `report` vẫn ghi file khi Langfuse hỏng (spec 9.5).
"""

from __future__ import annotations

from src.evals.dataset import ContractCase
from src.evals.judge import JudgeItem
from src.evals.metrics import RunScore
from src.llm.langfuse_client import LangfuseLike

SCORE_NAMES = (
    "recall_illegal",
    "recall_unfavorable",
    "precision_illegal",
    "precision_unfavorable",
    "false_positives",
    "judge_explanation_mean",
    "judge_suggestion_mean",
)

_CATEGORIES = ("illegal", "unfavorable")


def _category_values(score: RunScore, case: ContractCase | None) -> dict[str, float]:
    label_category: dict[str, str] = {}
    totals: dict[str, int] = {category: 0 for category in _CATEGORIES}
    if case is not None:
        for label in case.manifest.scored_labels:
            label_category[label.id] = label.category
            totals[label.category] = totals.get(label.category, 0) + 1

    values: dict[str, float] = {}
    for category in _CATEGORIES:
        tp = 0
        for pair in score.match.pairs:
            label_cat = label_category.get(pair.label_id)
            if label_cat is None:
                finding = score.finding_registry.get(pair.finding_id)
                label_cat = finding.category if finding is not None else None
            if label_cat == category:
                tp += 1
        fp = sum(
            1
            for finding_id in score.match.false_positives
            if (finding := score.finding_registry.get(finding_id)) is not None
            and finding.category == category
        )
        values[f"precision_{category}"] = tp / (tp + fp) if tp + fp > 0 else 0.0
        # Thiếu `cases` (labels) thì không suy được mẫu số recall: gửi 0.0 thay vì đoán.
        total = totals.get(category, 0)
        values[f"recall_{category}"] = tp / total if case is not None and total > 0 else 0.0
    return values


def push_scores(
    client: LangfuseLike,
    eval_id: str,
    scores: list[RunScore],
    judge: list[JudgeItem],
    cases: list[ContractCase] | None = None,
) -> int:
    """Đẩy 7 score cho mỗi lượt; trả số lần đẩy lỗi, không bao giờ ném vì lỗi client."""
    cases_by_id = {case.manifest.id: case for case in cases or []}
    errors = 0
    for score in scores:
        trace_id = f"eval-{eval_id}-{score.contract_id}-{score.index}"
        run_judge = [
            item
            for item in judge
            if item.contract_id == score.contract_id
            and item.run_index == score.index
            and item.status == "ok"
            and item.explanation_score is not None
            and item.suggestion_score is not None
        ]
        explanation_mean = (
            sum(item.explanation_score or 0 for item in run_judge) / len(run_judge)
            if run_judge
            else 0.0
        )
        suggestion_mean = (
            sum(item.suggestion_score or 0 for item in run_judge) / len(run_judge)
            if run_judge
            else 0.0
        )
        category_values = _category_values(score, cases_by_id.get(score.contract_id))
        values = {
            "recall_illegal": category_values["recall_illegal"],
            "recall_unfavorable": category_values["recall_unfavorable"],
            "precision_illegal": category_values["precision_illegal"],
            "precision_unfavorable": category_values["precision_unfavorable"],
            "false_positives": float(len(score.match.false_positives)),
            "judge_explanation_mean": explanation_mean,
            "judge_suggestion_mean": suggestion_mean,
        }
        for name in SCORE_NAMES:
            try:
                client.score(trace_id=trace_id, name=name, value=float(values[name]))
            except Exception:
                errors += 1
    return errors


__all__ = ["SCORE_NAMES", "push_scores"]
