import hashlib
import hmac
import logging
from typing import Annotated

import httpx
import pytest
from fastapi import Depends
from httpx import ASGITransport

from src.api.app import create_app
from src.api.identity import Client, current_client
from src.api.services import build_services
from src.api.settings import Settings


def _build(settings: Settings):  # type: ignore[no-untyped-def]
    app = create_app(settings, build_services(settings))

    @app.get("/api/_whoami")
    async def whoami(client: Annotated[Client, Depends(current_client)]) -> dict[str, str | None]:
        return {"hash": client.hash, "ip_hash": client.ip_hash}

    return app


def _http(app) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


@pytest.mark.parametrize(
    "value",
    [None, "abc", "{123E4567-E89B-42D3-A456-426614174000}"],
)
async def test_invalid_client_id(settings: Settings, value: str | None) -> None:
    headers = {} if value is None else {"X-Client-Id": value}
    async with _http(_build(settings)) as c:
        r = await c.get("/api/_whoami", headers=headers)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_client_id"


async def test_valid_client_hash_and_not_logged(
    settings: Settings, cid: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with _http(_build(settings)) as c:
        r = await c.get("/api/_whoami", headers={"X-Client-Id": cid})
    assert r.status_code == 200
    assert r.json()["hash"] == hashlib.sha256(cid.encode()).hexdigest()
    assert cid not in caplog.text


async def test_trust_proxy_uses_rightmost_forwarded_ip(settings: Settings, cid: str) -> None:
    s = settings.model_copy(update={"trust_proxy": True})
    expected = hmac.new(b"test-secret", b"1.2.3.4", hashlib.sha256).hexdigest()
    async with _http(_build(s)) as c:
        r = await c.get(
            "/api/_whoami",
            headers={"X-Client-Id": cid, "X-Forwarded-For": "6.6.6.6, 1.2.3.4"},
        )
    assert r.json()["ip_hash"] == expected


async def test_trust_proxy_single_forwarded_entry(settings: Settings, cid: str) -> None:
    s = settings.model_copy(update={"trust_proxy": True})
    expected = hmac.new(b"test-secret", b"1.2.3.4", hashlib.sha256).hexdigest()
    async with _http(_build(s)) as c:
        r = await c.get(
            "/api/_whoami", headers={"X-Client-Id": cid, "X-Forwarded-For": "1.2.3.4"}
        )
    assert r.json()["ip_hash"] == expected


async def test_trust_proxy_skips_empty_trailing_entry(settings: Settings, cid: str) -> None:
    s = settings.model_copy(update={"trust_proxy": True})
    expected = hmac.new(b"test-secret", b"1.2.3.4", hashlib.sha256).hexdigest()
    async with _http(_build(s)) as c:
        r = await c.get(
            "/api/_whoami", headers={"X-Client-Id": cid, "X-Forwarded-For": "1.2.3.4, "}
        )
    assert r.json()["ip_hash"] == expected


async def test_no_trust_proxy_ignores_forwarded_header(settings: Settings, cid: str) -> None:
    forwarded = hmac.new(b"test-secret", b"1.2.3.4", hashlib.sha256).hexdigest()
    async with _http(_build(settings)) as c:
        r = await c.get("/api/_whoami", headers={"X-Client-Id": cid, "X-Forwarded-For": "1.2.3.4"})
    assert r.status_code == 200
    assert r.json()["ip_hash"] != forwarded


async def test_rate_limited_after_limit(settings: Settings, cid: str) -> None:
    s = settings.model_copy(update={"requests_per_client_per_minute": 2})
    async with _http(_build(s)) as c:
        codes = [
            (await c.get("/api/_whoami", headers={"X-Client-Id": cid})).status_code
            for _ in range(3)
        ]
        body = (await c.get("/api/_whoami", headers={"X-Client-Id": cid})).json()
    assert codes == [200, 200, 429]
    assert body["error"]["code"] == "rate_limited"


async def test_ip_rate_limited_across_different_client_ids(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "trust_proxy": True,
            "requests_per_client_per_minute": 60,
            "requests_per_ip_per_minute": 2,
        }
    )
    cids = [
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222",
        "33333333-3333-4333-8333-333333333333",
    ]
    async with _http(_build(s)) as c:
        responses = [
            await c.get(
                "/api/_whoami",
                headers={"X-Client-Id": client_id, "X-Forwarded-For": "203.0.113.10"},
            )
            for client_id in cids
        ]
    assert [r.status_code for r in responses] == [200, 200, 429]
    assert responses[2].json()["error"]["code"] == "rate_limited"


async def test_ip_rate_limit_does_not_block_other_ips(settings: Settings) -> None:
    s = settings.model_copy(
        update={
            "trust_proxy": True,
            "requests_per_client_per_minute": 60,
            "requests_per_ip_per_minute": 2,
        }
    )
    cid1 = "11111111-1111-4111-8111-111111111111"
    cid2 = "22222222-2222-4222-8222-222222222222"
    cid3 = "33333333-3333-4333-8333-333333333333"
    cid4 = "44444444-4444-4444-8444-444444444444"
    async with _http(_build(s)) as c:
        assert (
            await c.get("/api/_whoami", headers={"X-Client-Id": cid1, "X-Forwarded-For": "1.1.1.1"})
        ).status_code == 200
        assert (
            await c.get("/api/_whoami", headers={"X-Client-Id": cid2, "X-Forwarded-For": "1.1.1.1"})
        ).status_code == 200
        blocked = await c.get(
            "/api/_whoami", headers={"X-Client-Id": cid3, "X-Forwarded-For": "1.1.1.1"}
        )
        other_ip = await c.get(
            "/api/_whoami", headers={"X-Client-Id": cid4, "X-Forwarded-For": "2.2.2.2"}
        )
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (429, "rate_limited")
    assert other_ip.status_code == 200
