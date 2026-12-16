"""Nạp `laws/` (YAML là nguồn sự thật) và dựng phiên bản điều luật có khoảng hiệu lực."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from src.guardrails.text import nfc
from src.retrieval.models import (
    ArticleVersion,
    EffectiveFile,
    LawSource,
    ParsedLaw,
    make_version_id,
)
from src.retrieval.store import normalize_article, normalize_law


class CorpusError(Exception):
    """Dữ liệu kho luật không hợp lệ (ví dụ hai phiên bản cùng điều chồng khoảng)."""


def expand_articles(spec: str, available: list[str]) -> list[str]:
    """`"301"`, `"292-319"` (chỉ số thuần), `"5, 7, 10a"`, `"*"` (toàn bộ `available`)."""
    spec = nfc(spec).strip()
    if spec == "*":
        return list(available)
    result: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, _, hi = (p.strip() for p in part.partition("-"))
            if not (lo.isdigit() and hi.isdigit()):
                raise ValueError(f"Khoảng điều chỉ nhận số thuần: {part!r}")
            if int(lo) > int(hi):
                raise ValueError(f"Khoảng điều ngược: {part!r}")
            result.extend(str(i) for i in range(int(lo), int(hi) + 1))
        else:
            result.append(normalize_article(part))
    return result


def _read_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_sources(laws_dir: Path) -> list[LawSource]:
    data = _read_yaml(laws_dir / "sources.yaml") or []
    return [LawSource.model_validate(item) for item in data]


def load_parsed(laws_dir: Path, slug: str) -> ParsedLaw:
    return ParsedLaw.model_validate(_read_yaml(laws_dir / "parsed" / f"{slug}.yaml"))


def load_effective(laws_dir: Path, slug: str) -> EffectiveFile:
    path = laws_dir / "effective" / f"{slug}.yaml"
    if not path.exists():
        return EffectiveFile(law="")
    return EffectiveFile.model_validate(_read_yaml(path))


def build_versions(
    source: LawSource, parsed: ParsedLaw, eff: EffectiveFile
) -> list[ArticleVersion]:
    law = normalize_law(source.law)
    available = [normalize_article(a.article) for a in parsed.articles]
    starts: dict[str, list[date]] = {a: [source.effective_from] for a in available}
    ends: dict[str, list[date]] = {a: [] for a in available}
    for ov in eff.overrides:
        if ov.effective_from is None and ov.effective_to is None:
            continue  # validate báo
        for art in expand_articles(ov.articles, available):
            if art not in starts:
                continue
            if ov.effective_from is not None:
                starts[art].append(ov.effective_from)
            if ov.effective_to is not None:
                ends[art].append(ov.effective_to)

    # Gộp override theo spec kho luật §6.3: effective_from muộn nhất,
    # effective_to sớm nhất (min) — mỗi override chỉ thu hẹp khoảng hiệu lực.
    # Hệ quả: override Chương VII 292-319 → 2027-12-31 của 36/2005/QH11 không
    # kéo dài Điều 301 qua mốc cắt toàn văn bản 2027-06-30; override chương chỉ
    # còn đúng khi mốc cắt toàn văn bản được thay bằng ngoại lệ từng điều.
    versions: list[ArticleVersion] = []
    for pa in parsed.articles:
        art = normalize_article(pa.article)
        start = max(starts[art])
        versions.append(
            ArticleVersion(
                law=law,
                article=art,
                version_id=make_version_id(law, art, start),
                title=nfc(pa.title),
                text=nfc(pa.text),
                clauses=pa.clauses,
                effective_from=start,
                effective_to=min(ends[art]) if ends[art] else None,
            )
        )
    for vo in eff.versions:
        art = normalize_article(vo.article)
        first = next((p for p in parsed.articles if normalize_article(p.article) == art), None)
        versions.append(
            ArticleVersion(
                law=law,
                article=art,
                version_id=make_version_id(law, art, vo.effective_from),
                title=nfc(first.title) if first else "",
                text=nfc(vo.text),
                clauses=[],
                effective_from=vo.effective_from,
                effective_to=vo.effective_to,
            )
        )
    _check_overlaps(versions)
    return versions


def _check_overlaps(versions: list[ArticleVersion]) -> None:
    by_article: dict[tuple[str, str], list[ArticleVersion]] = {}
    for v in versions:
        by_article.setdefault((v.law, v.article), []).append(v)
    for (law, art), group in by_article.items():
        group.sort(key=lambda v: v.effective_from)
        for prev, nxt in zip(group, group[1:], strict=False):
            if prev.effective_to is None or nxt.effective_from <= prev.effective_to:
                raise CorpusError(f"Phiên bản chồng khoảng: {law} Điều {art}")


def load_corpus(
    laws_dir: Path, gated_only: bool = False
) -> tuple[list[LawSource], list[ArticleVersion]]:
    sources: list[LawSource] = []
    versions: list[ArticleVersion] = []
    for source in load_sources(laws_dir):
        if gated_only and not source.gated:
            continue
        sources.append(source)
        parsed = load_parsed(laws_dir, source.slug)
        eff = load_effective(laws_dir, source.slug)
        versions.extend(build_versions(source, parsed, eff))
    return sources, versions


def corpus_hash(laws_dir: Path) -> str:
    """SHA-256 trên `sources.yaml`, `parsed/*.yaml`, `effective/*.yaml` (bỏ khác biệt CRLF)."""
    files = [laws_dir / "sources.yaml"]
    for sub in ("parsed", "effective"):
        files.extend(sorted((laws_dir / sub).glob("*.yaml")))
    files = sorted(f for f in files if f.exists())
    h = hashlib.sha256()
    for f in files:
        h.update(f.relative_to(laws_dir).as_posix().encode("utf-8") + b"\0")
        h.update(f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()
