"""`HybridLawStore`: BM25 trong RAM + dense qua `LawRepo`, gộp RRF (spec kho luật §9).

Mọi trạng thái của một lần tìm kiếm nằm trong một `_Snapshot` bất biến, gán một lần khi nạp lại,
nên tìm kiếm chạy song song với nạp lại luôn thấy trọn một bản. Truy vấn không bao giờ vào log
hay trace; chỉ ghi số liệu.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import date
from typing import Literal, NamedTuple

from sqlalchemy.exc import SQLAlchemyError

from src.agent.context import AgentError
from src.agent.trace import TraceSink
from src.guardrails.text import nfc
from src.llm.embeddings import EmbeddingClient, EmbeddingUnavailable
from src.retrieval.bm25 import BM25Index
from src.retrieval.fusion import aggregate_articles, rrf
from src.retrieval.repo import ChunkRow, IndexMeta, LawRepo
from src.retrieval.store import PREFER_BONUS, Article, ArticleHit
from src.retrieval.tokenize import TOKENIZERS, Tokenizer, TokenizerUnavailable

logger = logging.getLogger(__name__)

LawStoreStatus = Literal["ok", "empty", "bm25_only"]

BRANCH_LIMIT = 50
RRF_K = 60
SNIPPET_CHARS = 300
CACHE_SIZE = 512
RELOAD_CHECK_S = 60.0
RETRIEVAL_PURPOSE = "retrieval.query"

_DB_ERRORS = (SQLAlchemyError, OSError)


class _Snapshot(NamedTuple):
    bm25: BM25Index | None
    chunk_meta: dict[str, ChunkRow]
    chunk_dates: list[tuple[str, date, date | None]]
    tokenize: Tokenizer
    meta: IndexMeta | None
    status: LawStoreStatus


_EMPTY = _Snapshot(None, {}, [], TOKENIZERS["syllable_bigram"], None, "empty")
_Mode = Literal["hybrid", "bm25_only", "empty"]


def _unavailable() -> AgentError:
    return AgentError(
        code="law_store_unavailable", message="Không truy cập được kho luật", retryable=True
    )


def _snippet(embed_text: str) -> str:
    """Phần thân của đoạn (sau dòng tiêu đề `... Điều N. Tiêu đề`), cắt 300 ký tự."""
    _, sep, body = embed_text.partition("\n")
    return (body if sep else embed_text).strip()[:SNIPPET_CHARS]


class HybridLawStore:
    def __init__(
        self,
        repo: LawRepo,
        embedder: EmbeddingClient | None,
        trace: TraceSink,
        clock: Callable[[], float] = time.monotonic,
        prefer_bonus: float = PREFER_BONUS,
    ) -> None:
        self._repo = repo
        self._embedder = embedder
        self._trace = trace
        self._clock = clock
        self._prefer_bonus = prefer_bonus
        self._snap: _Snapshot = _EMPTY
        self._last_check = clock()
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._reload_lock = asyncio.Lock()

    @property
    def status(self) -> LawStoreStatus:
        return self._snap.status

    def _install(self, snap: _Snapshot) -> None:
        """Gán bản mới một lần; xóa cache vector cùng lúc (model có thể đã đổi)."""
        self._snap = snap
        self._cache.clear()

    async def start(self) -> None:
        async with self._reload_lock:
            try:
                meta = await self._repo.meta()
                snap = await self._build(meta)
            except _DB_ERRORS as exc:
                logger.error("law store start failed: %s", type(exc).__name__)
                raise _unavailable() from exc
            self._install(snap)
            self._last_check = self._clock()
        if snap.status == "empty":
            logger.error("law store empty")

    async def _build(self, meta: IndexMeta | None) -> _Snapshot:
        """Dựng bản mới ngoài `self._snap`; caller gán một lần."""
        if meta is None or meta.chunk_count == 0:
            return _EMPTY._replace(meta=meta)
        tokenize = TOKENIZERS.get(meta.tokenizer)
        try:
            if tokenize is None:
                raise TokenizerUnavailable(meta.tokenizer)
            tokenize("thử")
        except TokenizerUnavailable:
            logger.error("law index tokenizer unavailable: tokenizer=%s", meta.tokenizer)
            return _EMPTY._replace(meta=meta)
        status: LawStoreStatus = "ok"
        if self._embedder is None:
            status = "bm25_only"
            logger.error("law store has no embedder: bm25 only")
        elif meta.embedding_model != self._embedder.model or meta.dim != self._embedder.dim:
            status = "bm25_only"
            logger.error(
                "law index embedding mismatch: index_model=%s index_dim=%d",
                meta.embedding_model,
                meta.dim,
            )
        rows = await self._repo.chunk_rows()
        bm25 = await asyncio.to_thread(BM25Index.build, [(r.chunk_id, r.tokens) for r in rows])
        return _Snapshot(
            bm25=bm25,
            chunk_meta={r.chunk_id: r for r in rows},
            chunk_dates=[(r.chunk_id, r.effective_from, r.effective_to) for r in rows],
            tokenize=tokenize,
            meta=meta,
            status=status,
        )

    async def _maybe_reload(self) -> None:
        now = self._clock()
        if now - self._last_check < RELOAD_CHECK_S:
            return
        self._last_check = now
        async with self._reload_lock:
            try:
                meta = await self._repo.meta()
                if meta == self._snap.meta:
                    return
                new = await self._build(meta)
            except _DB_ERRORS as exc:
                logger.error("law index reload failed: %s", type(exc).__name__)
                return  # giữ bản cũ; lời gọi DB kế tiếp sẽ báo lỗi nếu DB thật sự hỏng
            self._install(new)
        logger.info("law index reloaded: status=%s", new.status)

    async def _query_vector(self, query: str) -> list[float]:
        assert self._embedder is not None
        key = hashlib.sha256(query.encode("utf-8")).hexdigest()
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        vec = (await self._embedder.embed(RETRIEVAL_PURPOSE, [query]))[0]
        self._cache[key] = vec
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return vec

    async def search(
        self, query: str, on_date: date, k: int, prefer_laws: list[str] | None = None
    ) -> list[ArticleHit]:
        started = time.perf_counter()
        await self._maybe_reload()
        snap = self._snap  # một lần: cả lần tìm kiếm dùng đúng bản này
        q = nfc(query).strip()
        mode: _Mode = "empty" if snap.status == "empty" else "bm25_only"
        error_code: str | None = None
        reason: str | None = None
        dense_ms = 0
        hits: list[ArticleHit] = []
        try:
            if snap.status == "empty" or snap.bm25 is None or not q or k <= 0:
                return hits
            allowed = {
                cid
                for cid, start, end in snap.chunk_dates
                if start <= on_date and (end is None or on_date <= end)
            }
            bm25_ids = [
                cid
                for cid, _ in snap.bm25.search(snap.tokenize(q), allowed, BRANCH_LIMIT)
            ]
            dense_ids: list[str] = []
            if snap.status == "bm25_only":
                reason = "model_mismatch" if self._embedder else "no_embedder"
            else:
                dense_started = time.perf_counter()
                try:
                    vec = await self._query_vector(q)
                    dense = await self._repo.dense_search(vec, on_date, BRANCH_LIMIT)
                    # Lưới an toàn: bỏ đoạn không thuộc bản chỉ mục này hoặc không hiệu lực.
                    dense_ids = [h.chunk_id for h in dense if h.chunk_id in allowed]
                    mode = "hybrid"
                except EmbeddingUnavailable as exc:
                    reason = exc.reason
                except _DB_ERRORS as exc:
                    raise _unavailable() from exc
                dense_ms = int((time.perf_counter() - dense_started) * 1000)
            scores = rrf([bm25_ids, dense_ids], RRF_K)
            ranked = aggregate_articles(scores, snap.chunk_meta, prefer_laws, self._prefer_bonus)
            hits = await self._to_hits(ranked[:k], snap, on_date)
            return hits
        except AgentError as exc:
            error_code = exc.code
            raise
        finally:
            self._trace.record(
                "retrieval_search",
                mode=mode,
                k=k,
                n_hits=len(hits),
                latency_ms=int((time.perf_counter() - started) * 1000),
                fallback_reason=reason,
                dense_latency_ms=dense_ms,
                ok=error_code is None,
                error_code=error_code,
            )

    async def _to_hits(
        self,
        ranked: list[tuple[tuple[str, str], float, str]],
        snap: _Snapshot,
        on_date: date,
    ) -> list[ArticleHit]:
        try:
            found = await self._repo.get_versions(
                [key for key, _, _ in ranked], on_date
            )
        except _DB_ERRORS as exc:
            raise _unavailable() from exc
        out: list[ArticleHit] = []
        for (law, article), score, cid in ranked:
            got = found.get((law, article))
            if got is None:
                continue  # điều vừa bị đổi hoặc xóa giữa lúc nạp lại
            version, source = got
            out.append(
                ArticleHit(
                    law=law,
                    article=article,
                    label=f"Điều {article} {source.short_label}",
                    title=version.title,
                    snippet=_snippet(snap.chunk_meta[cid].embed_text),
                    score=score,
                )
            )
        return out

    async def get(self, law: str, article: str, on_date: date) -> Article | None:
        await self._maybe_reload()
        if self._snap.status == "empty":
            return None
        try:
            got = await self._repo.get_version(law, article, on_date)
        except _DB_ERRORS as exc:
            raise _unavailable() from exc
        if got is None:
            return None
        version, source = got
        return Article(
            law=version.law,
            article=version.article,
            label=f"Điều {version.article} {source.short_label}",
            title=version.title,
            text=version.text,
            effective_from=version.effective_from,
            effective_to=version.effective_to,
        )
