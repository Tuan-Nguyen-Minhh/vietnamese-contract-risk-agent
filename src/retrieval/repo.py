"""`LawRepo`: truy cập dữ liệu kho luật cho `HybridLawStore` (spec kho luật §8.2, §8.4, §9).

`PgLawRepo` chạy trên Postgres + pgvector; `MemoryLawRepo` cùng hành vi cho test.
Hiệu lực: `effective_from <= on_date` và (`effective_to` rỗng hoặc `on_date <= effective_to`).
Phiên bản điều trả về từ repo không mang `clauses` (bảng chỉ lưu nguyên văn cả điều).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Protocol

import numpy as np
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncEngine

from src.retrieval import tables as t
from src.retrieval.chunking import Chunk
from src.retrieval.models import ArticleVersion, LawSource, _Frozen, slugify_law
from src.retrieval.store import normalize_article, normalize_law


class IndexMeta(_Frozen):
    corpus_hash: str
    embedding_model: str
    dim: int
    tokenizer: str
    chunk_count: int
    synced_at: datetime


class DenseHit(_Frozen):
    chunk_id: str
    version_id: str
    law: str
    article: str


class ChunkRow(_Frozen):
    chunk_id: str
    version_id: str
    law: str
    article: str
    clause: str | None
    embed_text: str
    tokens: list[str]
    effective_from: date
    effective_to: date | None


class LawRepo(Protocol):
    async def meta(self) -> IndexMeta | None: ...

    async def chunk_rows(self) -> list[ChunkRow]: ...

    async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]: ...

    async def count_valid_chunks(self, on_date: date) -> int: ...

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None: ...

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        """Một lần truy vấn cho nhiều `(law, article)`; khóa trả về đã chuẩn hóa."""
        ...


def _valid_on(on_date: date) -> sa.ColumnElement[bool]:
    v = t.law_article_versions.c
    return sa.and_(
        v.effective_from <= on_date,
        sa.or_(v.effective_to.is_(None), on_date <= v.effective_to),
    )


# GUC phiên cho index HNSW (pgvector ≥ 0.8, spec kho luật §8.2). `strict_order` giữ đúng thứ
# tự khoảng cách sau khi iterative scan bỏ các dòng bị lọc ngày/model; `ef_search = 60` cho
# recall@10 bằng quét tuần tự / ef=100 (0.9586) và giữ Index Scan trên Neon.
# Gộp hai set_config vào một câu SELECT để tiết kiệm 1 RTT; KHÔNG nhét vào CTE của truy vấn
# chính dưới AUTOCOMMIT (Postgres có thể chạy CTE sau hnswbeginscan).
HNSW_EF_SEARCH = 60
HNSW_SESSION_SETTINGS: tuple[str, ...] = (
    "SELECT set_config('hnsw.iterative_scan', 'strict_order', true), "
    f"set_config('hnsw.ef_search', '{HNSW_EF_SEARCH}', true)",
)


def dense_search_stmt(
    q: list[float], on_date: date, limit: int
) -> sa.Select[tuple[str, str, str, str]]:
    """Spec §8.2: lọc ngày (và model của index hiện hành) rồi xếp theo khoảng cách cosine."""
    c = t.law_chunks.c
    model = sa.select(t.law_index_meta.c.embedding_model).where(t.law_index_meta.c.id == 1)
    return (
        sa.select(c.id, c.version_id, c.law, c.article)
        .select_from(
            t.law_chunks.join(
                t.law_article_versions,
                t.law_article_versions.c.version_id == c.version_id,
            )
        )
        .where(_valid_on(on_date), c.embedding_model == model.scalar_subquery())
        .order_by(c.embedding.cosine_distance(q))
        .limit(limit)
    )


class PgLawRepo:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        # Truy vấn chỉ đọc 1 câu dùng AUTOCOMMIT để tránh BEGIN/ROLLBACK thừa trên Neon.
        self._ac = engine.execution_options(isolation_level="AUTOCOMMIT")

    async def meta(self) -> IndexMeta | None:
        m = t.law_index_meta.c
        stmt = sa.select(
            m.corpus_hash, m.embedding_model, m.dim, m.tokenizer, m.chunk_count, m.synced_at
        ).where(m.id == 1)
        async with self._ac.connect() as conn:
            row = (await conn.execute(stmt)).one_or_none()
        if row is None:
            return None
        return IndexMeta(
            corpus_hash=row.corpus_hash,
            embedding_model=row.embedding_model,
            dim=row.dim,
            tokenizer=row.tokenizer,
            chunk_count=row.chunk_count,
            synced_at=row.synced_at,
        )

    async def chunk_rows(self) -> list[ChunkRow]:
        c, v = t.law_chunks.c, t.law_article_versions.c
        stmt = (
            sa.select(
                c.id,
                c.version_id,
                c.law,
                c.article,
                c.clause,
                c.embed_text,
                c.tokens,
                v.effective_from,
                v.effective_to,
            )
            .select_from(t.law_chunks.join(t.law_article_versions, v.version_id == c.version_id))
            .order_by(c.id)
        )
        async with self._ac.connect() as conn:
            rows = (await conn.execute(stmt)).all()
        return [
            ChunkRow(
                chunk_id=r.id,
                version_id=r.version_id,
                law=r.law,
                article=r.article,
                clause=r.clause,
                embed_text=r.embed_text,
                tokens=list(r.tokens),
                effective_from=r.effective_from,
                effective_to=r.effective_to,
            )
            for r in rows
        ]

    async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]:
        async with self._engine.connect() as conn:
            for setting in HNSW_SESSION_SETTINGS:
                await conn.execute(sa.text(setting))
            rows = (await conn.execute(dense_search_stmt(q, on_date, limit))).all()
        return [
            DenseHit(chunk_id=r.id, version_id=r.version_id, law=r.law, article=r.article)
            for r in rows
        ]

    async def count_valid_chunks(self, on_date: date) -> int:
        stmt = (
            sa.select(sa.func.count())
            .select_from(
                t.law_chunks.join(
                    t.law_article_versions,
                    t.law_article_versions.c.version_id == t.law_chunks.c.version_id,
                )
            )
            .where(_valid_on(on_date))
        )
        async with self._ac.connect() as conn:
            return int((await conn.execute(stmt)).scalar_one())

    def _version_cols(self) -> list[sa.ColumnElement[object]]:
        v, d = t.law_article_versions.c, t.law_documents.c
        return [
            v.law,
            v.article,
            v.version_id,
            v.title,
            v.text,
            v.effective_from,
            v.effective_to,
            d.doc_type,
            d.name,
            d.short_label,
            d.source_url,
            d.consolidated,
            d.effective_from.label("doc_effective_from"),
        ]

    @staticmethod
    def _row_to_pair(r: Any) -> tuple[ArticleVersion, LawSource]:
        version = ArticleVersion(
            law=r.law,
            article=r.article,
            version_id=r.version_id,
            title=r.title,
            text=r.text,
            effective_from=r.effective_from,
            effective_to=r.effective_to,
        )
        source = LawSource(
            law=r.law,
            slug=slugify_law(r.law),
            doc_type=r.doc_type,
            name=r.name,
            short_label=r.short_label,
            source_url=r.source_url,
            consolidated=r.consolidated,
            effective_from=r.doc_effective_from,
        )
        return version, source

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None:
        got = await self.get_versions([(law, article)], on_date)
        return next(iter(got.values()), None)

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        pairs = list({(normalize_law(law), normalize_article(art)) for law, art in keys})
        if not pairs:
            return {}
        v, d = t.law_article_versions.c, t.law_documents.c
        stmt = (
            sa.select(*self._version_cols())
            .select_from(t.law_article_versions.join(t.law_documents, d.law == v.law))
            .where(sa.tuple_(v.law, v.article).in_(pairs), _valid_on(on_date))
            .order_by(v.law, v.article, v.effective_from.desc())
        )
        async with self._ac.connect() as conn:
            rows = (await conn.execute(stmt)).all()
        out: dict[tuple[str, str], tuple[ArticleVersion, LawSource]] = {}
        for r in rows:
            out.setdefault((r.law, r.article), self._row_to_pair(r))  # hàng đầu = mới nhất
        return out


class MemoryLawRepo:
    """Cùng hành vi `PgLawRepo`; dense = numpy quét toàn bộ (cosine)."""

    def __init__(
        self,
        sources: list[LawSource],
        versions: list[ArticleVersion],
        chunks: list[Chunk],
        tokens: dict[str, list[str]],
        vectors: dict[str, list[float]],
        meta: IndexMeta | None,
        models: dict[str, str] | None = None,
    ) -> None:
        self._sources = {normalize_law(s.law): s for s in sources}
        self._versions = {v.version_id: v for v in versions}
        self._chunks = list(chunks)
        self._tokens = tokens
        self._meta = meta
        # Model embed của từng đoạn (mặc định = model của meta); dense chỉ nhận đoạn khớp meta.
        self._models = models or {}
        mat = np.array([vectors[c.chunk_id] for c in self._chunks], dtype=np.float64)
        norms = np.linalg.norm(mat, axis=1, keepdims=True) if len(mat) else mat
        self._matrix = mat / np.where(norms == 0, 1.0, norms) if len(mat) else mat

    def _valid(self, on_date: date, model: str | None = None) -> list[int]:
        out: list[int] = []
        for i, c in enumerate(self._chunks):
            if (
                model is not None
                and self._models.get(c.chunk_id, self._meta.embedding_model if self._meta else "")
                != model
            ):
                continue
            v = self._versions[c.version_id]
            if v.effective_from <= on_date and (
                v.effective_to is None or on_date <= v.effective_to
            ):
                out.append(i)
        return out

    async def meta(self) -> IndexMeta | None:
        return self._meta

    async def chunk_rows(self) -> list[ChunkRow]:
        rows: list[ChunkRow] = []
        for c in sorted(self._chunks, key=lambda c: c.chunk_id):
            v = self._versions[c.version_id]
            rows.append(
                ChunkRow(
                    chunk_id=c.chunk_id,
                    version_id=c.version_id,
                    law=c.law,
                    article=c.article,
                    clause=c.clause,
                    embed_text=c.embed_text,
                    tokens=list(self._tokens[c.chunk_id]),
                    effective_from=v.effective_from,
                    effective_to=v.effective_to,
                )
            )
        return rows

    async def dense_search(self, q: list[float], on_date: date, limit: int) -> list[DenseHit]:
        if self._meta is None:
            return []
        idx = self._valid(on_date, self._meta.embedding_model)
        if not idx:
            return []
        qv = np.asarray(q, dtype=np.float64)
        norm = np.linalg.norm(qv)
        sims = self._matrix[idx] @ (qv / (norm if norm else 1.0))
        order = np.argsort(-sims, kind="stable")[:limit]
        hits = []
        for o in order:
            c = self._chunks[idx[int(o)]]
            hits.append(
                DenseHit(chunk_id=c.chunk_id, version_id=c.version_id, law=c.law, article=c.article)
            )
        return hits

    async def count_valid_chunks(self, on_date: date) -> int:
        return len(self._valid(on_date))

    async def get_version(
        self, law: str, article: str, on_date: date
    ) -> tuple[ArticleVersion, LawSource] | None:
        law_n, art_n = normalize_law(law), normalize_article(article)
        cands = [
            v
            for v in self._versions.values()
            if normalize_law(v.law) == law_n
            and v.article == art_n
            and v.effective_from <= on_date
            and (v.effective_to is None or on_date <= v.effective_to)
        ]
        source = self._sources.get(law_n)
        if not cands or source is None:
            return None
        best = max(cands, key=lambda v: v.effective_from)
        return best.model_copy(update={"clauses": []}), source

    async def get_versions(
        self, keys: list[tuple[str, str]], on_date: date
    ) -> dict[tuple[str, str], tuple[ArticleVersion, LawSource]]:
        out: dict[tuple[str, str], tuple[ArticleVersion, LawSource]] = {}
        for law, article in {(normalize_law(a), normalize_article(b)) for a, b in keys}:
            got = await self.get_version(law, article, on_date)
            if got is not None:
                out[(law, article)] = got
        return out
