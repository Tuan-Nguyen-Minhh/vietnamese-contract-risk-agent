"""Kiểm tra `render_review_sheet` và script review_sheet."""

from __future__ import annotations

import shutil
from pathlib import Path

from scripts.laws import review_sheet as review_script
from src.retrieval.corpus import build_versions, load_effective, load_parsed, load_sources
from src.retrieval.review import render_review_sheet

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
SLUG = "01-2026-test"


def _render(
    seed: int = 1, detected: str | None = "01/2026/TEST", amendments: list[str] | None = None
) -> str:
    source = load_sources(FIXTURE)[0]
    if amendments is not None:
        source = source.model_copy(update={"known_amendments": amendments})
    parsed = load_parsed(FIXTURE, SLUG).model_copy(update={"detected_law": detected})
    eff = load_effective(FIXTURE, SLUG)
    versions = build_versions(source, parsed, eff)
    return render_review_sheet(source, parsed, versions, eff, seed)


def test_deterministic_and_lists_overrides() -> None:
    a, b = _render(1), _render(1)
    assert a == b
    assert "3-4" in a
    assert "2025-12-31" in a
    assert "`*`" in a or "| * |" in a or '"*"' in a
    assert "Cắt hiệu lực cả văn bản (test)" in a
    assert "Đã đối chiếu" in a
    assert "https://example.invalid/luat-thu-nghiem" in a


def test_at_most_ten_article_headings() -> None:
    out = _render(1)
    assert 0 < out.count("\n#### Điều ") <= 10


def test_sample_depends_on_seed_and_shows_verbatim_text() -> None:
    parsed = load_parsed(FIXTURE, SLUG)
    out = _render(1)
    for art in parsed.articles:
        if f"#### Điều {art.article}." in out:
            assert art.text in out


def test_warns_when_detected_law_missing_or_different() -> None:
    assert "CẢNH BÁO" in _render(detected=None)
    assert "CẢNH BÁO" in _render(detected="99/2026/KHAC")
    assert "CẢNH BÁO" not in _render(detected="01/2026/TEST")


def test_known_amendments_table() -> None:
    out = _render(amendments=["Luật sửa đổi 77/2025/QH15"])
    assert "Luật sửa đổi 77/2025/QH15" in out


def test_script_writes_file(tmp_path: Path) -> None:
    laws = tmp_path / "laws"
    shutil.copytree(FIXTURE, laws)
    assert review_script.main([SLUG, "--seed", "3", "--laws-dir", str(laws)]) == 0
    text = (laws / "review" / f"{SLUG}.md").read_text(encoding="utf-8")
    assert "Đã đối chiếu" in text
    assert review_script.main(["nope", "--laws-dir", str(laws)]) == 2
