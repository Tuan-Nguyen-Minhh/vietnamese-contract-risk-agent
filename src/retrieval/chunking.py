"""Chia phiên bản điều luật thành đoạn để embed (spec kho luật §8.1)."""

from __future__ import annotations

import hashlib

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
    content_hash = hashlib.sha256(f"{model}\n{embed_text}".encode()).hexdigest()
    return Chunk(
        chunk_id=content_hash[:16],
        version_id=version.version_id,
        law=version.law,
        article=version.article,
        clause=clause,
        embed_text=embed_text,
        content_hash=content_hash,
    )


def build_chunks(
    versions: list[ArticleVersion], sources: list[LawSource], model: str
) -> list[Chunk]:
    """Mỗi khoản một đoạn; điều không khoản một đoạn."""
    labels = {normalize_law(s.law): s.short_label for s in sources}
    chunks: list[Chunk] = []
    for v in versions:
        label = labels[normalize_law(v.law)]
        if v.clauses:
            chunks.extend(_make_chunk(v, label, c.clause, c.text, model) for c in v.clauses)
        else:
            chunks.append(_make_chunk(v, label, None, v.text, model))
    return chunks
