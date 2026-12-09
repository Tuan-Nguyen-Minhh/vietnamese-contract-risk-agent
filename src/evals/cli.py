"""CLI kiểm chứng dataset eval."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.domain.codes import load_codes
from src.evals.dataset import DATASET_ROOT
from src.evals.validate import Issue, validate_dataset


def _render_issue(issue: Issue) -> str:
    level = issue.level.upper()
    contract_id = issue.contract_id if issue.contract_id is not None else "-"
    return f"{level} {contract_id} {issue.code}: {issue.message}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="src.evals.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Kiểm chứng dataset eval")
    validate_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    validate_parser.add_argument("--laws", type=Path, default=Path("laws"))
    validate_parser.add_argument("--rules", type=Path, default=Path("rules"))
    validate_parser.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "validate":
        issues = validate_dataset(
            root=args.root,
            laws_dir=args.laws,
            rules_dir=args.rules,
            codes=load_codes(),
        )
        for issue in issues:
            print(_render_issue(issue))
        has_error = any(issue.level == "error" for issue in issues)
        has_warning = any(issue.level == "warning" for issue in issues)
        return int(has_error or (args.strict and has_warning))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
