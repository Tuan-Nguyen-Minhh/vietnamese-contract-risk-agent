"""Chia phiên bản điều luật thành đoạn để embed (spec kho luật §8.1)."""

from __future__ import annotations

import hashlib
import re

from src.guardrails.text import nfc
from src.retrieval.models import ArticleVersion, LawSource, _Frozen
from src.retrieval.store import normalize_law


class Chunk(_Frozen):
    chunk_id: str
    version_id: str
    law: str
    article: str
    clause: str | None
    embed_text: str
    content_hash: str


def _make_chunk(
    version: ArticleVersion, label: str, clause: str | None, body: str, model: str
) -> Chunk:
    embed_text = nfc(f"{label} Điều {version.article}. {version.title}\n{body}")
    key = f"{model}\n{version.version_id}\n{clause or ''}\n{embed_text}"
    content_hash = hashlib.sha256(key.encode()).hexdigest()
    return Chunk(
        chunk_id=content_hash[:16],
        version_id=version.version_id,
        law=version.law,
        article=version.article,
        clause=clause,
        embed_text=embed_text,
        content_hash=content_hash,
    )


def _lead_in(version: ArticleVersion) -> str:
    """Các dòng của điều đứng trước khoản đầu tiên (rỗng nếu không có)."""
    marker = re.compile(rf"^{re.escape(version.clauses[0].clause)}\.\s+")
    lines = version.text.split("\n")
    for i, line in enumerate(lines):
        if marker.match(line):
            return "\n".join(lines[:i]).strip()
    return ""


def build_chunks(
    versions: list[ArticleVersion], sources: list[LawSource], model: str
) -> list[Chunk]:
    """Mỗi khoản một đoạn; điều không khoản một đoạn."""
    labels = {normalize_law(s.law): s.short_label for s in sources}
    chunks: list[Chunk] = []
    for v in versions:
        label = labels.get(normalize_law(v.law))
        if label is None:
            raise ValueError(f"Thiếu nguồn cho văn bản {v.law}")
        if v.clauses:
            lead = _lead_in(v)
            for c in v.clauses:
                body = f"{lead}\n{c.text}" if lead else c.text
                chunks.append(_make_chunk(v, label, c.clause, body, model))
        else:
            chunks.append(_make_chunk(v, label, None, v.text, model))
    seen: set[str] = set()
    for ch in chunks:
        if ch.chunk_id in seen:
            raise ValueError(f"Trùng chunk_id: {ch.law} Điều {ch.article}")
        seen.add(ch.chunk_id)
    return chunks
