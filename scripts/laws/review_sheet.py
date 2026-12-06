"""Ghi phiếu đối chiếu `laws/review/<slug>.md`.

Chạy: `uv run python -m scripts.laws.review_sheet <slug> [--seed N] [--laws-dir laws]`.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from scripts.laws._io import use_utf8_stdout
from src.retrieval.corpus import build_versions, load_effective, load_parsed, load_sources
from src.retrieval.review import render_review_sheet


def main(argv: list[str] | None = None) -> int:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slug")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--laws-dir", default="laws", type=Path)
    args = ap.parse_args(argv)
    laws_dir: Path = args.laws_dir
    source = next((s for s in load_sources(laws_dir) if s.slug == args.slug), None)
    if source is None:
        print(f"Không có '{args.slug}' trong sources.yaml")
        return 2
    parsed = load_parsed(laws_dir, args.slug)
    eff = load_effective(laws_dir, args.slug)
    versions = build_versions(source, parsed, eff)
    text = render_review_sheet(source, parsed, versions, eff, args.seed)
    out = laws_dir / "review" / f"{args.slug}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"Đã ghi {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
