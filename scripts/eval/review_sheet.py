"""Sinh phiếu duyệt nhãn và áp quyết định đã đánh dấu (plan eval Task 10).

Chạy:
- Sinh phiếu: `uv run python -m scripts.eval.review_sheet <contract_id>
  [--root evals/datasets] [--laws laws] [--rules rules] [--out-dir docs/eval/review]
  [--no-engine]`
- Áp quyết định: `uv run python -m scripts.eval.review_sheet --apply <file>
  --reviewer <tên> [--root evals/datasets]`

Mỗi nhãn một khối: id, nhóm, đoạn hợp đồng quanh `anchor` (±200 ký tự), căn cứ
(nguyên văn điều luật), `rationale`, cảnh báo kiểm chéo và dòng `Quyết định:`.
Kiểm chéo chạy rules engine chỉ với dữ kiện do code trích (không LLM) trên
`segment(contract.txt)` — như `run_case` của engine — với mọi chủ đề điều
khoản gán cho mọi điều khoản vì bước này không có metadata của B1.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from datetime import date
from pathlib import Path

from src.agent.cli import build_rules_engine
from src.domain.codes import load_codes
from src.evals.dataset import DATASET_ROOT, ContractCase, Label, load_dataset, save_manifest
from src.guardrails.text import normalize_for_match
from src.retrieval.corpus import load_corpus
from src.retrieval.models import ArticleVersion
from src.retrieval.store import normalize_article, normalize_law
from src.rules_engine.engine import RulesEngine
from src.rules_engine.models import RuleHit
from src.tools.segment_clauses import segment

_DECISION_RE = re.compile(r"\[(x|X)\]\s+(reviewed|rejected)\b")


def _use_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def _law_texts(
    versions: list[ArticleVersion], label: Label, on_date: date
) -> list[str]:
    texts: list[str] = []
    for basis in label.legal_basis:
        law_key = normalize_law(basis.law)
        article_key = normalize_article(basis.article)
        candidates = [
            version
            for version in versions
            if version.law == law_key
            and version.article == article_key
            and version.effective_from <= on_date
            and (version.effective_to is None or on_date <= version.effective_to)
        ]
        if candidates:
            chosen = max(candidates, key=lambda v: v.effective_from)
            texts.append(f"{basis.law} Điều {basis.article}: {chosen.text}")
        else:
            texts.append(
                f"{basis.law} Điều {basis.article}: "
                f"(không có bản còn hiệu lực tại {on_date.isoformat()})"
            )
    return texts


def _excerpt(text: str, anchor: str | None) -> str:
    if anchor is None:
        return "(Nhãn thiếu điều khoản theo checklist, không có anchor.)"
    index = text.find(anchor)
    if index < 0:
        return "(Không tìm thấy anchor nguyên văn trong contract.txt.)"
    start = max(0, index - 200)
    end = min(len(text), index + len(anchor) + 200)
    return " ".join(text[start:end].split())


def _clause_id_for_anchor(case: ContractCase, clauses: list, anchor: str | None) -> str | None:
    if anchor is None:
        return None
    for clause in clauses:
        if anchor in clause.text:
            return clause.id
    needle = normalize_for_match(anchor)
    for clause in clauses:
        if needle and needle in normalize_for_match(clause.text):
            return clause.id
    return None


def _run_engine_hits(engine: RulesEngine, case: ContractCase) -> list[RuleHit]:
    """Chạy engine (chỉ dữ kiện code) trên các điều khoản đã tách từ contract.txt."""
    clauses = segment(case.text)
    codes = load_codes()
    topics = {clause.id: list(codes.clause_topics) for clause in clauses}
    on_date = case.manifest.signed_date or case.manifest.upload_date
    prep = engine.prepare_facts(clauses, topics, case.manifest.contract_type, on_date)
    facts = engine.accept_llm_facts(prep, clauses, [])
    hits: list[RuleHit] = []
    for category in ("illegal", "unfavorable"):
        hits.extend(
            asyncio.run(
                engine.run(clauses, topics, case.manifest.contract_type, on_date, category, facts)
            )
        )
    return hits


def _cross_check_warnings(
    case: ContractCase, clauses: list, hits: list[RuleHit]
) -> tuple[dict[str, list[str]], list[str]]:
    label_clause: dict[str, str | None] = {
        label.id: _clause_id_for_anchor(case, clauses, label.anchor)
        for label in case.manifest.labels
    }
    negative_clause: list[str | None] = [
        _clause_id_for_anchor(case, clauses, negative.anchor)
        for negative in case.manifest.negatives
    ]

    per_label: dict[str, list[str]] = {}
    for label in case.manifest.labels:
        warnings: list[str] = []
        clause_id = label_clause[label.id]
        if label.anchor is None:
            warnings.append(
                "Nhãn thiếu điều khoản (checklist): engine không kiểm được theo anchor."
            )
        elif label.rule_id is not None:
            caught = any(
                hit.rule_id == label.rule_id and hit.clause_id == clause_id for hit in hits
            )
            if not caught:
                warnings.append("Engine không bắt lỗi này")
        if warnings:
            per_label[label.id] = warnings

    def hit_matches_label(hit: RuleHit) -> bool:
        return any(
            label_clause[label.id] == hit.clause_id
            and (label.rule_id is None or label.rule_id == hit.rule_id)
            for label in case.manifest.labels
        )

    def hit_matches_negative(hit: RuleHit) -> bool:
        return any(
            clause_id == hit.clause_id and negative.rule_id == hit.rule_id
            for negative, clause_id in zip(case.manifest.negatives, negative_clause, strict=False)
        )

    global_warnings: list[str] = []
    clause_labels = {clause.id: clause.label for clause in clauses}
    for hit in hits:
        if not hit_matches_label(hit) and not hit_matches_negative(hit):
            location = clause_labels.get(hit.clause_id, hit.clause_id)
            global_warnings.append(
                f"Engine bắt ở chỗ không có nhãn: rule_id={hit.rule_id} tại {location}."
            )
    return per_label, global_warnings


def write_review_sheet(
    case: ContractCase,
    *,
    laws_dir: Path = Path("laws"),
    engine: RulesEngine | None = None,
    out_path: Path | None = None,
) -> Path:
    """Ghi phiếu duyệt nhãn của một hợp đồng; `engine=None` nghĩa là bỏ kiểm chéo."""
    on_date = case.manifest.signed_date or case.manifest.upload_date
    _sources, versions = load_corpus(laws_dir)
    clauses = segment(case.text)

    if engine is not None:
        hits = _run_engine_hits(engine, case)
        per_label, global_warnings = _cross_check_warnings(case, clauses, hits)
    else:
        per_label, global_warnings = {}, []

    lines = [
        f"# Phiếu duyệt nhãn — {case.manifest.id}",
        "",
        "Đánh dấu [x] một lựa chọn ở dòng Quyết định của mỗi nhãn rồi áp bằng "
        "`uv run python -m scripts.eval.review_sheet --apply <file> --reviewer <tên>`.",
        "",
    ]
    if engine is None:
        lines.extend(
            [
                "## Kiểm chéo bằng engine",
                "",
                "Chưa chạy kiểm chéo (engine tắt).",
                "",
            ]
        )
    elif global_warnings:
        lines.append("## Kiểm chéo bằng engine")
        lines.append("")
        for warning in global_warnings:
            lines.append(f"- {warning}")
        lines.append("")

    for label in case.manifest.labels:
        basis_texts = _law_texts(versions, label, on_date)
        lines.extend(
            [
                f"## Nhãn {label.id}",
                f"- id: {label.id}",
                f"- category: {label.category}",
                f"- group: {label.group}",
                f"- rule_id: {label.rule_id or '(không có)'}",
            ]
        )
        if label.anchor is not None:
            lines.append(f"- anchor: {label.anchor}")
        if label.checklist_topic is not None:
            lines.append(f"- checklist_topic: {label.checklist_topic}")
        lines.extend(
            [
                "- Đoạn quanh anchor:",
                f"  > {_excerpt(case.text, label.anchor)}",
                "- Căn cứ:",
            ]
        )
        if basis_texts:
            lines.extend(f"  - {text}" for text in basis_texts)
        else:
            lines.append("  - (Nhãn không có căn cứ pháp lý.)")
        lines.append(f"- rationale: {label.rationale}")
        warnings = per_label.get(label.id, [])
        if warnings:
            lines.append("- Cảnh báo kiểm chéo:")
            lines.extend(f"  - {warning}" for warning in warnings)
        else:
            lines.append("- Cảnh báo kiểm chéo: (không có)")
        lines.append("- disadvantaged: " + (", ".join(label.disadvantaged) or "(rỗng)"))
        lines.append("- severity: " + label.severity)
        lines.append("Quyết định: [ ] reviewed  [ ] rejected  Ghi chú:")
        lines.append("")

    path = out_path or Path("docs/eval/review") / f"{case.manifest.id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    return path


def _parse_decisions(text: str) -> dict[str, str]:
    decisions: dict[str, str] = {}
    current_id: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("- id:"):
            current_id = line.split(":", 1)[1].strip()
        elif line.startswith("Quyết định:") and current_id is not None:
            match = _DECISION_RE.search(line)
            if match:
                decisions[current_id] = match.group(2)
    return decisions


def apply_review_sheet(
    path: Path,
    cases: list[ContractCase],
    reviewer: str,
    *,
    reviewed_on: date | None = None,
) -> None:
    """Đọc dấu `[x]` trong phiếu, ghi `status`/`reviewed_by`/`reviewed_on` vào manifest."""
    decisions = _parse_decisions(path.read_text(encoding="utf-8"))
    on_date = reviewed_on or date.today()

    label_owner: dict[str, ContractCase] = {}
    for case in cases:
        for label in case.manifest.labels:
            label_owner[label.id] = case

    changed: set[str] = set()
    for label_id, status in decisions.items():
        case = label_owner.get(label_id)
        if case is None:
            raise ValueError(f"Không tìm thấy nhãn {label_id!r} trong dataset")
        for label in case.manifest.labels:
            if label.id == label_id:
                label.status = status  # type: ignore[assignment]
                label.reviewed_by = reviewer
                label.reviewed_on = on_date
        changed.add(case.manifest.id)

    by_id = {case.manifest.id: case for case in cases}
    for contract_id in sorted(changed):
        save_manifest(by_id[contract_id])


def main(argv: list[str] | None = None, *, engine: RulesEngine | None = None) -> int:
    _use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("contract_id", nargs="?", default=None, help="Mã hợp đồng cần sinh phiếu.")
    ap.add_argument("--apply", type=Path, default=None, help="Phiếu đã đánh dấu để áp quyết định.")
    ap.add_argument("--reviewer", default=None, help="Tên người duyệt (cho --apply).")
    ap.add_argument("--root", type=Path, default=DATASET_ROOT, help="Gốc dataset eval.")
    ap.add_argument("--laws", type=Path, default=Path("laws"), help="Thư mục kho luật.")
    ap.add_argument("--rules", type=Path, default=Path("rules"), help="Thư mục/file rules.")
    ap.add_argument(
        "--out-dir", type=Path, default=Path("docs/eval/review"), help="Thư mục phiếu duyệt."
    )
    ap.add_argument(
        "--engine",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Chạy kiểm chéo bằng rules engine (mặc định bật; --no-engine tắt).",
    )
    args = ap.parse_args(argv)

    try:
        cases = load_dataset(args.root)
    except Exception as exc:
        print(f"Không nạp được dataset ({type(exc).__name__}).", file=sys.stderr)
        return 1

    if args.apply is not None:
        if not args.reviewer:
            print("--apply cần --reviewer <tên>.", file=sys.stderr)
            return 1
        try:
            apply_review_sheet(args.apply, cases, str(args.reviewer))
        except Exception as exc:
            print(f"Không áp được phiếu ({type(exc).__name__}).", file=sys.stderr)
            return 1
        print(str(args.apply))
        return 0

    if not args.contract_id:
        print("Cần <contract_id> để sinh phiếu hoặc --apply <file>.", file=sys.stderr)
        return 1
    case = next(
        (item for item in cases if item.manifest.id == str(args.contract_id)), None
    )
    if case is None:
        print(f"Không tìm thấy hợp đồng {args.contract_id} trong {args.root}.", file=sys.stderr)
        return 1

    chosen_engine: RulesEngine | None = engine
    if chosen_engine is None and args.engine:
        try:
            chosen_engine = build_rules_engine(args.rules, load_codes())
        except Exception as exc:
            print(f"Không nạp được rules engine ({type(exc).__name__}).", file=sys.stderr)
            return 1
    elif not args.engine:
        chosen_engine = None

    try:
        path = write_review_sheet(
            case,
            laws_dir=args.laws,
            engine=chosen_engine,
            out_path=args.out_dir / f"{case.manifest.id}.md",
        )
    except Exception as exc:
        print(f"Không sinh được phiếu duyệt ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(str(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
