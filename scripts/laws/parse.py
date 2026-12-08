"""Tách `laws/raw/<slug>.docx` hoặc `.html` thành `laws/parsed/<slug>.yaml`.

Có chú thích văn bản hợp nhất thì ghi thêm nháp `laws/effective/<slug>.yaml`.

Chạy: `uv run python -m scripts.laws.parse <slug> [--laws-dir laws]`.
Logic nằm trong `src/retrieval/`; file này chỉ đọc, ghi.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import yaml

from scripts.laws._io import use_utf8_stdout
from src.retrieval.amendments import (
    draft_overrides,
    merge_effective,
    unmatched_footnotes,
)
from src.retrieval.corpus import load_effective, load_sources
from src.retrieval.parse_html import (
    parse_law_docx,
    parse_law_html,
    unmatched_footnotes_docx,
)
from src.retrieval.store import normalize_law


def _write_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def run(slug: str, laws_dir: Path) -> None:
    source = next((s for s in load_sources(laws_dir) if s.slug == slug), None)
    if source is None:
        raise SystemExit(f"Không có '{slug}' trong sources.yaml")
    raw_docx = laws_dir / "raw" / f"{slug}.docx"
    if raw_docx.exists():
        parsed = parse_law_docx(raw_docx, source.law)
    else:
        html = (laws_dir / "raw" / f"{slug}.html").read_text(encoding="utf-8")
        parsed = parse_law_html(html, source.law)
    _write_yaml(laws_dir / "parsed" / f"{slug}.yaml", parsed.model_dump())
    if parsed.notes:
        existing = load_effective(laws_dir, slug)
        if not existing.law:
            existing = existing.model_copy(update={"law": source.law})
        merged = merge_effective(existing, draft_overrides(parsed.notes))
        _write_yaml(laws_dir / "effective" / f"{slug}.yaml", merged.model_dump())
    detected = parsed.detected_law
    same = detected is None or normalize_law(detected) == normalize_law(source.law)
    note = "" if same else f" (CHÚ Ý: văn bản ghi {detected})"
    print(f"{slug}: {len(parsed.articles)} điều, {len(parsed.notes)} chú thích{note}")
    if raw_docx.exists():
        unmatched = unmatched_footnotes_docx(raw_docx)
    else:
        unmatched = unmatched_footnotes(html)
    if unmatched:
        print(f"{len(unmatched)} chú thích không nhận dạng được (cần xem tay):")
        for line in unmatched:
            print(f"  {line}")


def main() -> None:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slug")
    ap.add_argument("--laws-dir", default="laws", type=Path)
    args = ap.parse_args()
    run(args.slug, args.laws_dir)


if __name__ == "__main__":
    main()
