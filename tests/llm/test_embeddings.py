"""Tests cho EmbeddingClient: cấu hình, kiểm vector, quota, trace."""

import json
import math
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
import yaml

from src.agent.trace import MemoryTraceSink
from src.llm.config import EmbeddingConfig, EmbeddingProviderConfig, load_llm_config
from src.llm.embeddings import (
    EmbeddingUnavailable,
    FakeEmbeddingClient,
    OpenAICompatEmbeddingClient,
)
from src.llm.ratelimit import InMemoryUsageStore


def _provider(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "cf",
        "base_url": "https://emb.test/v1",
        "api_key_env": "EMB_KEY",
        "model": "@cf/baai/bge-m3",
        "trains_on_data": False,
        "rpm": 3000,
        "tokens_per_day": 8_000_000,
    }
    base.update(kw)
    return base


def _write_cfg(tmp_path: Path, emb: dict[str, object] | None) -> Path:
    data: dict[str, object] = {
        "providers": [
            {
                "name": "a", "base_url": "https://a/v1", "model": "m", "api_key_env": "K",
                "supports_tools": True, "supports_json": True, "rpm": 1, "rpd": 1,
                "trains_on_data": False, "family": "fam_a",
            }
        ],
        "routes": {"b1.metadata": ["a"]},
    }
    if emb is not None:
        data["embeddings"] = emb
    p = tmp_path / "llm.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    return p


def test_trains_on_data_in_query_route_rejected(tmp_path: Path) -> None:
    emb = {
        "providers": [_provider(trains_on_data=True)],
        "routes": {"retrieval.query": ["cf"]},
    }
    with pytest.raises(ValueError, match="trains_on_data"):
        load_llm_config(_write_cfg(tmp_path, emb))


def test_trains_on_data_in_index_route_allowed(tmp_path: Path) -> None:
    emb = {
        "providers": [_provider(trains_on_data=True), _provider(name="safe")],
        "routes": {"retrieval.index": ["cf"], "retrieval.query": ["safe"]},
    }
    cfg = load_llm_config(_write_cfg(tmp_path, emb))
    assert cfg.embeddings is not None


def test_unknown_provider_in_embedding_route(tmp_path: Path) -> None:
    emb = {"providers": [_provider()], "routes": {"retrieval.index": ["nope"]}}
    with pytest.raises(ValueError, match="nope"):
        load_llm_config(_write_cfg(tmp_path, emb))


def test_config_with_env_ref_loads_without_var_and_keeps_raw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CF_ACC_MISSING", raising=False)
    emb = {
        "providers": [_provider(base_url="https://x/${CF_ACC_MISSING}/v1")],
        "routes": {"retrieval.index": ["cf"], "retrieval.query": ["cf"]},
    }
    cfg = load_llm_config(_write_cfg(tmp_path, emb))
    assert cfg.embeddings is not None
    assert cfg.embeddings.providers[0].base_url == "https://x/${CF_ACC_MISSING}/v1"


def test_client_construction_without_env_var_names_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CF_ACC_MISSING", raising=False)
    cfg = _cfg(base_url="https://x/${CF_ACC_MISSING}/v1")
    with pytest.raises(ValueError, match="CF_ACC_MISSING"):
        OpenAICompatEmbeddingClient(cfg, InMemoryUsageStore(), MemoryTraceSink())


async def test_client_substitutes_env_var_in_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CF_ACC", "abc123")
    urls: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        urls.append(str(r.url))
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(
        httpx.MockTransport(handler), monkeypatch, cfg=_cfg(base_url="https://x/a/${CF_ACC}/v1")
    )
    await c.embed("retrieval.query", ["a"])
    assert urls == ["https://x/a/abc123/v1/embeddings"]


def test_routes_must_contain_index_and_query() -> None:
    with pytest.raises(ValueError, match="retrieval.query"):
        EmbeddingConfig(
            providers=[EmbeddingProviderConfig(**_provider())],  # type: ignore[arg-type]
            routes={"retrieval.index": ["cf"]},
        )
    with pytest.raises(ValueError, match="retrieval.index"):
        EmbeddingConfig(
            providers=[EmbeddingProviderConfig(**_provider())],  # type: ignore[arg-type]
            routes={"retrieval.query": ["cf"]},
        )


