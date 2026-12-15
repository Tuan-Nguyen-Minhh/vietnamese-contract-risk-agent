"""Phân loại finding báo nhầm sau một đợt eval (plan eval Task 9).

`write_triage` gom mọi `false_positives` chưa phân loại qua các lượt thành
một phiếu Markdown. `apply_triage` đọc dấu `[x]` trong phiếu: `label` thêm
nhãn `origin="frame"` (draft) vào manifest, `acceptable` thêm mục
`Acceptable`, `false_positive` ghi `triaged_fp.yaml` để lần sau không đưa
lại vào phiếu.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import yaml

from src.evals.clauses import clause_table
from src.evals.dataset import Acceptable, ContractCase, Label, save_manifest
from src.evals.match import _anchor_loc_ok, _matches_acceptable
from src.evals.report import score_eval
from src.guardrails.text import normalize_for_match
from src.report.schema import Finding

Decision = Literal["label", "acceptable", "false_positive"]
_DECISIONS: tuple[Decision, ...] = ("label", "acceptable", "false_positive")
_ILLEGAL_GROUPS = frozenset({"L1", "L2", "L3", "L4", "L5"})
_UNFAVORABLE_GROUPS = frozenset({"B1", "B2", "B3", "B4", "B5"})


@dataclass
class _FindingGroup:
    contract_id: str
    finding: Finding
    runs: set[int] = field(default_factory=set)


def _one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def _group_key(contract_id: str, finding: Finding) -> tuple[str, str, str, str, str]:
    quote_key = normalize_for_match(finding.quote or "")
    if not quote_key:
        quote_key = f"title:{normalize_for_match(finding.title)}|rule:{finding.rule_id or ''}"
    return (contract_id, finding.category, finding.group, quote_key, finding.location)


def _triaged_rows(case: ContractCase) -> list[dict[str, Any]]:
    path = case.dir / "triaged_fp.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows: Any = (
        data
        if isinstance(data, list)
        else data.get("entries", [])
        if isinstance(data, dict)
        else []
    )
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _is_triaged(case: ContractCase, finding: Finding) -> bool:
    quote_key = normalize_for_match(finding.quote or "")
    for row in _triaged_rows(case):
        if str(row.get("category") or "") != finding.category:
            continue
        if str(row.get("group") or "") != finding.group:
            continue
        row_quote = normalize_for_match(str(row.get("quote") or row.get("anchor") or ""))
        if quote_key and row_quote == quote_key:
            return True
        if (
            not quote_key
            and str(row.get("location") or "") == finding.location
            and normalize_for_match(str(row.get("title") or ""))
            == normalize_for_match(finding.title)
        ):
            return True
    return False


def _is_classified(case: ContractCase, finding: Finding, clauses: dict[str, str]) -> bool:
    """Đã phân loại nếu trùng `acceptable` hoặc trùng nhãn `origin="frame"`."""
    if any(_matches_acceptable(item, finding, clauses) for item in case.manifest.acceptable):
        return True
    for label in case.manifest.labels:
        if label.origin != "frame" or label.category != finding.category:
            continue
        if label.anchor is not None and _anchor_loc_ok(label.anchor, finding, clauses):
            return True
        if (
            label.checklist_topic is not None
            and finding.source == "checklist"
            and finding.rule_id == f"checklist:{label.checklist_topic}"
        ):
            return True
    return False


def write_triage(
    eval_id: str,
    *,
    results_root: Path,
    cases: list[ContractCase],
    out_dir: Path = Path("docs/eval/triage"),
) -> Path:
    """Ghi phiếu phân loại báo nhầm chưa phân loại vào `<out_dir>/<eval_id>.md`."""
    scores = score_eval(eval_id, results_root=results_root, cases=cases)
    runs_by_contract = Counter(score.contract_id for score in scores)
    case_by_id = {case.manifest.id: case for case in cases}
    clause_tables: dict[str, dict[str, str]] = {}
    groups: dict[tuple[str, str, str, str, str], _FindingGroup] = {}

    for score in scores:
        case = case_by_id.get(score.contract_id)
        if case is None:
            continue
        if score.contract_id not in clause_tables:
            clause_tables[score.contract_id] = clause_table(case)
        clauses = clause_tables[score.contract_id]
        for finding_id in score.match.false_positives:
            finding = score.finding_registry.get(finding_id)
            if finding is None:
                continue
            if _is_classified(case, finding, clauses) or _is_triaged(case, finding):
                continue
            key = _group_key(score.contract_id, finding)
            group = groups.get(key)
            if group is None:
                group = _FindingGroup(contract_id=score.contract_id, finding=finding)
                groups[key] = group
            group.runs.add(score.index)

    lines = [
        f"# Phân loại báo nhầm — {eval_id}",
        "",
        "Đánh dấu [x] một lựa chọn ở dòng Quyết định của mỗi mục rồi chạy "
        "`uv run python -m src.evals.cli triage --apply <file>`.",
        "",
    ]
    ordered = sorted(
        groups.values(),
        key=lambda group: (
            group.contract_id,
            group.finding.category,
            group.finding.group,
            group.finding.location,
            normalize_for_match(group.finding.quote or ""),
        ),
    )
    if not ordered:
        lines.append("Không có báo nhầm nào chưa phân loại.")
    for position, group in enumerate(ordered, start=1):
        finding = group.finding
        total_runs = runs_by_contract.get(group.contract_id, 0)
        lines.extend(
            [
                f"## {position}. {group.contract_id} — {finding.location}",
                f"- contract_id: {group.contract_id}",
                f"- location: {finding.location}",
                f"- category: {finding.category}",
                f"- group: {finding.group}",
                f"- title: {_one_line(finding.title)}",
                f"- quote: {_one_line(finding.quote)}",
                f"- Xuất hiện: {len(group.runs)}/{total_runs} lượt",
                "Quyết định: [ ] label  [ ] acceptable  [ ] false_positive",
                "",
            ]
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{eval_id}.md"
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return path


def _parse_blocks(text: str) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("- contract_id:"):
            current = {"contract_id": line.split(":", 1)[1].strip()}
            blocks.append(current)
            continue
        if current is None:
            continue
        if line.startswith("- ") and ":" in line:
            key, value = line[2:].split(":", 1)
            key = key.strip()
            if key in {"location", "category", "group", "title", "quote"}:
                current[key] = value.strip()
        elif line.startswith("Quyết định:"):
            match = re.search(r"\[(?:x|X)\]\s+(label|acceptable|false_positive)\b", line)
            if match:
                current["decision"] = match.group(1)
    return blocks


def _frame_label_id(case: ContractCase) -> str:
    existing = {label.id for label in case.manifest.labels}
    number = sum(1 for label in case.manifest.labels if label.origin == "frame") + 1
    while f"{case.manifest.id}-frame-{number}" in existing:
        number += 1
    return f"{case.manifest.id}-frame-{number}"


def _write_triaged_fp(case: ContractCase, entries: list[dict[str, Any]]) -> None:
    rows = _triaged_rows(case)
    known = {
        (
            normalize_for_match(str(row.get("quote") or row.get("anchor") or "")),
            str(row.get("category") or ""),
            str(row.get("group") or ""),
            str(row.get("location") or ""),
            normalize_for_match(str(row.get("title") or "")),
        )
        for row in rows
    }
    for entry in entries:
        key = (
            normalize_for_match(str(entry.get("quote") or "")),
            str(entry.get("category") or ""),
            str(entry.get("group") or ""),
            str(entry.get("location") or ""),
            normalize_for_match(str(entry.get("title") or "")),
        )
        if key not in known:
            rows.append(entry)
            known.add(key)
    path = case.dir / "triaged_fp.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        yaml.safe_dump(rows, handle, allow_unicode=True, sort_keys=False)


def apply_triage(path: Path, cases: list[ContractCase]) -> None:
    """Áp các quyết định đã đánh dấu trong phiếu vào manifest/`triaged_fp.yaml`."""
    blocks = _parse_blocks(path.read_text(encoding="utf-8"))
    case_by_id = {case.manifest.id: case for case in cases}
    changed_cases: set[str] = set()
    pending_fp: dict[str, list[dict[str, Any]]] = {}

    for block in blocks:
        decision = block.get("decision")
        if decision is None:
            continue
        if decision not in _DECISIONS:
            continue
        contract_id = block.get("contract_id", "")
        case = case_by_id.get(contract_id)
        if case is None:
            raise ValueError(f"apply_triage: không tìm thấy hợp đồng {contract_id!r}")
        category = block.get("category", "")
        if category not in ("illegal", "unfavorable"):
            raise ValueError(f"apply_triage: category không hợp lệ ở {contract_id}: {category!r}")
        group = block.get("group", "")
        if category == "illegal" and group not in _ILLEGAL_GROUPS:
            raise ValueError(f"apply_triage: group {group!r} không khớp category illegal")
        if category == "unfavorable" and group not in _UNFAVORABLE_GROUPS:
            raise ValueError(f"apply_triage: group {group!r} không khớp category unfavorable")
        quote = block.get("quote", "")
        typed_decision = decision
        typed_category = cast(Literal["illegal", "unfavorable"], category)

        if typed_decision == "label":
            normalized_quote = normalize_for_match(quote)
            if any(
                label.origin == "frame"
                and label.category == category
                and label.group == group
                and label.anchor is not None
                and normalize_for_match(label.anchor) == normalized_quote
                for label in case.manifest.labels
            ):
                continue
            case.manifest.labels.append(
                Label.model_validate(
                    {
                        "id": _frame_label_id(case),
                        "category": category,
                        "group": group,
                        "anchor": quote,
                        "legal_basis": [],
                        "rule_id": None,
                        "disadvantaged": [],
                        "severity": "critical" if category == "illegal" else "medium",
                        "rationale": block.get("title") or "Thêm từ phân loại báo nhầm (triage).",
                        "origin": "frame",
                        "status": "draft",
                    }
                )
            )
            changed_cases.add(contract_id)
        elif typed_decision == "acceptable":
            normalized_quote = normalize_for_match(quote)
            if not any(
                item.category == category
                and item.group == group
                and normalize_for_match(item.anchor) == normalized_quote
                for item in case.manifest.acceptable
            ):
                case.manifest.acceptable.append(
                    Acceptable(anchor=quote, category=typed_category, group=group)
                )
                changed_cases.add(contract_id)
        else:  # false_positive
            pending_fp.setdefault(contract_id, []).append(
                {
                    "quote": quote,
                    "category": category,
                    "group": group,
                    "location": block.get("location", ""),
                    "title": block.get("title", ""),
                }
            )

    for contract_id in sorted(changed_cases):
        save_manifest(case_by_id[contract_id])
    for contract_id in sorted(pending_fp):
        _write_triaged_fp(case_by_id[contract_id], pending_fp[contract_id])


__all__ = ["apply_triage", "write_triage"]
