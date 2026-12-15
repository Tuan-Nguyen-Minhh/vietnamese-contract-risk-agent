"""Đồng bộ `laws/` vào Postgres (spec kho luật §8.5).

Chỉ văn bản đã qua cổng (§6.1) được ghi. Chỉ embed đoạn có `content_hash` chưa có trong DB;
embed chạy ngoài transaction, mọi ghi nằm trong một transaction. Không xóa rồi ghi lại
`law_article_versions`: `ON DELETE CASCADE` sẽ xóa luôn các đoạn được giữ.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from src.llm.embeddings import EmbeddingClient, estimate_tokens
from src.retrieval import tables as t
from src.retrieval.chunking import Chunk, build_chunks
from src.retrieval.corpus import corpus_hash, load_corpus, load_sources
from src.retrieval.models import ArticleVersion, LawSource
from src.retrieval.store import normalize_law
from src.retrieval.tables import EMBED_DIM
from src.retrieval.tokenize import TOKENIZERS, tokenizer_id
from src.retrieval.validate import Issue, validate_corpus

SkipReason = Literal["number_unconfirmed", "not_reviewed"]

_DELETE_SLICE = 1000

# Ngân sách ký tự cho một request embed. Đo thật trên Cloudflare bge-m3 (2026-12-09):
# giới hạn tổng 60.000 token/request và tiếng Việt có dấu tốn ~1 token/ký tự,
# nên batch 64 đoạn dài vượt mức và bị trả 400. 24.000 ký tự giữ dư địa lớn.
MAX_BATCH_CHARS = 24_000


class SyncAborted(Exception):
    """Kho có lỗi ở văn bản đã qua cổng; dừng trước mọi thao tác DB."""

    def __init__(self, issues: list[Issue]) -> None:
        super().__init__(f"{len(issues)} lỗi validate ở văn bản đã qua cổng")
        self.issues = issues


@dataclass(frozen=True)
class SyncPlan:
    to_embed: list[Chunk]
    keep: list[str]
    to_delete: list[str]


@dataclass(frozen=True)
class SyncReport:
    added: int
    kept: int
    deleted: int
    tokens_embedded: int
    tokens_estimated: int
    synced_laws: list[str]
    skipped_laws: list[tuple[str, SkipReason]] = field(default_factory=list)
    ungated_issues: int = 0
    dry_run: bool = False


def plan_sync(chunks: list[Chunk], existing_hashes: set[str]) -> SyncPlan:
    current = {c.content_hash for c in chunks}
    return SyncPlan(
        to_embed=[c for c in chunks if c.content_hash not in existing_hashes],
        keep=sorted(current & existing_hashes),
        to_delete=sorted(existing_hashes - current),
    )


def _skip_reason(source: LawSource) -> SkipReason:
    return "number_unconfirmed" if not source.number_confirmed else "not_reviewed"


def _split_issues(issues: list[Issue], sources: list[LawSource]) -> tuple[list[Issue], int]:
    """(lỗi chặn đồng bộ, số lỗi của văn bản chưa qua cổng). Lỗi không rõ văn bản vẫn chặn."""
    gated = {normalize_law(s.law) for s in sources if s.gated}
    ungated = {normalize_law(s.law) for s in sources if not s.gated} - gated
    blocking = [i for i in issues if normalize_law(i.law) not in ungated]
    return blocking, len(issues) - len(blocking)


def _batches[T](items: list[T], size: int) -> list[list[T]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _embed_batches(chunks: list[Chunk], batch_size: int) -> list[list[Chunk]]:
    """Chia lô embed theo cả số đoạn và tổng ký tự; đoạn đơn lẻ quá dài đi một mình."""
    batches: list[list[Chunk]] = []
    current: list[Chunk] = []
    current_chars = 0
    for chunk in chunks:
        n_chars = len(chunk.embed_text)
        if current and (len(current) >= batch_size or current_chars + n_chars > MAX_BATCH_CHARS):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(chunk)
        current_chars += n_chars
    if current:
        batches.append(current)
    return batches


async def _read_hashes(engine: AsyncEngine) -> tuple[set[str], str | None]:
    async with engine.connect() as conn:
        rows = await conn.execute(sa.select(t.law_chunks.c.content_hash))
        hashes = {r[0] for r in rows}
        tok = (
            await conn.execute(
                sa.select(t.law_index_meta.c.tokenizer).where(t.law_index_meta.c.id == 1)
            )
        ).scalar_one_or_none()
    return hashes, tok


async def _upsert(
    conn: AsyncConnection, table: sa.Table, key: str, rows: list[dict[str, Any]]
) -> None:
    if not rows:
        return
    stmt = pg_insert(table)
    set_ = {c: stmt.excluded[c] for c in rows[0] if c != key}
    await conn.execute(stmt.on_conflict_do_update(index_elements=[key], set_=set_), rows)


async def _write(
    conn: AsyncConnection,
    sources: list[LawSource],
    versions: list[ArticleVersion],
    plan: SyncPlan,
    vectors: dict[str, list[float]],
    tokens: dict[str, list[str]],
    retokenize: list[Chunk],
    model: str,
    dim: int,
    tokenizer: str,
    corpus_digest: str,
    chunk_count: int,
) -> None:
    await _upsert(
        conn,
        t.law_documents,
        "law",
        [
            {
                "law": normalize_law(s.law),
                "doc_type": s.doc_type,
                "name": s.name,
                "short_label": s.short_label,
                "effective_from": s.effective_from,
                "source_url": s.source_url,
                "consolidated": s.consolidated,
            }
            for s in sources
        ],
    )
    for batch in _batches(versions, 500):
        await _upsert(
            conn,
            t.law_article_versions,
            "version_id",
            [
                {
                    "law": v.law,
                    "article": v.article,
                    "version_id": v.version_id,
                    "title": v.title,
                    "text": v.text,
                    "effective_from": v.effective_from,
                    "effective_to": v.effective_to,
                }
                for v in batch
            ],
        )

    # Xóa văn bản ngoài tập đã qua cổng (kể cả văn bản vừa bị bỏ cổng), rồi xóa tường minh các
    # phiên bản không còn (không có FK từ phiên bản tới văn bản); đoạn của chúng xóa theo cascade
    # từ `law_article_versions`.
    gated_laws = [normalize_law(s.law) for s in sources]
    await conn.execute(sa.delete(t.law_documents).where(t.law_documents.c.law.not_in(gated_laws)))
    keep_ids = {v.version_id for v in versions}
    existing = {r[0] for r in await conn.execute(sa.select(t.law_article_versions.c.version_id))}
    for stale in _batches(sorted(existing - keep_ids), _DELETE_SLICE):
        await conn.execute(
            sa.delete(t.law_article_versions).where(t.law_article_versions.c.version_id.in_(stale))
        )

    for stale_hashes in _batches(plan.to_delete, _DELETE_SLICE):
        await conn.execute(
            sa.delete(t.law_chunks).where(t.law_chunks.c.content_hash.in_(stale_hashes))
        )

    new_rows = [
        {
            "id": c.chunk_id,
            "version_id": c.version_id,
            "law": c.law,
            "article": c.article,
            "clause": c.clause,
            "embed_text": c.embed_text,
            "content_hash": c.content_hash,
            "tokens": tokens[c.chunk_id],
            "embedding": vectors[c.content_hash],
            "embedding_model": model,
        }
        for c in plan.to_embed
    ]
    for batch_rows in _batches(new_rows, 200):
        await conn.execute(
            pg_insert(t.law_chunks).on_conflict_do_nothing(index_elements=["content_hash"]),
            batch_rows,
        )

    if retokenize:
        await conn.execute(
            sa.update(t.law_chunks)
            .where(t.law_chunks.c.id == sa.bindparam("b_id"))
            .values(tokens=sa.bindparam("b_tokens")),
            [{"b_id": c.chunk_id, "b_tokens": tokens[c.chunk_id]} for c in retokenize],
        )

    meta = {
        "corpus_hash": corpus_digest,
        "embedding_model": model,
        "dim": dim,
        "tokenizer": tokenizer,
        "chunk_count": chunk_count,
        "synced_at": datetime.now(UTC),
    }
    stmt = pg_insert(t.law_index_meta).values(id=1, **meta)
    await conn.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=meta))


async def sync_corpus(
    engine: AsyncEngine,
    laws_dir: Path,
    embedder: EmbeddingClient,
    tokenizer: str,
    *,
    dry_run: bool = False,
    batch_size: int = 64,
) -> SyncReport:
    if embedder.dim != EMBED_DIM:
        raise ValueError(
            f"embedder.dim={embedder.dim} khác EMBED_DIM={EMBED_DIM} của cột vector; chưa embed gì"
        )
    all_sources = load_sources(laws_dir)
    blocking, ungated_issues = _split_issues(validate_corpus(laws_dir), all_sources)
    if blocking:
        raise SyncAborted(blocking)

    skipped = [(s.law, _skip_reason(s)) for s in all_sources if not s.gated]
    sources, versions = load_corpus(laws_dir, gated_only=True)
    digest = corpus_hash(laws_dir)  # tính cùng lúc đọc kho, trước khi embed (có thể kéo dài)
    chunks = build_chunks(versions, sources, embedder.model)
    tokenize = TOKENIZERS[tokenizer]
    stored_tokenizer = tokenizer_id(tokenizer)

    existing, meta_tokenizer = await _read_hashes(engine)
    plan = plan_sync(chunks, existing)
    batches = _embed_batches(plan.to_embed, batch_size)
    estimated = sum(estimate_tokens([c.embed_text for c in b]) for b in batches)
    base: dict[str, Any] = {
        "added": len(plan.to_embed),
        "kept": len(plan.keep),
        "deleted": len(plan.to_delete),
        "tokens_estimated": estimated,
        "synced_laws": [s.law for s in sources],
        "skipped_laws": skipped,
        "ungated_issues": ungated_issues,
    }
    if dry_run:
        return SyncReport(tokens_embedded=0, dry_run=True, **base)

    # Embed ngoài transaction; một lô lỗi thì ném, chưa ghi gì.
    vectors: dict[str, list[float]] = {}
    for batch in batches:
        vecs = await embedder.embed("retrieval.index", [c.embed_text for c in batch])
        if len(vecs) != len(batch):
            raise ValueError("embedding trả sai số vector")
        for c, v in zip(batch, vecs, strict=True):
            vectors[c.content_hash] = v

    kept = set(plan.keep)
    retokenize = (
        [c for c in chunks if c.content_hash in kept]
        if meta_tokenizer is not None and meta_tokenizer != stored_tokenizer
        else []
    )
    tokens = {c.chunk_id: tokenize(c.embed_text) for c in [*plan.to_embed, *retokenize]}
    async with engine.begin() as conn:
        await _write(
            conn,
            sources,
            versions,
            plan,
            vectors,
            tokens,
            retokenize,
            embedder.model,
            embedder.dim,
            stored_tokenizer,
            digest,
            len(chunks),
        )
    return SyncReport(tokens_embedded=estimated, **base)
