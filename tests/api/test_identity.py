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