def test_routes_providers_must_share_index_head_model() -> None:
    providers = [
        EmbeddingProviderConfig(**_provider()),  # type: ignore[arg-type]
        EmbeddingProviderConfig(**_provider(name="other", model="other-model")),  # type: ignore[arg-type]
    ]
    with pytest.raises(ValueError, match="other-model"):
        EmbeddingConfig(
            providers=providers,
            routes={"retrieval.index": ["cf"], "retrieval.query": ["cf", "other"]},
        )
    with pytest.raises(ValueError, match="other-model"):
        EmbeddingConfig(
            providers=providers,
            routes={"retrieval.index": ["cf", "other"], "retrieval.query": ["cf"]},
        )


async def test_client_model_comes_from_index_route_head(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = EmbeddingConfig(
        providers=[
            EmbeddingProviderConfig(**_provider(name="first", model="m1")),  # type: ignore[arg-type]
            EmbeddingProviderConfig(**_provider(name="second", model="m2")),  # type: ignore[arg-type]
        ],
        routes={"retrieval.index": ["second"], "retrieval.query": ["second"]},
    )
    c = _client(None, monkeypatch, cfg=cfg)
    assert c.model == "m2"


def test_no_embeddings_block_no_env_needed(tmp_path: Path) -> None:
    cfg = load_llm_config(_write_cfg(tmp_path, None))
    assert cfg.embeddings is None


# ---------------------------------------------------------------- client

def _cfg(**kw: object) -> EmbeddingConfig:
    return EmbeddingConfig(
        providers=[EmbeddingProviderConfig(**_provider(**kw))],  # type: ignore[arg-type]
        routes={"retrieval.index": ["cf"], "retrieval.query": ["cf"]},
    )


def _resp(vectors: list[list[float | str]]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "object": "list",
            "model": "m",
            "data": [
                {"object": "embedding", "index": i, "embedding": v}
                for i, v in enumerate(vectors)
            ],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        },
    )


_CLOCK = 1_000_000.0
_MINUTE_START = int(_CLOCK // 60) * 60


def _client(
    handler: httpx.MockTransport | None,
    monkeypatch: pytest.MonkeyPatch,
    cfg: EmbeddingConfig | None = None,
    trace: MemoryTraceSink | None = None,
    usage: InMemoryUsageStore | None = None,
    timeout_s: float = 3.0,
    clock: Callable[[], float] | None = None,
    api_key: str | None = "k",
) -> OpenAICompatEmbeddingClient:
    if api_key is None:
        monkeypatch.delenv("EMB_KEY", raising=False)
    else:
        monkeypatch.setenv("EMB_KEY", api_key)
    return OpenAICompatEmbeddingClient(
        cfg or _cfg(),
        usage or InMemoryUsageStore(),
        trace or MemoryTraceSink(),
        http_client=httpx.AsyncClient(transport=handler),
        clock=clock or (lambda: _CLOCK),
        timeout_s=timeout_s,
    )


async def test_returns_l2_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    vec = [3.0, 4.0] + [0.0] * 1022
    c = _client(httpx.MockTransport(lambda r: _resp([vec, vec])), monkeypatch)
    out = await c.embed("retrieval.query", ["a", "b"])
    assert len(out) == 2
    for v in out:
        assert len(v) == 1024
        assert abs(math.sqrt(sum(x * x for x in v)) - 1.0) < 1e-6
    assert c.model == "@cf/baai/bge-m3"
    assert c.dim == 1024


async def test_wrong_dim_is_bad_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(httpx.MockTransport(lambda r: _resp([[1.0] * 768])), monkeypatch)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "bad_vector"


async def test_nan_is_bad_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        vec = ["NaN"] + [1.0] * 1023  # httpx JSON encoder would reject real NaN
        body = {
            "object": "list", "model": "m",
            "data": [{"object": "embedding", "index": 0, "embedding": vec}],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        }
        text = json.dumps(body).replace('"NaN"', "NaN")
        return httpx.Response(
            200, content=text.encode(), headers={"content-type": "application/json"}
        )

    c = _client(httpx.MockTransport(handler), monkeypatch)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "bad_vector"


async def test_503_twice_is_error_after_two_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"error": {"message": "down"}})

    c = _client(httpx.MockTransport(handler), monkeypatch)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "error"
    assert calls == 2


