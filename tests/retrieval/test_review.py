"""Kiểm tra `render_review_sheet` và script review_sheet."""

from __future__ import annotations

import random
import re
import shutil
from datetime import date
from pathlib import Path

from scripts.laws import review_sheet as review_script
from src.retrieval.corpus import build_versions, load_effective, load_parsed, load_sources
from src.retrieval.models import (
    ArticleVersion,
    EffectiveFile,
    LawSource,
    Override,
    ParsedLaw,
)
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


def _many(n: int = 25) -> tuple[LawSource, ParsedLaw, list[ArticleVersion], EffectiveFile]:
    source = load_sources(FIXTURE)[0]
    versions = [
        ArticleVersion(
            law=source.law,
            article=str(i),
            version_id=f"{source.law}:{i}:2020-01-01",
            title=f"Điều giả {i}",
            text=f"Nội dung giả {i}.",
            effective_from=date(2020, 1, 1),
        )
        for i in range(1, n + 1)
    ]
    parsed = ParsedLaw(law=source.law, detected_law=source.law, articles=[])
    return source, parsed, versions, EffectiveFile(law=source.law)


def _headings(out: str) -> set[str]:
    return set(re.findall(r"^#### Điều (\d+)\.", out, re.MULTILINE))


def test_sampling_takes_exactly_ten_by_seed() -> None:
    source, parsed, versions, eff = _many()
    out1 = render_review_sheet(source, parsed, versions, eff, 1)
    assert len(_headings(out1)) == 10
    assert _headings(out1) == _headings(render_review_sheet(source, parsed, versions, eff, 1))
    assert _headings(out1) != _headings(render_review_sheet(source, parsed, versions, eff, 2))
    ids = sorted({v.article for v in versions})
    assert _headings(out1) == set(random.Random(1).sample(ids, 10))
    assert "Nội dung giả" in out1


def test_small_corpus_lists_all_articles_verbatim() -> None:
    parsed = load_parsed(FIXTURE, SLUG)
    out = _render(1)
    for art in parsed.articles:
        assert f"#### Điều {art.article}." in out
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


def _amend_table(amendment: str, ov_source: str, ov_reason: str = "lý do") -> str:
    source, parsed, versions, _ = _many(3)
    source = source.model_copy(update={"known_amendments": [amendment]})
    eff = EffectiveFile(
        law=source.law,
        overrides=[
            Override(
                articles="1", effective_to=date(2026, 1, 1), reason=ov_reason, source=ov_source
            )
        ],
    )
    return render_review_sheet(source, parsed, versions, eff, 1)


def test_amendment_near_miss_number_not_matched() -> None:
    out = _amend_table("7/2025/QH15", "Luật 17/2025/QH15 sửa đổi")
    assert "(chưa có override)" in out


def test_amendment_number_embedded_in_longer_text_matched() -> None:
    out = _amend_table("77/2025/QH15", "VBHN 01/2026, chú thích 77/2025/QH15")
    assert "(chưa có override)" not in out
    out = _amend_table("Luật 77/2025/QH15", "x", "theo 77/2025/QH15 sửa đổi")
    assert "(chưa có override)" not in out
