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
from src.retrieval.repo import IndexMeta, LawRepo
from src.retrieval.store import PREFER_BONUS, Article, ArticleHit
from src.retrieval.tokenize import (
    TOKENIZERS,
    Tokenizer,
    TokenizerUnavailable,
    resolve_tokenizer,
    syllable_bigram,
)

logger = logging.getLogger(__name__)

LawStoreStatus = Literal["ok", "empty", "bm25_only"]
SearchMode = Literal["bm25", "dense", "hybrid"]

BRANCH_LIMIT = 50
RRF_K = 60
SNIPPET_CHARS = 300
CACHE_SIZE = 512
RELOAD_CHECK_S = 60.0
RETRIEVAL_PURPOSE = "retrieval.query"

_DB_ERRORS = (SQLAlchemyError, OSError)


class _ChunkInfo(NamedTuple):
    """Phần tối thiểu của một đoạn mà tìm kiếm cần; không giữ `tokens` hay `embed_text`."""

    law: str
    article: str
    snippet: str


class _Snapshot(NamedTuple):
    bm25: BM25Index | None  # None khi bộ tách từ không dùng được: chỉ chạy dense
    chunk_meta: dict[str, _ChunkInfo]
    chunk_dates: list[tuple[str, date, date | None]]
    tokenize: Tokenizer
    meta: IndexMeta | None
    status: LawStoreStatus
    has_data: bool  # có phiên bản điều trong kho: `get` chạy được bất kể BM25 hay dense


