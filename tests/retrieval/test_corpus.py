"""Kho luật: mô hình, mở rộng khoảng điều, dựng phiên bản, băm (văn bản giả)."""

import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from src.retrieval.corpus import (
    CorpusError,
    build_versions,
    corpus_hash,
    expand_articles,
    load_corpus,
    load_effective,
    load_parsed,
    load_sources,
)
from src.retrieval.models import VersionOverride, slugify_law

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
LAW = "01/2026/TEST"
ND = "02/2026/NĐ-TEST"


@pytest.fixture
def laws_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "laws"
    shutil.copytree(FIXTURE, dst)
    return dst


def _by_article(versions: list, law: str = LAW) -> dict:  # type: ignore[type-arg]
    return {v.article: v for v in versions if v.law == law}


def _build(laws_dir: Path):  # type: ignore[no-untyped-def]
    src = next(s for s in load_sources(laws_dir) if s.law == LAW)
    return src, load_parsed(laws_dir, src.slug), load_effective(laws_dir, src.slug)


def test_expand_articles() -> None:
    av = [str(i) for i in range(1, 400)]
    r = expand_articles("292-319", av)
    assert len(r) == 28 and r[0] == "292" and r[-1] == "319"
    assert expand_articles("5, 7, 10a", av) == ["5", "7", "10a"]
    assert expand_articles("*", ["1", "2"]) == ["1", "2"]
    with pytest.raises(ValueError):
        expand_articles("10a-12", av)


def test_slugify() -> None:
    assert slugify_law("145/2020/NĐ-CP") == "145-2020-nd-cp"
    assert slugify_law("36/2005/QH11") == "36-2005-qh11"


def test_build_versions(laws_dir: Path) -> None:
    v = _by_article(build_versions(*_build(laws_dir)))
    assert set(v) == {"1", "2", "3", "4", "5", "5a"}
    assert v["3"].effective_to == date(2025, 12, 31)
    assert v["5"].effective_from == date(2024, 7, 1)
    assert v["1"].effective_from == date(2020, 1, 1)
    assert v["1"].effective_to == date(2030, 6, 30)
    assert v["1"].version_id == "01/2026/TEST:1:2020-01-01"
    assert len(v["2"].clauses) == 3


def test_override_order_independent(laws_dir: Path) -> None:
    src, parsed, eff = _build(laws_dir)
    rev = eff.model_copy(update={"overrides": list(reversed(eff.overrides))})
    assert build_versions(src, parsed, eff) == build_versions(src, parsed, rev)


def test_load_corpus_gated(laws_dir: Path) -> None:
    _, gated = load_corpus(laws_dir, gated_only=True)
    assert not any(v.law == ND for v in gated)
    assert any(v.law == LAW for v in gated)
    _, everything = load_corpus(laws_dir, gated_only=False)
    assert any(v.law == ND for v in everything)


def test_overlapping_version_raises(laws_dir: Path) -> None:
    src, parsed, eff = _build(laws_dir)
    extra = VersionOverride(
        article="1",
        effective_from=date(2019, 6, 1),
        effective_to=date(2020, 6, 30),
        text="giả",
        source="giả",
    )
    eff2 = eff.model_copy(update={"versions": [extra]})
    with pytest.raises(CorpusError):
        build_versions(src, parsed, eff2)


def test_non_overlapping_version_ok(laws_dir: Path) -> None:
    src, parsed, eff = _build(laws_dir)
    extra = VersionOverride(
        article="1",
        effective_from=date(2019, 6, 1),
        effective_to=date(2019, 12, 31),
        text="giả",
        source="giả",
    )
    eff2 = eff.model_copy(update={"versions": [extra]})
    assert len(build_versions(src, parsed, eff2)) == 7


def test_corpus_hash(laws_dir: Path) -> None:
    h = corpus_hash(laws_dir)
    f = laws_dir / "parsed" / "01-2026-test.yaml"
    raw = f.read_bytes()
    f.write_bytes(raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert corpus_hash(laws_dir) == h
    f.write_bytes(raw.replace("giả".encode(), b"gia", 1))
    assert corpus_hash(laws_dir) != h


def test_sources_yaml_is_list() -> None:
    data = yaml.safe_load((FIXTURE / "sources.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, list)
