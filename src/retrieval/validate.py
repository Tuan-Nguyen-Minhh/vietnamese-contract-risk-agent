"""Kiểm tra kho luật `laws/`: số điều, nguyên văn, override, hiệu lực. Không đụng mạng, DB."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.guardrails.text import nfc
from src.retrieval.corpus import (
    CorpusError,
    build_versions,
    expand_articles,
    load_effective,
    load_parsed,
    load_sources,
)
from src.retrieval.models import EffectiveFile, LawSource, ParsedLaw, slugify_law
from src.retrieval.store import normalize_article, normalize_law


@dataclass(frozen=True)
class Issue:
    code: str
    law: str
    article: str | None
    detail: str

    def __str__(self) -> str:
        where = f"{self.law} Điều {self.article}" if self.article else self.law
        return f"[{self.code}] {where}: {self.detail}"


def _check_parsed(source: LawSource, parsed: ParsedLaw) -> list[Issue]:
    law = source.law
    out: list[Issue] = []
    seen: set[str] = set()
    numbers: set[int] = set()
    for pa in parsed.articles:
        art = normalize_article(pa.article)
        if art in seen:
            out.append(Issue("numbering_duplicate", law, art, "số điều trùng"))
        seen.add(art)
        if art.isdigit():
            numbers.add(int(art))
        texts = [pa.title, pa.text, *(c.text for c in pa.clauses)]
        if not pa.text.strip():
            out.append(Issue("empty_text", law, art, "nguyên văn rỗng"))
        if any("�" in t for t in texts):
            out.append(Issue("replacement_char", law, art, "có ký tự thay thế U+FFFD"))
        if any(nfc(t) != t for t in texts):
            out.append(Issue("not_nfc", law, art, "văn bản không ở dạng NFC"))
    if numbers:
        for n in range(1, max(numbers) + 1):
            if n not in numbers:
                out.append(Issue("numbering_gap", law, str(n), "thiếu số điều liên tục từ 1"))
    expected = source.expected_articles
    if expected is not None and expected != len(parsed.articles):
        out.append(
            Issue(
                "article_count",
                law,
                None,
                f"expected_articles={expected}, thực tế {len(parsed.articles)}",
            )
        )
    return out


def _missing_articles(spec: str, available: set[str]) -> list[str]:
    """Điều trong `spec` không có trong `available`.

    Điều đơn liệt kê: báo từng điều thiếu. Khoảng `a-b`: chỉ báo khi KHÔNG số nào
    trong khoảng tồn tại. `"*"` không bao giờ thiếu. Spec sai cú pháp ném `ValueError`.
    """
    if spec.strip() == "*":
        return []
    missing: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        arts = expand_articles(part, [])
        if "-" in part:
            if not any(a in available for a in arts):
                missing.append(part)
        else:
            missing.extend(a for a in arts if a not in available)
    return missing


def _mentions(text: str, number: str) -> bool:
    """`number` xuất hiện trọn vẹn trong `text` (không dính vào số hiệu dài hơn)."""
    return re.search(rf"(?<![\w/]){re.escape(number)}(?![\w/])", text) is not None


def _check_overrides(source: LawSource, parsed: ParsedLaw, eff: EffectiveFile) -> list[Issue]:
    law = source.law
    out: list[Issue] = []
    available = {normalize_article(a.article) for a in parsed.articles}
    for ov in eff.overrides:
        label = ov.articles
        try:
            missing = _missing_articles(ov.articles, available)
        except ValueError as e:
            out.append(Issue("override_unknown_article", law, label, str(e)))
            missing = []
        for art in missing:
            out.append(Issue("override_unknown_article", law, art, "override trỏ điều không có"))
        if not ov.reason.strip():
            out.append(Issue("override_missing_reason", law, label, "thiếu reason"))
        if not ov.source.strip():
            out.append(Issue("override_missing_source", law, label, "thiếu source"))
        if ov.effective_from is None and ov.effective_to is None:
            out.append(
                Issue("override_incomplete", law, label, "không có effective_from lẫn effective_to")
            )
        if source.reviewed_by and not ov.reviewed_by:
            out.append(Issue("unreviewed_override", law, label, "override chưa có reviewed_by"))

    has_floor = any(
        ov.articles.strip() == "*" and ov.effective_from is not None for ov in eff.overrides
    )
    if not has_floor:
        sources_text = " ".join(normalize_law(ov.source) for ov in eff.overrides)
        for amend in source.known_amendments:
            if not _mentions(sources_text, normalize_law(amend)):
                out.append(
                    Issue(
                        "amendment_unaccounted",
                        law,
                        None,
                        f"{amend} không có trong source của override nào, không có ngày sàn",
                    )
                )
    return out


def _check_versions(source: LawSource, parsed: ParsedLaw, eff: EffectiveFile) -> list[Issue]:
    try:
        versions = build_versions(source, parsed, eff)
    except CorpusError as e:
        return [Issue("version_overlap", source.law, None, str(e))]
    except ValueError:
        return []  # spec sai cú pháp đã báo ở _check_overrides
    return [
        Issue(
            "empty_range",
            source.law,
            v.article,
            f"effective_to {v.effective_to} sớm hơn effective_from {v.effective_from}",
        )
        for v in versions
        if v.effective_to is not None and v.effective_to < v.effective_from
    ]


def validate_corpus(laws_dir: Path) -> list[Issue]:
    """Trả mọi lỗi tìm được (không dừng ở lỗi đầu). Rỗng nghĩa là kho sạch."""
    out: list[Issue] = []
    sources = load_sources(laws_dir)
    seen_law: set[str] = set()
    seen_slug: set[str] = set()
    for source in sources:
        law_key = normalize_law(source.law)
        if law_key in seen_law or source.slug in seen_slug:
            out.append(
                Issue("duplicate_source", source.law, None, f"trùng law hoặc slug {source.slug}")
            )
        seen_law.add(law_key)
        seen_slug.add(source.slug)
        if source.slug != slugify_law(source.law):
            out.append(
                Issue(
                    "slug_mismatch",
                    source.law,
                    None,
                    f"slug {source.slug!r}, mong đợi {slugify_law(source.law)!r}",
                )
            )
        path = laws_dir / "parsed" / f"{source.slug}.yaml"
        if not path.exists():
            out.append(Issue("parsed_missing", source.law, None, f"không có {path.name}"))
            continue
        parsed = load_parsed(laws_dir, source.slug)
        eff = load_effective(laws_dir, source.slug)
        if normalize_law(parsed.law) != normalize_law(source.law):
            out.append(Issue("law_mismatch", source.law, None, f"parsed.law = {parsed.law}"))
        if eff.law and normalize_law(eff.law) != normalize_law(source.law):
            out.append(Issue("law_mismatch", source.law, None, f"effective.law = {eff.law}"))
        out.extend(_check_parsed(source, parsed))
        out.extend(_check_overrides(source, parsed, eff))
        out.extend(_check_versions(source, parsed, eff))
    return out
