"""Bảng Postgres của kho luật (spec kho luật §8.4), đăng ký trên `metadata` chung của backend.

`migrations/env.py` import module này để `alembic check` thấy các bảng. Index HNSW trên
`embedding` (spec §8.2): `ix_law_chunks_embedding_hnsw` (migration 0003), tìm kiếm đặt
`hnsw.iterative_scan`/`hnsw.ef_search` theo phiên để lọc ngày vẫn đủ kết quả.
"""

from __future__ import annotations

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from src.storage.tables import metadata

EMBED_DIM = 1024

law_documents = sa.Table(
    "law_documents",
    metadata,
    sa.Column("law", sa.Text(), primary_key=True),
    sa.Column("doc_type", sa.Text(), nullable=False),
    sa.Column("name", sa.Text(), nullable=False),
    sa.Column("short_label", sa.Text(), nullable=False),
    sa.Column("effective_from", sa.Date(), nullable=False),
    sa.Column("source_url", sa.Text(), nullable=False),
    sa.Column("consolidated", sa.Text(), nullable=True),
)

law_article_versions = sa.Table(
    "law_article_versions",
    metadata,
    sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
    sa.Column("law", sa.Text(), nullable=False),
    sa.Column("article", sa.Text(), nullable=False),
    sa.Column("version_id", sa.Text(), nullable=False, unique=True),
    sa.Column("title", sa.Text(), nullable=False),
    sa.Column("text", sa.Text(), nullable=False),
    sa.Column("effective_from", sa.Date(), nullable=False),
    sa.Column("effective_to", sa.Date(), nullable=True),
    sa.UniqueConstraint("law", "article", "effective_from"),
    sa.Index(
        "ix_law_article_versions_law_article_effective_from", "law", "article", "effective_from"
    ),
)

law_chunks = sa.Table(
    "law_chunks",
    metadata,
    sa.Column("id", sa.Text(), primary_key=True),
    sa.Column(
        "version_id",
        sa.Text(),
        sa.ForeignKey("law_article_versions.version_id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("law", sa.Text(), nullable=False),
    sa.Column("article", sa.Text(), nullable=False),
    sa.Column("clause", sa.Text(), nullable=True),
    sa.Column("embed_text", sa.Text(), nullable=False),
    sa.Column("content_hash", sa.Text(), nullable=False, unique=True),
    sa.Column("tokens", sa.ARRAY(sa.Text()), nullable=False),
    sa.Column("embedding", Vector(EMBED_DIM), nullable=False),
    sa.Column("embedding_model", sa.Text(), nullable=False),
    sa.Index("ix_law_chunks_version_id", "version_id"),
    sa.Index(
        "ix_law_chunks_embedding_hnsw",
        "embedding",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    ),
)

law_index_meta = sa.Table(
    "law_index_meta",
    metadata,
    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
    sa.Column("corpus_hash", sa.Text(), nullable=False),
    sa.Column("embedding_model", sa.Text(), nullable=False),
    sa.Column("dim", sa.Integer(), nullable=False),
    sa.Column("tokenizer", sa.Text(), nullable=False),
    sa.Column("chunk_count", sa.Integer(), nullable=False),
    sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("id = 1", name="ck_law_index_meta_single_row"),
)
