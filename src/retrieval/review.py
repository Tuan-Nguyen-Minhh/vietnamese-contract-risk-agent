"""Phiếu đối chiếu (spec kho luật): người dùng so nguyên văn với trang nguồn rồi mới duyệt."""

from __future__ import annotations

import random

from src.retrieval.law_numbers import extract_law_number, mentions_law
from src.retrieval.models import (
    ArticleVersion,
    EffectiveFile,
    LawSource,
    Override,
    ParsedLaw,
)
from src.retrieval.store import normalize_law

SAMPLE_SIZE = 10


def _cell(value: object) -> str:
    text = "-" if value is None or value == "" else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _row(*cells: object) -> str:
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def _matches(amendment: str, ov: Override) -> bool:
    number = extract_law_number(amendment)
    return mentions_law(ov.source, number) or mentions_law(ov.reason, number)


def _sample_ids(versions: list[ArticleVersion], seed: int) -> list[str]:
    ids = sorted({v.article for v in versions})
    return sorted(random.Random(seed).sample(ids, min(SAMPLE_SIZE, len(ids))))


def render_review_sheet(
    source: LawSource,
    parsed: ParsedLaw,
    versions: list[ArticleVersion],
    eff: EffectiveFile,
    seed: int,
) -> str:
    lines: list[str] = [f"# Phiếu đối chiếu: {source.law} ({source.name})", ""]

    lines += ["## Số hiệu", "", f"- Số hiệu trong sources.yaml: {source.law}"]
    detected = parsed.detected_law
    lines.append(
        f"- Số hiệu nhận dạng từ văn bản: {detected if detected else '(không nhận dạng được)'}"
    )
    if detected is None:
        lines.append("- CẢNH BÁO: không nhận dạng được số hiệu trong văn bản; phải đối chiếu tay.")
    elif normalize_law(detected) != normalize_law(source.law):
        lines.append(
            f"- CẢNH BÁO: số hiệu trong văn bản ({detected}) khác sources.yaml ({source.law})."
        )
    lines += [
        f"- Nguồn: {source.source_url}",
        "",
        "## Trạng thái cổng đồng bộ",
        "",
        f"- number_confirmed: {str(source.number_confirmed).lower()}",
        f"- reviewed_by: {source.reviewed_by or '(chưa có)'}",
        f"- Số điều đã tách: {len(parsed.articles)}"
        + (
            f" (kỳ vọng {source.expected_articles})" if source.expected_articles is not None else ""
        ),
        "",
        "## Override hiệu lực",
        "",
    ]
    if eff.overrides:
        lines += [
            _row(
                "Điều",
                "effective_from",
                "effective_to",
                "origin",
                "reason",
                "source",
                "reviewed_by",
            ),
            "|---|---|---|---|---|---|---|",
        ]
        for ov in eff.overrides:
            lines.append(
                _row(
                    ov.articles,
                    ov.effective_from,
                    ov.effective_to,
                    ov.origin,
                    ov.reason,
                    ov.source,
                    ov.reviewed_by,
                )
            )
    else:
        lines.append("(không có override)")
    lines.append("")

    lines += ["## Văn bản sửa đổi đã biết", ""]
    if source.known_amendments:
        lines += [_row("Văn bản sửa đổi", "Override tương ứng"), "|---|---|"]
        for amendment in source.known_amendments:
            hits = [
                f"{ov.articles}: {ov.effective_from or ''}..{ov.effective_to or ''}"
                for ov in eff.overrides
                if _matches(amendment, ov)
            ]
            lines.append(_row(amendment, "; ".join(hits) if hits else "(chưa có override)"))
    else:
        lines.append("(không có)")
    lines.append("")

    chosen = _sample_ids(versions, seed)
    by_article: dict[str, ArticleVersion] = {}
    for v in sorted(versions, key=lambda v: v.effective_from):
        by_article[v.article] = v
    lines += [
        f"## {len(chosen)} điều chọn ngẫu nhiên (seed {seed})",
        "",
        "So từng điều với trang nguồn; nguyên văn dưới đây là bản hiệu lực "
        "dựng từ `laws/parsed/` và `laws/effective/` "
        "(điều có `versions` thì lấy văn bản của phiên bản mới nhất).",
        "",
    ]
    for art in chosen:
        v = by_article[art]
        lines += [
            f"#### Điều {v.article}. {v.title}",
            "",
            f"Hiệu lực: {v.effective_from.isoformat()} đến "
            f"{v.effective_to.isoformat() if v.effective_to else '(không giới hạn)'}",
            f"Nguồn: {source.source_url}",
            "",
            v.text,
            "",
        ]
        for c in v.clauses:
            lines += [f"Khoản {c.clause}. {c.text}", ""]
    lines += [
        "## Xác nhận",
        "",
        "- [ ] Đã đối chiếu số hiệu, số điều và các điều mẫu với trang nguồn",
        "- [ ] Đã đối chiếu override hiệu lực với văn bản sửa đổi",
        "",
    ]
    return "\n".join(lines)
