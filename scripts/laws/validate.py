"""Kiểm tra kho luật `laws/`.

Chạy: `uv run python -m scripts.laws.validate [--laws-dir laws]`. Thoát 1 nếu có lỗi.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.retrieval.validate import validate_corpus


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--laws-dir", default="laws", type=Path)
    args = ap.parse_args(argv)
    issues = validate_corpus(args.laws_dir)
    for issue in issues:
        print(issue)
    print(f"{len(issues)} lỗi")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
