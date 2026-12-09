"""Đồng bộ `laws/` vào Postgres (spec kho luật §8.5).

Chạy: `uv run python -m scripts.laws.sync_db [--laws-dir laws] [--tokenizer syllable_bigram]
[--dry-run] [--config config/llm.yaml]`. Đọc `DATABASE_URL` và khối `embeddings` của
`config/llm.yaml` (model để băm đoạn; không `--dry-run` thì còn cần khóa API và
`CLOUDFLARE_ACCOUNT_ID`). `--dry-run` chỉ in, không embed, không ghi.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncEngine

from scripts.laws._io import use_utf8_stdout
from src.agent.trace import MemoryTraceSink
from src.llm.config import EmbeddingConfig, load_llm_config
from src.llm.embeddings import EmbeddingClient, OpenAICompatEmbeddingClient
from src.quota.usage import PostgresUsageStore
from src.retrieval.sync import SyncAborted, SyncReport, sync_corpus
from src.retrieval.tables import EMBED_DIM
from src.retrieval.tokenize import TOKENIZERS, TokenizerUnavailable
from src.storage.postgres import make_engine

EngineFactory = Callable[[str], AsyncEngine]
EmbedderFactory = Callable[[EmbeddingConfig, AsyncEngine, bool], EmbeddingClient]


class _ModelOnlyEmbedder:
    """Chỉ mang tên model và số chiều (dry-run không gọi embedding)."""

    def __init__(self, model: str, dim: int) -> None:
        self.model = model
        self.dim = dim

    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("dry-run không được gọi embedding")


# Lập chỉ mục embed batch dài (64 đoạn/lần) nên cần timeout lớn hơn hẳn đường truy vấn
# (mặc định 3 giây ở src/llm/embeddings.py, để lỗi thì lùi về BM25 ngay).
INDEX_TIMEOUT_S = 60.0


def _default_embedder(cfg: EmbeddingConfig, engine: AsyncEngine, dry_run: bool) -> EmbeddingClient:
    if dry_run:
        by_name = {p.name: p for p in cfg.providers}
        return _ModelOnlyEmbedder(by_name[cfg.routes["retrieval.index"][0]].model, EMBED_DIM)
    return OpenAICompatEmbeddingClient(
        cfg, PostgresUsageStore(engine), MemoryTraceSink(), timeout_s=INDEX_TIMEOUT_S
    )


def format_report(r: SyncReport) -> str:
    skipped = ", ".join(f"{law} ({why})" for law, why in r.skipped_laws) or "-"
    mode = "DRY-RUN " if r.dry_run else ""
    return (
        f"{mode}đồng bộ {len(r.synced_laws)} văn bản ({', '.join(r.synced_laws) or '-'}); "
        f"bỏ qua: {skipped}; đoạn thêm {r.added}, giữ {r.kept}, xóa {r.deleted}; "
        f"token embed {r.tokens_embedded}, ước lượng {r.tokens_estimated}; "
        f"lỗi validate văn bản chưa qua cổng {r.ungated_issues}"
    )


def main(
    argv: list[str] | None = None,
    *,
    engine_factory: EngineFactory = make_engine,
    embedder_factory: EmbedderFactory = _default_embedder,
) -> int:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--laws-dir", default="laws", type=Path)
    ap.add_argument("--tokenizer", default="syllable_bigram", choices=sorted(TOKENIZERS))
    ap.add_argument("--config", default="config/llm.yaml", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("Thiếu DATABASE_URL (đặt trong .env)", file=sys.stderr)
        return 1
    if not args.config.exists():
        print(f"Không tìm thấy {args.config} (chép từ config/llm.example.yaml)", file=sys.stderr)
        return 1
    cfg = load_llm_config(args.config)
    if cfg.embeddings is None:
        print(f"{args.config} thiếu khối embeddings", file=sys.stderr)
        return 1
    if not (args.laws_dir / "sources.yaml").exists():
        print(f"Không tìm thấy {args.laws_dir / 'sources.yaml'}", file=sys.stderr)
        return 1

    async def run() -> SyncReport:
        engine = engine_factory(url)
        try:
            embedder = embedder_factory(cfg.embeddings, engine, args.dry_run)  # type: ignore[arg-type]
            return await sync_corpus(
                engine, args.laws_dir, embedder, args.tokenizer, dry_run=args.dry_run
            )
        finally:
            await engine.dispose()

    try:
        report = asyncio.run(run())
    except SyncAborted as exc:
        for issue in exc.issues:
            print(issue, file=sys.stderr)
        print(f"Dừng đồng bộ: {exc}", file=sys.stderr)
        return 1
    except TokenizerUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
