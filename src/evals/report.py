"""Báo cáo eval, baseline và đẩy điểm (plan eval Task 9; spec eval mục 10).

`score_eval` chấm lại mọi lượt trong `runs/<eval_id>/` và ghi `score.json`
từng lượt. `build_summary` gọi `summarize` của Task 4 rồi gắn giám khảo,
retrieval và danh sách mục 10 (chỉ `id` + vị trí, không nguyên văn hợp đồng).
`render_summary_md` dựng đủ 10 phần của spec 10.2 theo đúng thứ tự.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from src.domain.types import Clause
from src.evals.clauses import clause_table
from src.evals.dataset import DATASET_ROOT, ContractCase, Label, load_dataset
from src.evals.judge import JudgeItem
from src.evals.metrics import Agg, RunScore, Summary, SummaryEntry, score_run, summarize
from src.evals.runlog import load_run
from src.guardrails.text import normalize_for_match
from src.tools.read_contract import ReadContractInput, read_contract
from src.tools.segment_clauses import segment

GROUP_ORDER = ("L1", "L2", "L3", "L4", "L5", "B1", "B2", "B3", "B4", "B5")
_ILLEGAL_GROUPS = GROUP_ORDER[:5]


def _slug(model: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z]+", "-", model).strip("-").lower()
    return slug or "unknown"


def _read_json_object(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: JSON phải là một object")
    return raw


def _config_parts(config: dict[str, Any]) -> dict[str, Any]:
    parts = config.get("parts")
    return parts if isinstance(parts, dict) else config


def _pick(config: dict[str, Any], parts: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in parts:
            return parts[key]
    for key in keys:
        if key in config:
            return config[key]
    return None


def load_demo_ids(samples_path: Path = Path("samples/samples.yaml")) -> set[str]:
    """Đọc `samples/samples.yaml`, lấy mục có `eval_id_ref` (Task 11 thêm trường này)."""
    if not samples_path.exists():
        return set()
    data = yaml.safe_load(samples_path.read_text(encoding="utf-8"))
    rows: Any = data.get("samples") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return set()
    return {
        str(row["eval_id_ref"]) for row in rows if isinstance(row, dict) and row.get("eval_id_ref")
    }


def load_judge_items(path: Path) -> list[JudgeItem]:
    """Đọc `judge.json` của một đợt eval; chưa có file thì trả danh sách rỗng."""
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path}: judge.json phải là một danh sách")
    items: list[JudgeItem] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        try:
            items.append(JudgeItem.model_validate(row))
        except ValidationError as exc:
            details = exc.errors(include_url=False, include_context=False, include_input=False)
            rendered: list[str] = []
            for error in details:
                loc = ".".join(str(part) for part in error.get("loc", ()))
                msg = str(error.get("msg", "dữ liệu không hợp lệ"))
                rendered.append(f"{loc}: {msg}" if loc else msg)
            message = "; ".join(rendered)
            raise ValueError(f"{path}: JudgeItem không hợp lệ: {message}") from exc
    return items


def score_eval(eval_id: str, *, results_root: Path, cases: list[ContractCase]) -> list[RunScore]:
    """Chấm mọi lượt của đợt `eval_id`, ghi `score.json` từng lượt và trả danh sách điểm."""
    run_root = results_root / "runs" / eval_id
    scores: list[RunScore] = []
    for case in sorted(cases, key=lambda item: item.manifest.id):
        contract_dir = run_root / case.manifest.id
        if not contract_dir.is_dir():
            continue
        run_dirs = sorted(
            (entry for entry in contract_dir.iterdir() if entry.is_dir() and entry.name.isdigit()),
            key=lambda entry: int(entry.name),
        )
        if not run_dirs:
            continue
        clauses = clause_table(case)
        for run_dir in run_dirs:
            index = int(run_dir.name)
            score = score_run(
                case, load_run(run_dir, contract_id=case.manifest.id, index=index), clauses
            )
            payload = json.dumps(score.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
            (run_dir / "score.json").write_text(payload, encoding="utf-8")
            scores.append(score)
    return scores


def _clauses_for_case(case: ContractCase) -> list[Clause]:
    input_path = case.input_path
    if input_path.suffix.lower() == ".txt":
        text = input_path.read_text(encoding="utf-8") if input_path.exists() else case.text
        contract = read_contract(ReadContractInput(text=text))
    else:
        contract = read_contract(ReadContractInput(path=str(input_path)))
    return segment(contract.text)


def _label_location(case: ContractCase, label: Label, clauses: list[Clause]) -> str:
    """Vị trí của nhãn không chép nguyên văn: nhãn điều khoản chứa anchor."""
    if label.anchor is not None:
        normalized_anchor = normalize_for_match(label.anchor)
        if normalized_anchor:
            for clause in clauses:
                if normalized_anchor in normalize_for_match(clause.text):
                    return clause.label or clause.id
    if label.checklist_topic is not None:
        return f"checklist:{label.checklist_topic}"
    return case.manifest.id


def _report_entries(
    cases: list[ContractCase], scores: list[RunScore]
) -> tuple[list[SummaryEntry], list[SummaryEntry]]:
    scores_by_contract: dict[str, list[RunScore]] = {}
    for score in scores:
        scores_by_contract.setdefault(score.contract_id, []).append(score)

    unmatched: list[SummaryEntry] = []
    false_positives: list[SummaryEntry] = []
    seen_fp: set[tuple[str, str, str]] = set()
    for case in sorted(cases, key=lambda item: item.manifest.id):
        contract_id = case.manifest.id
        case_scores = scores_by_contract.get(contract_id, [])
        hit = {pair.label_id for score in case_scores for pair in score.match.pairs}
        missing = [label for label in case.manifest.scored_labels if label.id not in hit]
        if missing:
            clauses = _clauses_for_case(case)
            for label in missing:
                unmatched.append(
                    SummaryEntry(
                        id=label.id,
                        contract_id=contract_id,
                        location=_label_location(case, label, clauses),
                    )
                )
        for score in case_scores:
            for finding_id in score.match.false_positives:
                finding = score.finding_registry.get(finding_id)
                if finding is None:
                    continue
                key = (contract_id, finding_id, finding.location)
                if key in seen_fp:
                    continue
                seen_fp.add(key)
                false_positives.append(
                    SummaryEntry(
                        id=finding_id,
                        contract_id=contract_id,
                        location=finding.location or None,
                    )
                )
    return unmatched, false_positives


def _empty_distribution() -> dict[str, dict[str, int]]:
    return {
        "explanation": {"1": 0, "2": 0, "3": 0},
        "suggestion": {"1": 0, "2": 0, "3": 0},
    }


def _bump(distribution: dict[str, dict[str, int]], item: JudgeItem) -> None:
    if item.explanation_score in (1, 2, 3):
        distribution["explanation"][str(item.explanation_score)] += 1
    if item.suggestion_score in (1, 2, 3):
        distribution["suggestion"][str(item.suggestion_score)] += 1


def _mean(values: list[int]) -> float | None:
    return sum(values) / len(values) if values else None


def _calibration_summary(
    results_root: Path, items: list[JudgeItem], config: dict[str, Any]
) -> dict[str, Any] | str:
    models = [item.model for item in items if item.model]
    if not models:
        return "chưa hiệu chỉnh"
    model = sorted(Counter(models).items(), key=lambda pair: (-pair[1], pair[0]))[0][0]
    parts = _config_parts(config)
    versions_raw = _pick(config, parts, "prompt_versions")
    version_value: Any = None
    if isinstance(versions_raw, dict):
        version_value = versions_raw.get("eval_judge")
    if version_value is None:
        version_value = _pick(config, parts, "prompt_version")
    version: int | None = None
    if isinstance(version_value, int) and not isinstance(version_value, bool):
        version = version_value

    slug = _slug(model)
    if version is not None:
        exact = results_root / f"calibration-{slug}-v{version}.json"
        paths = [exact] if exact.exists() else []
    else:
        paths = sorted(results_root.glob(f"calibration-{slug}-v*.json"))
    candidates: list[tuple[str, str, dict[str, Any]]] = []
    for path in paths:
        try:
            data = _read_json_object(path)
        except (OSError, ValueError):
            continue
        if data.get("model") != model:
            continue
        if version is not None and data.get("prompt_version") != version:
            continue
        if not isinstance(data.get("prompt_version"), int):
            continue
        candidates.append((str(data.get("run_on") or ""), path.name, data))
    if not candidates:
        return "chưa hiệu chỉnh"
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[-1][2]


def _judge_summary(
    eval_id: str,
    results_root: Path,
    cases: list[ContractCase],
    scores: list[RunScore],
    config: dict[str, Any],
) -> dict[str, Any]:
    items = load_judge_items(results_root / "runs" / eval_id / "judge.json")
    ok_items = [
        item
        for item in items
        if item.status == "ok"
        and item.explanation_score is not None
        and item.suggestion_score is not None
    ]
    label_category = {
        (case.manifest.id, label.id): label.category
        for case in cases
        for label in case.manifest.labels
    }
    finding_by_key = {
        (score.contract_id, score.index, finding_id): finding
        for score in scores
        for finding_id, finding in score.finding_registry.items()
    }
    by_category: dict[str, dict[str, dict[str, int]]] = {
        "illegal": _empty_distribution(),
        "unfavorable": _empty_distribution(),
    }
    by_source: dict[str, dict[str, dict[str, int]]] = {
        "rule": _empty_distribution(),
        "checklist": _empty_distribution(),
        "llm": _empty_distribution(),
    }
    score_one_pairs: list[dict[str, Any]] = []
    for item in ok_items:
        category = label_category.get((item.contract_id, item.label_id), "unknown")
        by_category.setdefault(category, _empty_distribution())
        _bump(by_category[category], item)
        finding = finding_by_key.get((item.contract_id, item.run_index, item.finding_id))
        source = finding.source if finding is not None else "unknown"
        by_source.setdefault(source, _empty_distribution())
        _bump(by_source[source], item)
        if item.explanation_score == 1 or item.suggestion_score == 1:
            score_one_pairs.append(
                {
                    "contract_id": item.contract_id,
                    "run_index": item.run_index,
                    "label_id": item.label_id,
                    "finding_id": item.finding_id,
                    "explanation_score": item.explanation_score,
                    "suggestion_score": item.suggestion_score,
                    "reason": item.reason,
                }
            )
    return {
        "n": len(items),
        "n_ok": len(ok_items),
        "n_judge_error": sum(1 for item in items if item.status == "judge_error"),
        "n_judge_skipped": sum(1 for item in items if item.status == "judge_skipped"),
        "explanation_mean": _mean(
            [item.explanation_score for item in ok_items if item.explanation_score is not None]
        ),
        "suggestion_mean": _mean(
            [item.suggestion_score for item in ok_items if item.suggestion_score is not None]
        ),
        "distribution_by_category": by_category,
        "distribution_by_source": by_source,
        "score_one_pairs": score_one_pairs,
        "cost_usd": sum(item.cost_usd for item in items),
        "calibration": _calibration_summary(results_root, items, config),
    }


def _retrieval_summary(results_root: Path) -> dict[str, Any] | None:
    files = sorted(results_root.glob("retrieval-*.json"))
    if not files:
        return None
    path = files[-1]
    try:
        payload = _read_json_object(path)
    except (OSError, ValueError):
        return {"file": path.name, "modes": {}}
    results_raw = payload.get("results")
    if not isinstance(results_raw, dict):
        results_raw = payload
    modes: dict[str, dict[str, Any]] = {}
    keep = ("recall@5", "recall@10", "mrr", "n", "must_not_violations")
    for key in sorted(results_raw):
        value = results_raw[key]
        mode, separator, tokenizer = key.partition("|")
        tokenizer_name = tokenizer if separator else "-"
        if isinstance(value, dict):
            entry = {field: value[field] for field in keep if field in value}
        else:
            entry = {"status": value}
        modes.setdefault(mode, {})[tokenizer_name] = entry
    return {
        "file": path.name,
        "date": payload.get("date"),
        "corpus_hash": payload.get("corpus_hash"),
        "model": payload.get("model"),
        "n_queries": payload.get("n_queries"),
        "modes": modes,
    }


def build_summary(
    eval_id: str,
    *,
    results_root: Path = Path("evals/results"),
    cases: list[ContractCase] | None = None,
    demo_ids: set[str] | None = None,
    scores: list[RunScore] | None = None,
) -> Summary:
    """Tổng hợp chỉ số của đợt, gắn giám khảo/retrieval/mục 10; chấm lại khi chưa có `scores`."""
    actual_cases = load_dataset() if cases is None else cases
    actual_demo_ids = load_demo_ids() if demo_ids is None else demo_ids
    actual_scores = (
        score_eval(eval_id, results_root=results_root, cases=actual_cases)
        if scores is None
        else scores
    )
    config_path = results_root / "runs" / eval_id / "config.json"
    config = _read_json_object(config_path) if config_path.exists() else {}
    parts = _config_parts(config)
    configured_ids = _pick(config, parts, "contracts")
    if isinstance(configured_ids, list):
        selected_set = {str(cid) for cid in configured_ids}
        selected_cases = [case for case in actual_cases if case.manifest.id in selected_set]
        selected_scores = [s for s in actual_scores if s.contract_id in selected_set]
    else:
        selected_cases = actual_cases
        selected_scores = actual_scores
    summary = summarize(eval_id, config, selected_cases, selected_scores, actual_demo_ids)
    summary.judge = _judge_summary(eval_id, results_root, selected_cases, selected_scores, config)
    summary.retrieval = _retrieval_summary(results_root)
    summary.unmatched_labels, summary.false_positives = _report_entries(
        selected_cases, selected_scores
    )
    return summary


def _fmt_agg(agg: Agg | None, *, decimals: int = 2) -> str:
    if agg is None or agg.mean is None:
        return "—"
    if agg.min is None or agg.max is None:
        return f"{agg.mean:.{decimals}f}"
    return f"{agg.mean:.{decimals}f} ({agg.min:.{decimals}f}–{agg.max:.{decimals}f})"


def _delta_text(agg: Agg | None, baseline: Agg | None) -> str:
    if agg is None or baseline is None or agg.mean is None or baseline.mean is None:
        return ""
    return f" ({agg.mean - baseline.mean:+.2f} so với baseline)"


def _fmt_agg_delta(agg: Agg | None, baseline: Agg | None) -> str:
    return _fmt_agg(agg) + _delta_text(agg, baseline)


def _fmt_value(value: Any, *, decimals: int = 2) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "—" if value is None else str(value)
    return f"{float(value):.{decimals}f}"


def _baseline_agg(baseline: Summary | None, field: str) -> Agg | None:
    if baseline is None:
        return None
    value = getattr(baseline, field, None)
    return value if isinstance(value, Agg) else None


def _category_agg(summary: Summary, field: str, category: str) -> Agg | None:
    values = getattr(summary, field, {})
    if not isinstance(values, dict):
        return None
    value = values.get(category)
    return value if isinstance(value, Agg) else None


def _entry_line(entry: SummaryEntry | dict[str, Any]) -> str:
    if isinstance(entry, dict):
        entry_id = str(entry.get("id") or "")
        contract_id = entry.get("contract_id")
        location = entry.get("location")
    else:
        entry_id = entry.id
        contract_id = entry.contract_id
        location = entry.location
    parts = [entry_id]
    detail = ", ".join(str(part) for part in (contract_id, location) if part)
    if detail:
        parts.append(detail)
    return "  - " + " — ".join(parts)


def _fmt_distribution(entry: Any) -> str:
    if not isinstance(entry, dict):
        return "—"

    def count_text(scores: Any) -> str:
        if not isinstance(scores, dict):
            return "1: —, 2: —, 3: —"
        return ", ".join(
            f"{score}: {scores.get(str(score), scores.get(score, '—'))}" for score in (1, 2, 3)
        )

    explanation = count_text(entry.get("explanation"))
    suggestion = count_text(entry.get("suggestion"))
    return f"giải thích ({explanation}); đề xuất ({suggestion})"


def _section_config(summary: Summary) -> list[str]:
    config = summary.config if isinstance(summary.config, dict) else {}
    parts = _config_parts(config)
    date_match = re.match(r"^(\d{4}-\d{2}-\d{2})", summary.eval_id)
    run_date = _pick(config, parts, "date") or (date_match.group(1) if date_match else None) or "—"
    lines = [
        "## 1. Cấu hình",
        "",
        f"- Ngày chạy: {run_date}",
        f"- Git SHA: {_pick(config, parts, 'git_sha') or '—'}",
        f"- Hash rules/: {_pick(config, parts, 'rules_hash') or '—'}",
        f"- Corpus hash: {_pick(config, parts, 'corpus_hash') or '—'}",
        f"- N (số lượt lặp): {_pick(config, parts, 'repeats', 'n_repeats') or '—'}",
    ]
    split = _pick(config, parts, "split")
    if split:
        lines.append(f"- Tập: {split}")
    if summary.contracts:
        lines.append(f"- Hợp đồng ({len(summary.contracts)}): {', '.join(summary.contracts)}")
    quick = _pick(config, parts, "quick")
    if quick is not None:
        lines.append(f"- Quick: {'có' if bool(quick) else 'không'}")
    routes = _pick(config, parts, "routes", "models")
    if isinstance(routes, dict) and routes:
        lines.append("- Model theo purpose:")
        for purpose in sorted(routes):
            value = routes[purpose]
            rendered = (
                ", ".join(str(item) for item in value) if isinstance(value, list) else str(value)
            )
            lines.append(f"  - {purpose}: {rendered}")
    versions = _pick(config, parts, "prompt_versions")
    if isinstance(versions, dict) and versions:
        lines.append("- Version prompt:")
        for prompt_id in sorted(versions):
            lines.append(f"  - {prompt_id}: {versions[prompt_id]}")
    return lines


def render_summary_md(summary: Summary, baseline: Summary | None = None) -> str:
    """Dựng báo cáo Markdown đủ 10 phần spec 10.2; mục 10 chỉ `id` + vị trí."""
    illegal_n = sum(
        agg.n_labels for group, agg in summary.per_group.items() if group in _ILLEGAL_GROUPS
    )
    unfavorable_n = sum(
        agg.n_labels for group, agg in summary.per_group.items() if group not in _ILLEGAL_GROUPS
    )
    def category_text(field: str, category: str) -> str:
        base_agg = _category_agg(baseline, field, category) if baseline is not None else None
        return _fmt_agg_delta(_category_agg(summary, field, category), base_agg)

    illegal_precision_text = _fmt_agg_delta(
        summary.illegal_precision, _baseline_agg(baseline, "illegal_precision")
    )
    macro_recall_text = _fmt_agg_delta(
        summary.macro_recall, _baseline_agg(baseline, "macro_recall")
    )
    recall_illegal_text = category_text("recall_by_category", "illegal")
    precision_illegal_text = category_text("precision_by_category", "illegal")
    recall_unfav_text = category_text("recall_by_category", "unfavorable")
    precision_unfav_text = category_text("precision_by_category", "unfavorable")
    lines: list[str] = [f"# Báo cáo eval {summary.eval_id}", ""]
    lines.extend(_section_config(summary))
    lines.extend(
        [
            "",
            "## 2. Chỉ số chính",
            "",
            f"- Precision Sai luật: {illegal_precision_text}",
            f"- Recall illegal (n={illegal_n}): {recall_illegal_text}",
            f"- Precision illegal (n={illegal_n}): {precision_illegal_text}",
            f"- Recall unfavorable (n={unfavorable_n}): {recall_unfav_text}",
            f"- Precision unfavorable (n={unfavorable_n}): {precision_unfav_text}",
            f"- Macro recall: {macro_recall_text}",
            "- Báo nhầm trên bản sạch:",
        ]
    )
    if summary.clean_fp_per_contract:
        for contract_id in sorted(summary.clean_fp_per_contract):
            base_agg = (
                baseline.clean_fp_per_contract.get(contract_id) if baseline is not None else None
            )
            clean_text = _fmt_agg_delta(summary.clean_fp_per_contract[contract_id], base_agg)
            lines.append(f"  - {contract_id}: {clean_text}")
    else:
        lines.append("  - Không có hợp đồng sạch.")

    lines.extend(
        [
            "",
            "## 3. Bảng theo nhóm L1–L5, B1–B5",
            "",
            "| Nhóm | n | Recall | Precision |",
            "|---|---|---|---|",
        ]
    )
    ordered_groups = [group for group in GROUP_ORDER if group in summary.per_group]
    ordered_groups.extend(sorted(set(summary.per_group) - set(GROUP_ORDER)))
    if not ordered_groups:
        lines.append("- Không có nhãn theo nhóm.")
    for group in ordered_groups:
        agg = summary.per_group[group]
        base_group = baseline.per_group.get(group) if baseline is not None else None
        recall_text = _fmt_agg_delta(agg.recall, base_group.recall if base_group else None)
        precision_text = _fmt_agg_delta(
            agg.precision, base_group.precision if base_group else None
        )
        lines.append(f"| {group} | n={agg.n_labels} | {recall_text} | {precision_text} |")

    lines.extend(
        [
            "",
            "## 4. Trước/sau B5",
            "",
            f"- Recall trước B5: {_fmt_agg(summary.pre_b5.get('recall'))}",
            f"- Recall sau B5: {_fmt_agg(summary.post_b5.get('recall'))}",
            f"- Rút đúng: {summary.retract.get('correct', 0)}; "
            f"rút nhầm: {summary.retract.get('wrong', 0)}",
            f"- Hạ cấp đúng/tổng: {summary.retract.get('downgrade_correct', 0)}"
            f"/{summary.retract.get('downgrade_total', 0)}",
            "",
            "## 5. Trích dẫn và guardrail",
            "",
            "- Tỉ lệ rút vì trích dẫn hợp đồng: "
            f"{_fmt_agg(summary.citations.get('quote_retract_rate'))}",
            f"- Tỉ lệ lỗi căn cứ pháp lý: {_fmt_agg(summary.citations.get('basis_fail_rate'))}",
            f"- Tỉ lệ lệch nhóm: {_fmt_agg(summary.group_mismatch_rate)}",
            f"- Tỉ lệ negatives bị bắn: {_fmt_agg(summary.negatives_hit_rate)}",
            f"- Giả định mong đợi có mặt: {summary.assumptions.get('expected_hit', 0)}; "
            f"không mong đợi: {summary.assumptions.get('unexpected', 0)}",
        ]
    )

    lines.extend(["", "## 6. Giám khảo", ""])
    judge = summary.judge
    if judge is None:
        lines.extend(
            [
                "- Chưa có kết quả giám khảo.",
                "- Mức khớp hiệu chỉnh: chưa hiệu chỉnh",
            ]
        )
    else:
        explanation_mean = judge.get("explanation_mean", judge.get("explanation_score_mean"))
        suggestion_mean = judge.get("suggestion_mean", judge.get("suggestion_score_mean"))
        lines.append(f"- Điểm trung bình giải thích: {_fmt_value(explanation_mean)}")
        lines.append(f"- Điểm trung bình đề xuất: {_fmt_value(suggestion_mean)}")
        if "n_ok" in judge or "n" in judge:
            counts_text = (
                f"ok={judge.get('n_ok', '—')}, "
                f"judge_error={judge.get('n_judge_error', '—')}, "
                f"judge_skipped={judge.get('n_judge_skipped', '—')}"
            )
            lines.append(f"- Số cặp đã chấm: {counts_text}")
        if judge.get("cost_usd") is not None:
            lines.append(
                f"- Chi phí giám khảo (USD): {_fmt_value(judge.get('cost_usd'), decimals=4)}"
            )
        for label, key in (
            ("Phân bố theo category", "distribution_by_category"),
            ("Phân bố theo source", "distribution_by_source"),
        ):
            distribution = judge.get(key)
            if isinstance(distribution, dict) and distribution:
                lines.append(f"- {label}:")
                for name in sorted(distribution):
                    lines.append(f"  - {name}: {_fmt_distribution(distribution[name])}")
        score_one = judge.get("score_one_pairs")
        if isinstance(score_one, list) and score_one:
            lines.append("- Cặp điểm 1:")
            for pair in score_one:
                if not isinstance(pair, dict):
                    continue
                reason = " ".join(str(pair.get("reason") or "").split())
                pair_id = "/".join(
                    str(pair.get(field, "")) for field in ("contract_id", "label_id", "finding_id")
                )
                scores_text = (
                    f"giải thích={pair.get('explanation_score', '—')}, "
                    f"đề xuất={pair.get('suggestion_score', '—')}"
                )
                lines.append(f"  - {pair_id}: {scores_text} — {reason}")
        calibration = judge.get("calibration", "chưa hiệu chỉnh")
        if isinstance(calibration, dict):
            lines.append(
                "- Mức khớp hiệu chỉnh: "
                f"trùng giải thích {_fmt_value(calibration.get('exact_explanation'))}, "
                f"trùng đề xuất {_fmt_value(calibration.get('exact_suggestion'))}, "
                f"kappa giải thích {_fmt_value(calibration.get('kappa_explanation'))}, "
                f"kappa đề xuất {_fmt_value(calibration.get('kappa_suggestion'))} "
                f"(model={calibration.get('model', '—')}, "
                f"prompt v{calibration.get('prompt_version', '—')}, n={calibration.get('n', '—')})"
            )
        else:
            lines.append(f"- Mức khớp hiệu chỉnh: {calibration}")

    lines.extend(["", "## 7. Nhóm mẫu demo", ""])
    if summary.demo_samples:
        for contract_id in sorted(summary.demo_samples):
            lines.append(f"- {contract_id}: {_fmt_agg(summary.demo_samples[contract_id])}")
    else:
        lines.append("- Không có mẫu demo trong đợt này.")

    lines.extend(["", "## 8. Vận hành", ""])
    for key, label in (
        ("duration_ms", "Thời gian mỗi lượt (ms)"),
        ("llm_calls", "Lời gọi LLM mỗi lượt"),
        ("tokens_in", "Token vào mỗi lượt"),
        ("tokens_out", "Token ra mỗi lượt"),
        ("incomplete_rate", "Tỉ lệ incomplete"),
        ("error_rate", "Tỉ lệ error"),
        ("bm25_only", "Số lần retrieval chỉ BM25"),
    ):
        lines.append(f"- {label}: {_fmt_agg(summary.ops.get(key))}")

    lines.extend(["", "## 9. Retrieval", ""])
    retrieval = summary.retrieval
    if retrieval is None:
        lines.append("- Chưa có file retrieval-*.json trong thư mục kết quả.")
    elif isinstance(retrieval, dict):
        if retrieval.get("file"):
            lines.append(f"- File: {retrieval['file']}")
        modes = retrieval.get("modes")
        if isinstance(modes, dict) and modes:
            for mode in sorted(modes):
                by_tokenizer = modes[mode]
                if not isinstance(by_tokenizer, dict):
                    continue
                for tokenizer in sorted(by_tokenizer):
                    value = by_tokenizer[tokenizer]
                    if isinstance(value, dict):
                        metrics_text = (
                            f"recall@5 {_fmt_value(value.get('recall@5'))}, "
                            f"recall@10 {_fmt_value(value.get('recall@10'))}, "
                            f"MRR {_fmt_value(value.get('mrr'))}, n={value.get('n', '—')}"
                        )
                        lines.append(f"- {mode} ({tokenizer}): {metrics_text}")
                    else:
                        lines.append(f"- {mode} ({tokenizer}): {value}")
        elif any(field in retrieval for field in ("recall@5", "recall@10", "mrr")):
            metrics_text = (
                f"recall@5 {_fmt_value(retrieval.get('recall@5'))}, "
                f"recall@10 {_fmt_value(retrieval.get('recall@10'))}, "
                f"MRR {_fmt_value(retrieval.get('mrr'))}"
            )
            lines.append(f"- {metrics_text}")
        else:
            lines.append("- Không có số liệu retrieval theo chế độ.")
    else:
        lines.append("- Không có số liệu retrieval theo chế độ.")

    lines.extend(
        [
            "",
            "## 10. Nhãn không lần nào bắt được và finding báo nhầm",
            "",
            "- Nhãn không lần nào bắt được:",
        ]
    )
    if summary.unmatched_labels:
        lines.extend(_entry_line(entry) for entry in summary.unmatched_labels)
    else:
        lines.append("  - Không có.")
    lines.append("- Finding báo nhầm:")
    if summary.false_positives:
        lines.extend(_entry_line(entry) for entry in summary.false_positives)
    else:
        lines.append("  - Không có.")
    return "\n".join(lines) + "\n"


def write_report(
    eval_id: str,
    *,
    results_root: Path = Path("evals/results"),
    cases: list[ContractCase] | None = None,
    demo_ids: set[str] | None = None,
    baseline: Summary | None = None,
    scores: list[RunScore] | None = None,
) -> tuple[Path, Path]:
    """Ghi `<eval_id>.json` và `<eval_id>.md` vào `results_root`; trả hai đường dẫn."""
    summary = build_summary(
        eval_id, results_root=results_root, cases=cases, demo_ids=demo_ids, scores=scores
    )
    results_root.mkdir(parents=True, exist_ok=True)
    json_path = results_root / f"{eval_id}.json"
    md_path = results_root / f"{eval_id}.md"
    json_path.write_text(
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_summary_md(summary, baseline), encoding="utf-8")
    return json_path, md_path


def promote_baseline(
    eval_id: str, results_root: Path, cases: list[ContractCase] | None = None
) -> None:
    """Chép `<eval_id>.json` thành `baseline.json` khi đợt chạy đủ điều kiện làm baseline.

    Ruling: `config.json` của Task 7 chỉ ghi `parts` + `quick`, không ghi `split`.
    Khi không có `split` rõ ràng, suy "tập là all" bằng `parts.contracts` bằng mọi
    hợp đồng `scorable` trong `cases` (CLI truyền `cases` đã nạp); không suy được
    thì `ValueError`, không đoán.
    """
    config_path = results_root / "runs" / eval_id / "config.json"
    if not config_path.exists():
        raise ValueError(f"Thiếu config.json của đợt {eval_id}")
    config = _read_json_object(config_path)
    parts = _config_parts(config)
    if bool(config.get("quick", parts.get("quick", False))):
        raise ValueError("Đợt chạy quick không được làm baseline")
    repeats = _pick(config, parts, "repeats")
    if repeats == 1:
        raise ValueError("Đợt chạy repeats=1 là quick, không được làm baseline")

    split = _pick(config, parts, "split")
    if split is not None:
        if split != "all":
            raise ValueError("Chỉ đợt chạy tập all mới được làm baseline")
    else:
        contracts_raw = _pick(config, parts, "contracts")
        contracts = (
            {str(item) for item in contracts_raw} if isinstance(contracts_raw, list) else set()
        )
        actual_cases = load_dataset(DATASET_ROOT) if cases is None else cases
        expected = {case.manifest.id for case in actual_cases if case.manifest.scorable}
        if not expected or contracts != expected:
            raise ValueError(
                "Không suy được tập all từ config.json (contracts phải bằng mọi hợp đồng "
                "scorable); không thăng baseline"
            )

    source = results_root / f"{eval_id}.json"
    if not source.exists():
        raise ValueError(f"Thiếu {source}; hãy chạy report trước khi thăng baseline")
    shutil.copyfile(source, results_root / "baseline.json")


__all__ = [
    "build_summary",
    "load_demo_ids",
    "load_judge_items",
    "promote_baseline",
    "render_summary_md",
    "score_eval",
    "write_report",
]