async def test_retry_once_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"error": {"message": "down"}})
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(httpx.MockTransport(handler), monkeypatch)
    out = await c.embed("retrieval.query", ["a"])
    assert len(out) == 1
    assert calls == 2


async def test_non_retryable_400_single_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": {"message": "bad"}})

    c = _client(httpx.MockTransport(handler), monkeypatch)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "error"
    assert calls == 1


async def test_429_is_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(
        httpx.MockTransport(lambda r: httpx.Response(429, json={"error": {"message": "slow"}})),
        monkeypatch,
    )
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "rate_limited"


async def test_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    c = _client(httpx.MockTransport(handler), monkeypatch, timeout_s=0.01)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "timeout"


async def test_quota_blocks_second_call_without_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(httpx.MockTransport(handler), monkeypatch, cfg=_cfg(tokens_per_day=10))
    await c.embed("retrieval.query", ["x" * 60])  # ước lượng 21 token >= 10
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["x" * 60])
    assert ei.value.reason == "quota"
    assert calls == 1


async def test_rpm_blocks_second_request_in_same_minute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # spec §9.1: đếm request theo phút qua UsageStore, tôn trọng `rpm` của provider
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(httpx.MockTransport(handler), monkeypatch, cfg=_cfg(rpm=1))
    await c.embed("retrieval.query", ["a"])
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "rate_limited"
    assert calls == 1


async def test_missing_api_key_does_not_count_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # R1: thiếu khóa thì chặn trước khi đếm request
    usage = InMemoryUsageStore()
    c = _client(None, monkeypatch, usage=usage, api_key=None)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "error"
    assert await usage.get("cf:requests", "minute", _MINUTE_START) == 0


async def test_rpm_block_does_not_increment_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # R1: đã đạt rpm thì chặn bằng get, không cộng thêm bộ đếm
    usage = InMemoryUsageStore()
    c = _client(
        httpx.MockTransport(lambda r: _resp([[1.0] + [0.0] * 1023])),
        monkeypatch,
        usage=usage,
        cfg=_cfg(rpm=1),
    )
    await c.embed("retrieval.query", ["a"])
    before = await usage.get("cf:requests", "minute", _MINUTE_START)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "rate_limited"
    assert await usage.get("cf:requests", "minute", _MINUTE_START) == before


async def test_rpm_allows_request_in_next_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [_CLOCK]
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(
        httpx.MockTransport(handler),
        monkeypatch,
        cfg=_cfg(rpm=1),
        clock=lambda: now[0],
    )
    await c.embed("retrieval.query", ["a"])
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "rate_limited"
    now[0] += 60.0
    out = await c.embed("retrieval.query", ["a"])
    assert len(out) == 1
    assert calls == 2