_EMPTY = _Snapshot(None, {}, [], syllable_bigram, None, "empty", False)
_Mode = Literal["hybrid", "bm25_only", "dense_only", "empty"]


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
        mode: SearchMode = "hybrid",
        tokenizer: str | None = None,
    ) -> None:
        """`mode` và `tokenizer` chỉ dành cho bộ đo (spec §11.2): `mode` bỏ một nhánh khỏi RRF;
        `tokenizer` (tên trong `TOKENIZERS`) tách lại `embed_text` trong RAM, không đụng DB."""
        self._mode = mode
        self._tokenizer_override = tokenizer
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

    @property
    def trace(self) -> TraceSink:
        return self._trace

    @property
    def bm25_available(self) -> bool:
        return self._snap.bm25 is not None

    def _install(self, snap: _Snapshot) -> None:
        """Gán bản mới một lần; xóa cache vector cùng lúc (model có thể đã đổi)."""
        self._snap = snap
        self._cache.clear()

    def _resolve_tokenizer(self, meta: IndexMeta) -> Tokenizer | None:
        """Bộ tách từ khớp đúng bản đã ghi trong meta; không có thì log (chỉ metadata)."""
        try:
            return resolve_tokenizer(meta.tokenizer)
        except TokenizerUnavailable:
            logger.error("law index tokenizer unavailable: tokenizer=%s", meta.tokenizer)
            return None

    async def start(self) -> None:
        async with self._reload_lock:
            try:
                meta = await self._repo.meta()
                snap = await self._build(meta, self._tokenizer_for(meta))
            except _DB_ERRORS as exc:
                logger.error("law store start failed: %s", type(exc).__name__)
                raise _unavailable() from exc
            self._install(snap)
            self._last_check = self._clock()
        if snap.status == "empty":
            logger.error("law store empty")

    def _tokenizer_for(self, meta: IndexMeta | None) -> Tokenizer | None:
        if meta is None or meta.chunk_count == 0:
            return None
        if self._tokenizer_override is not None:
            return self._override_tokenizer(self._tokenizer_override)
        return self._resolve_tokenizer(meta)

    @staticmethod
    def _override_tokenizer(name: str) -> Tokenizer | None:
        tokenize = TOKENIZERS.get(name)
        if tokenize is None:
            logger.error("law eval tokenizer unknown: tokenizer=%s", name)
            return None
        try:
            tokenize("thử")
        except TokenizerUnavailable:
            logger.error("law eval tokenizer unavailable: tokenizer=%s", name)
            return None
        return tokenize

    def _dense_usable(self, meta: IndexMeta) -> bool:
        if self._embedder is None:
            logger.error("law store has no embedder")
            return False
        if meta.embedding_model != self._embedder.model or meta.dim != self._embedder.dim:
            logger.error(
                "law index embedding mismatch: index_model=%s index_dim=%d",
                meta.embedding_model,
                meta.dim,
            )
            return False
        return True

    async def _build(self, meta: IndexMeta | None, tokenize: Tokenizer | None) -> _Snapshot:
        """Dựng bản mới ngoài `self._snap`; caller gán một lần.

        `tokenize is None` (với kho có dữ liệu) nghĩa là bộ tách từ không dùng được: không dựng
        BM25, tìm kiếm chạy dense; `get` vẫn chạy vì kho có dữ liệu.
        """
        if meta is None or meta.chunk_count == 0:
            return _EMPTY._replace(meta=meta)
        dense_ok = self._dense_usable(meta)
        status: LawStoreStatus
        if tokenize is None:
            status = "ok" if dense_ok else "empty"
        else:
            status = "ok" if dense_ok else "bm25_only"
        rows = await self._repo.chunk_rows()
        bm25: BM25Index | None = None
        if tokenize is not None and self._mode != "dense":
            if self._tokenizer_override is not None:
                docs = [(r.chunk_id, tokenize(r.embed_text)) for r in rows]
            else:
                docs = [(r.chunk_id, r.tokens) for r in rows]
            bm25 = await asyncio.to_thread(BM25Index.build, docs)
        chunk_meta = {
            r.chunk_id: _ChunkInfo(r.law, r.article, _snippet(r.embed_text)) for r in rows
        }
        chunk_dates = [(r.chunk_id, r.effective_from, r.effective_to) for r in rows]
        del rows  # `tokens` của mọi đoạn nặng gấp chục lần phần còn lại; không giữ
        return _Snapshot(
            bm25=bm25,
            chunk_meta=chunk_meta,
            chunk_dates=chunk_dates,
            tokenize=tokenize or syllable_bigram,
            meta=meta,
            status=status,
            has_data=True,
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
                tokenize = self._tokenizer_for(meta)
                if (
                    tokenize is None
                    and meta is not None
                    and meta.chunk_count > 0
                    and self._snap.bm25 is not None
                ):
                    return  # bản cũ có BM25 mà bản mới không tách từ được: giữ bản cũ
                # Bản cũ rỗng hoặc chỉ dense: giữ cũng không hơn, nên dựng bản mới chỉ dense.
                new = await self._build(meta, tokenize)
            except _DB_ERRORS as exc:
                logger.error("law index reload failed: %s", type(exc).__name__)
                return  # giữ bản cũ; lời gọi DB kế tiếp sẽ báo lỗi nếu DB thật sự hỏng
            self._install(new)
        logger.info("law index reloaded: status=%s", new.status)

    async def aclose(self) -> None:
        close = getattr(self._embedder, "aclose", None)
        if callable(close):
            await close()

    async def prewarm_queries(self, queries: list[str], *, batch_size: int = 32) -> None:
        """Nhúng theo lô các truy vấn chưa có trong cache để các lần `search()` sau trúng cache.

        Lỗi embedding bị nuốt ở đây vì từng lần `search()` sau vẫn sẽ tự lùi về BM25.
        """
        if self._snap.status != "ok" or self._mode == "bm25" or self._embedder is None:
            return
        pending: list[tuple[str, str]] = []
        seen: set[str] = set()
        for raw in queries:
            q = nfc(raw).strip()
            if not q:
                continue
            key = hashlib.sha256(q.encode("utf-8")).hexdigest()
            if key in seen or key in self._cache:
                continue
            seen.add(key)
            pending.append((key, q))
        if not pending:
            return
        step = max(1, batch_size)
        for i in range(0, len(pending), step):
            chunk = pending[i : i + step]
            try:
                vecs = await self._embedder.embed(RETRIEVAL_PURPOSE, [q for _, q in chunk])
            except EmbeddingUnavailable:
                return
            for (key, _), vec in zip(chunk, vecs, strict=True):
                self._cache[key] = vec
                self._cache.move_to_end(key)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)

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
        no_bm25 = snap.has_data and snap.bm25 is None and self._mode != "dense"
        dense_ms = 0
        hits: list[ArticleHit] = []
        try:
            if no_bm25:
                reason = "tokenizer_unavailable"
                if snap.status == "ok":
                    mode = "dense_only"
            if snap.status == "empty" or not q or k <= 0:
                return hits
            allowed = {
                cid
                for cid, start, end in snap.chunk_dates
                if start <= on_date and (end is None or on_date <= end)
            }
            bm25_ids = (
                [cid for cid, _ in snap.bm25.search(snap.tokenize(q), allowed, BRANCH_LIMIT)]
                if snap.bm25 is not None and self._mode != "dense"
                else []
            )
            dense_ids: list[str] = []
            if snap.status == "bm25_only":
                reason = "model_mismatch" if self._embedder else "no_embedder"
            elif self._mode != "bm25":
                dense_started = time.perf_counter()
                try:
                    vec = await self._query_vector(q)
                    dense = await self._repo.dense_search(vec, on_date, BRANCH_LIMIT)
                    # Lưới an toàn: bỏ đoạn không thuộc bản chỉ mục này hoặc không hiệu lực.
                    dense_ids = [h.chunk_id for h in dense if h.chunk_id in allowed]
                    mode = "dense_only" if no_bm25 or self._mode == "dense" else "hybrid"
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
        except Exception:
            error_code = "error"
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
            found = await self._repo.get_versions([key for key, _, _ in ranked], on_date)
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
                    snippet=snap.chunk_meta[cid].snippet,
                    score=score,
                )
            )
        return out

    async def get(self, law: str, article: str, on_date: date) -> Article | None:
        await self._maybe_reload()
        if not self._snap.has_data:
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
