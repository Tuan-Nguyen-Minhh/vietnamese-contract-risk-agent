"""Client embedding: một lớp duy nhất cho mọi lời gọi embed (spec kho luật §9.1)."""

from __future__ import annotations

import hashlib
import math
import os
import time
import unicodedata
from collections.abc import Callable
from typing import Literal, Protocol

import httpx
import openai
from openai import AsyncOpenAI

from src.agent.trace import TraceSink
from src.llm.config import EmbeddingConfig, EmbeddingProviderConfig, substitute_env
from src.llm.ratelimit import UsageStore

EmbeddingFailure = Literal["error", "timeout", "rate_limited", "quota", "bad_vector"]

TIMEOUT_S = 3.0


class EmbeddingUnavailable(Exception):
    """Embedding không dùng được; `reason` cho caller quyết định lùi về BM25."""

    def __init__(self, reason: EmbeddingFailure) -> None:
        super().__init__(reason)
        self.reason: EmbeddingFailure = reason


class EmbeddingClient(Protocol):
    model: str
    dim: int

    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]: ...


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        raise EmbeddingUnavailable("bad_vector")
    return [x / norm for x in vec]


def estimate_tokens(texts: list[str]) -> int:
    return sum(len(t) for t in texts) // 3 + 1


class OpenAICompatEmbeddingClient:
    """Embedding qua SDK `openai` (`AsyncOpenAI.embeddings.create`).

    Thứ tự kiểm trước khi gửi: khóa API (`api_key_env`) → quota token ngày → RPM.
    Không qua được bước nào thì ném lỗi tương ứng mà không gửi request.

    Quota token ngày: khóa `"{provider}:tokens"`, cửa sổ ngày UTC. Kiểm TRƯỚC khi gửi
    bằng `get` (đã đạt `tokens_per_day` thì ném `quota`, không gửi request); cộng ước
    lượng token SAU khi gọi thành công. Hệ quả: một lời gọi có thể vượt trần một lần,
    lời gọi sau bị chặn.

    RPM: đếm request theo phút bằng `UsageStore` (khóa `"{provider}:requests"`). Kiểm
    TRƯỚC khi gửi bằng `get`: đã đạt `rpm` thì ném `rate_limited` thay vì chờ, để đường
    truy vấn hạ về BM25 ngay, và không tăng bộ đếm. Chỉ cộng một request ngay trước khi
    gửi; một lần `embed` tính một request (lần thử lại không tính thêm). Giữa `get` và
    `incr` có cửa sổ race nhỏ khi nhiều lời gọi chạy song song, chấp nhận như quota.
    """

    def __init__(
        self,
        cfg: EmbeddingConfig,
        usage: UsageStore,
        trace: TraceSink,
        dim: int = 1024,
        http_client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
        timeout_s: float = TIMEOUT_S,
    ) -> None:
        self._cfg = cfg
        # Thay ${VAR} khi khởi tạo: thiếu biến thì ném ValueError nêu tên biến.
        self._by_name = {
            p.name: p.model_copy(update={"base_url": substitute_env(p.base_url)})
            for p in cfg.providers
        }
        self._usage = usage
        self._trace = trace
        self.dim = dim
        self._http = http_client
        self._owned_http: httpx.AsyncClient | None = None
        self._clock = clock
        self._timeout_s = timeout_s
        # Model theo đầu route index (config đã bảo đảm mọi provider trong route cùng model).
        self.model = self._by_name[cfg.routes["retrieval.index"][0]].model

    def _http_client(self) -> httpx.AsyncClient:
        if self._http is not None:
            return self._http
        if self._owned_http is None or self._owned_http.is_closed:
            self._owned_http = httpx.AsyncClient(timeout=self._timeout_s)
        return self._owned_http

    async def aclose(self) -> None:
        if self._owned_http is not None and not self._owned_http.is_closed:
            await self._owned_http.aclose()
        self._owned_http = None

    def _provider_for(self, purpose: str) -> EmbeddingProviderConfig:
        route = self._cfg.routes.get(purpose)
        if not route:
            raise EmbeddingUnavailable("error")
        return self._by_name[route[0]]

    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]:
        texts = [unicodedata.normalize("NFC", t) for t in texts]
        tokens = estimate_tokens(texts)
        started = time.perf_counter()
        error: EmbeddingFailure | None = None
        provider: EmbeddingProviderConfig | None = None
        try:
            provider = self._provider_for(purpose)
            return await self._embed(provider, texts, tokens)
        except EmbeddingUnavailable as exc:
            error = exc.reason
            raise
        except Exception as exc:
            error = "error"
            raise EmbeddingUnavailable("error") from exc
        finally:
            self._trace.record(
                "embedding_call",
                purpose=purpose,
                provider=provider.name if provider else None,
                model=provider.model if provider else self.model,
                n_texts=len(texts),
                tokens_in=tokens,
                latency_ms=int((time.perf_counter() - started) * 1000),
                ok=error is None,
                error_code=error,
            )

    async def _embed(
        self, provider: EmbeddingProviderConfig, texts: list[str], tokens: int
    ) -> list[list[float]]:
        api_key = os.environ.get(provider.api_key_env)
        if not api_key:
            raise EmbeddingUnavailable("error")
        day_start = int(self._clock() // 86400) * 86400
        key = f"{provider.name}:tokens"
        if await self._usage.get(key, "day", day_start) >= provider.tokens_per_day:
            raise EmbeddingUnavailable("quota")
        minute_start = int(self._clock() // 60) * 60
        requests = await self._usage.get(f"{provider.name}:requests", "minute", minute_start)
        if requests >= provider.rpm:
            raise EmbeddingUnavailable("rate_limited")
        await self._usage.incr(f"{provider.name}:requests", "minute", minute_start)

        client = AsyncOpenAI(
            base_url=provider.base_url,
            api_key=api_key,
            http_client=self._http_client(),  # type: ignore[arg-type]
            timeout=self._timeout_s,
            max_retries=0,  # retry tự quản: đúng 1 lần
        )
        response = None
        for attempt in range(2):
            try:
                response = await client.embeddings.create(model=provider.model, input=texts)
                break
            except openai.RateLimitError as exc:
                raise EmbeddingUnavailable("rate_limited") from exc
            except openai.APITimeoutError as exc:
                if attempt == 1:
                    raise EmbeddingUnavailable("timeout") from exc
            except openai.APIStatusError as exc:
                if exc.status_code < 500 or attempt == 1:
                    raise EmbeddingUnavailable("error") from exc
            except openai.APIConnectionError as exc:
                if attempt == 1:
                    raise EmbeddingUnavailable("error") from exc
            except Exception as exc:
                raise EmbeddingUnavailable("error") from exc
        if response is None or len(response.data) != len(texts):
            raise EmbeddingUnavailable("bad_vector")

        out: list[list[float]] = []
        for item in sorted(response.data, key=lambda d: d.index):
            vec = [float(x) for x in item.embedding]
            if len(vec) != self.dim or not all(math.isfinite(x) for x in vec):
                raise EmbeddingUnavailable("bad_vector")
            out.append(_normalize(vec))
        await self._usage.incr(key, "day", day_start, amount=tokens)
        return out


class FakeEmbeddingClient:
    """Embedding giả xác định: cùng văn bản NFC cho cùng vector, chuẩn hóa L2."""

    model = "fake-embedding"

    def __init__(self, dim: int = 1024, fail: EmbeddingUnavailable | None = None) -> None:
        self.dim = dim
        self.fail = fail
        self.calls: list[tuple[str, int]] = []

    def _vector(self, text: str) -> list[float]:
        data = unicodedata.normalize("NFC", text).encode("utf-8")
        raw: list[float] = []
        counter = 0
        while len(raw) < self.dim:
            digest = hashlib.sha256(data + counter.to_bytes(4, "big")).digest()
            raw.extend((b - 127.5) / 127.5 for b in digest)
            counter += 1
        return _normalize(raw[: self.dim])

    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]:
        self.calls.append((purpose, len(texts)))
        if self.fail is not None:
            raise self.fail
        return [self._vector(t) for t in texts]