async def test_timeout_retry_counts_one_request(monkeypatch: pytest.MonkeyPatch) -> None:
    # R2.4: một lần embed = một request dù thử lại sau timeout
    usage = InMemoryUsageStore()
    calls = 0

    def handler(r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("slow", request=r)
        return _resp([[1.0] + [0.0] * 1023])

    c = _client(httpx.MockTransport(handler), monkeypatch, usage=usage, timeout_s=0.01)
    out = await c.embed("retrieval.query", ["a"])
    assert len(out) == 1
    assert calls == 2
    assert await usage.get("cf:requests", "minute", _MINUTE_START) == 1


async def test_trace_has_no_text_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    trace = MemoryTraceSink()
    c = _client(
        httpx.MockTransport(lambda r: _resp([[1.0] + [0.0] * 1023])), monkeypatch, trace=trace
    )
    await c.embed("retrieval.query", ["bí mật"])
    recs = [r for r in trace.records if r["kind"] == "embedding_call"]
    assert len(recs) == 1
    rec = recs[0]
    for k in ("text", "query", "input"):
        assert k not in rec
    assert rec["purpose"] == "retrieval.query"
    assert rec["provider"] == "cf"
    assert rec["model"] == "@cf/baai/bge-m3"
    assert rec["n_texts"] == 1
    assert rec["tokens_in"] == len("bí mật") // 3 + 1
    assert rec["ok"] is True
    assert rec["error_code"] is None
    assert "bí mật" not in json.dumps(rec, ensure_ascii=False)


async def test_trace_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    trace = MemoryTraceSink()
    c = _client(
        httpx.MockTransport(lambda r: _resp([[1.0] * 5])), monkeypatch, trace=trace
    )
    with pytest.raises(EmbeddingUnavailable):
        await c.embed("retrieval.index", ["a"])
    rec = trace.records[-1]
    assert rec["ok"] is False
    assert rec["error_code"] == "bad_vector"


async def test_usage_store_error_is_wrapped_and_traced(monkeypatch: pytest.MonkeyPatch) -> None:
    class BoomUsage(InMemoryUsageStore):
        async def get(self, *a: object, **k: object) -> int:  # type: ignore[override]
            raise RuntimeError("db down")

    trace = MemoryTraceSink()
    c = _client(None, monkeypatch, trace=trace, usage=BoomUsage())
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("retrieval.query", ["a"])
    assert ei.value.reason == "error"
    assert isinstance(ei.value.__cause__, RuntimeError)
    rec = trace.records[-1]
    assert rec["kind"] == "embedding_call"
    assert rec["ok"] is False
    assert rec["error_code"] == "error"


async def test_missing_route_is_error_with_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    trace = MemoryTraceSink()
    c = _client(None, monkeypatch, trace=trace)
    with pytest.raises(EmbeddingUnavailable) as ei:
        await c.embed("no.such.purpose", ["a"])
    assert ei.value.reason == "error"
    rec = trace.records[-1]
    assert rec["ok"] is False
    assert rec["error_code"] == "error"


def test_estimate_tokens_is_public() -> None:
    from src.llm.embeddings import estimate_tokens

    assert estimate_tokens(["bí mật"]) == len("bí mật") // 3 + 1


async def test_owned_http_client_reused_and_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMB_KEY", "k")
    seen_http: list[httpx.AsyncClient] = []
    vec = [1.0] + [0.0] * 1023

    class _FakeEmbeddings:
        async def create(self, **_: object) -> object:
            class _Item:
                index = 0
                embedding = vec

            class _Resp:
                data = [_Item()]

            return _Resp()

    class _FakeOpenAI:
        def __init__(self, *, http_client: httpx.AsyncClient, **_: object) -> None:
            seen_http.append(http_client)
            self.embeddings = _FakeEmbeddings()

    monkeypatch.setattr("src.llm.embeddings.AsyncOpenAI", _FakeOpenAI)
    c = OpenAICompatEmbeddingClient(_cfg(), InMemoryUsageStore(), MemoryTraceSink())
    await c.embed("retrieval.query", ["một"])
    await c.embed("retrieval.query", ["hai"])
    assert len(seen_http) == 2
    assert seen_http[0] is seen_http[1]
    assert not seen_http[0].is_closed
    await c.aclose()
    assert seen_http[0].is_closed


# ------------------------------------------------------------------ fake

async def test_fake_deterministic_and_normalized() -> None:
    f = FakeEmbeddingClient(dim=16)
    a, b = await f.embed("retrieval.query", ["xin chào", "xin chào"])
    assert a == b
    assert abs(math.sqrt(sum(x * x for x in a)) - 1.0) < 1e-6
    (c,) = await f.embed("retrieval.index", ["khác"])
    assert c != a
    assert f.calls == [("retrieval.query", 2), ("retrieval.index", 1)]


async def test_fake_nfc_equivalence() -> None:
    f = FakeEmbeddingClient(dim=8)
    nfc = "\u1ea1"  # ạ
    nfd = "a\u0323"
    (x,) = await f.embed("p", [nfc])
    (y,) = await f.embed("p", [nfd])
    assert x == y


async def test_fake_fail() -> None:
    f = FakeEmbeddingClient(fail=EmbeddingUnavailable("timeout"))
    with pytest.raises(EmbeddingUnavailable) as ei:
        await f.embed("p", ["a"])
    assert ei.value.reason == "timeout"
