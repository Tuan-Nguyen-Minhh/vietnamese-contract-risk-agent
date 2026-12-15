"""Chú thích sửa đổi, bổ sung, bãi bỏ của văn bản hợp nhất -> nháp override hiệu lực.

Định dạng chú thích là định dạng của fixture giả `03-2026-vbhn-test.html`
(định dạng thật của vbpl.vn kiểm ở Task 12).
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Literal

from selectolax.lexbor import LexborHTMLParser

from src.guardrails.text import nfc
from src.retrieval.models import AmendmentNote, EffectiveFile, Override

_BLOCK_TAGS = r"(?:p|div|h[1-6]|li|tr|table|ul|ol|section|article|blockquote)"
_RSC_PUSH_STRING_RE = re.compile(
    r'__next_f\.push\(\s*\[\s*1\s*,\s*("(?:\\.|[^"\\])*")\s*\]\s*\)',
    re.DOTALL,
)
_NOTE_RE = re.compile(
    r"^\[\d+\]\s*Điều\s+(\d+[a-z]*)\s+(được\s+sửa\s+đổi|được\s+bãi\s+bỏ)",
    re.IGNORECASE,
)
_FOOTNOTE_LINE_RE = re.compile(r"^\[\d+\]\s")
_MARKER_RE = re.compile(r"^\s*\[\d+\]\s*$")
_LAW_RE = re.compile(r"\b(\d+/\d{4}/[^\s,;()]+)")
_DATE_RE = re.compile(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", re.IGNORECASE)


def _rsc_content_html(html: str) -> str | None:
    """HTML nội dung trong các chunk RSC Next.js `__next_f.push([1, "..."])` có `prov-article`.

    Trang vbpl.vn (Next.js) không có `<p class="prov-article">` trong HTML thường; toàn văn
    nằm trong chuỗi literal đã escape (`\\u003c`, `\\u003e`, `\\"`, ...) trong `<script>`.
    Trả `None` khi không có chunk nào để giữ nguyên hành vi HTML thường.
    """
    chunks: list[str] = []
    for match in _RSC_PUSH_STRING_RE.finditer(html):
        literal = match.group(1)
        if "prov-article" not in literal:
            continue
        decoded = json.loads(literal)
        if isinstance(decoded, str):
            chunks.append(decoded)
    if not chunks:
        return None
    return "".join(chunks)


def html_to_lines(html: str, *, drop_footnotes: bool) -> list[str]:
    """Văn bản thô: bỏ thẻ, giữ xuống dòng giữa các khối và ở `<br>`, NFC, bỏ dòng rỗng.

    Luôn bỏ `script`, `style` và `<sup>[n]</sup>` (dấu chú thích); `sup` khác giữ chữ.
    `drop_footnotes` bỏ thêm khối
    `.footnotes` và mọi dòng bắt đầu `[n]`.
    Nếu trang nhúng nội dung trong chunk RSC Next.js (`__next_f.push`, `prov-article`),
    trích và giải mã chunk rồi xử lý HTML nội dung; HTML thường không đổi.
    """
    rsc_html = _rsc_content_html(html)
    if rsc_html is not None:
        html = rsc_html
    html = re.sub(r"\s+", " ", html)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    block_re = re.compile(rf"</?{_BLOCK_TAGS}\b[^>]*>", re.IGNORECASE)
    html = block_re.sub(lambda m: "\n" + m.group(0) + "\n", html)
    tree = LexborHTMLParser(html)
    for node in tree.css("script, style"):
        node.decompose()
    for node in tree.css("sup"):
        # Chỉ bỏ dấu chú thích dạng "[n]"; chỉ số mũ thật (m2, 10^6) giữ nguyên chữ.
        if _MARKER_RE.match(node.text()):
            node.decompose()
    if drop_footnotes:
        for node in tree.css(".footnotes, .footnote"):
            node.decompose()
    body = tree.body
    raw = body.text(deep=True, separator="", strip=False) if body is not None else ""
    lines: list[str] = []
    for line in nfc(raw).replace("\xa0", " ").split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if drop_footnotes and _FOOTNOTE_LINE_RE.match(line):
            continue
        lines.append(line)
    return lines


def extract_amendment_notes_from_lines(lines: list[str]) -> list[AmendmentNote]:
    notes: list[AmendmentNote] = []
    for line in lines:
        m = _NOTE_RE.match(line)
        if not m:
            continue
        kind: Literal["amended", "repealed"] = (
            "repealed" if "bãi" in m.group(2).lower() else "amended"
        )
        law_m = _LAW_RE.search(line)
        date_m = _DATE_RE.search(line)
        effective: date | None = None
        if date_m:
            d, mth, y = (int(g) for g in date_m.groups())
            try:
                effective = date(y, mth, d)
            except ValueError:
                effective = None
        notes.append(
            AmendmentNote(
                article=m.group(1).lower(),
                kind=kind,
                amending_law=law_m.group(1).rstrip(".") if law_m else None,
                effective_date=effective,
                raw=line,
            )
        )
    return notes


def extract_amendment_notes(html: str) -> list[AmendmentNote]:
    return extract_amendment_notes_from_lines(html_to_lines(html, drop_footnotes=False))


def unmatched_footnotes_from_lines(lines: list[str]) -> list[str]:
    """Dòng chú thích `[n] ...` không nhận dạng được (không thành override)."""
    return [line for line in lines if _FOOTNOTE_LINE_RE.match(line) and not _NOTE_RE.match(line)]


def unmatched_footnotes(html: str) -> list[str]:
    return unmatched_footnotes_from_lines(html_to_lines(html, drop_footnotes=False))


def draft_overrides(notes: list[AmendmentNote]) -> list[Override]:
    """Nháp override từ chú thích: chưa duyệt, người dùng duyệt ở bước `review`."""
    drafts: list[Override] = []
    for n in notes:
        if n.kind == "amended":
            drafts.append(
                Override(
                    articles=n.article,
                    effective_from=n.effective_date,
                    reason="Điều được sửa đổi, bổ sung (chú thích văn bản hợp nhất)",
                    source=n.raw,
                    origin="vbhn_footnote",
                )
            )
        else:
            end = n.effective_date - timedelta(days=1) if n.effective_date else None
            drafts.append(
                Override(
                    articles=n.article,
                    effective_to=end,
                    reason="Điều bị bãi bỏ (chú thích văn bản hợp nhất)",
                    source=n.raw,
                    origin="vbhn_footnote",
                )
            )
    return drafts


def merge_effective(existing: EffectiveFile, drafts: list[Override]) -> EffectiveFile:
    """Giữ override `manual` và override đã duyệt; thay nháp `vbhn_footnote` chưa duyệt.

    Nháp trùng (điều, nguồn) với override đã duyệt thì bỏ để không sinh bản sao chưa duyệt.
    """
    kept = [o for o in existing.overrides if o.origin == "manual" or o.reviewed_by]
    seen = {(o.articles, o.source) for o in kept}
    fresh = [d for d in drafts if (d.articles, d.source) not in seen]
    return EffectiveFile(law=existing.law, overrides=[*kept, *fresh], versions=existing.versions)
