import json
import logging

import httpx
import pytest

from src.api.errors import ApiError


@pytest.fixture(autouse=True)
def _routes(app) -> None:  # type: ignore[no-untyped-def]
    @app.get("/_t/teapot")
    async def teapot() -> None:
        raise ApiError(418, "teapot", "Ấm trà")

    @app.get("/_t/needint")
    async def needint(n: int) -> dict[str, int]:
        return {"n": n}

    @app.get("/_t/boom")
    async def boom() -> None:
        raise RuntimeError("Điều 8 phạt 15%")


async def test_health(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_api_error(client: httpx.AsyncClient) -> None:
    r = await client.get("/_t/teapot")
    assert r.status_code == 418
    assert r.json() == {"error": {"code": "teapot", "message": "Ấm trà"}}


async def test_generic_error_hides_content(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        r = await client.get("/_t/boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "internal", "message": "Lỗi hệ thống"}}
    assert "Điều 8" not in caplog.text
    assert "RuntimeError" in caplog.text


async def test_cors_allowed_origin(client: httpx.AsyncClient) -> None:
    r = await client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Client-Id",
        },
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_cors_other_origin(client: httpx.AsyncClient) -> None:
    r = await client.options(
        "/api/health",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in r.headers


async def test_log_has_route_not_query(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="api"):
        await client.get("/api/health?x=bí_mật")
    lines = [r.getMessage() for r in caplog.records if r.name == "api"]
    assert lines
    assert any('"route": "/api/health"' in ln for ln in lines)
    assert all("bí_mật" not in ln for ln in lines)
    data = json.loads(lines[-1])
    assert data["status"] == 200 and "duration_ms" in data


async def test_body_too_large(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/health", headers={"Content-Length": "3000000"}, content=b"x")
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "too_large"


async def test_validation_error_shape_no_echo(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        r = await client.get("/_t/needint", params={"n": "Điều 8 bí mật"})
    assert r.status_code == 400
    assert r.json() == {"error": {"code": "invalid_request", "message": "Yêu cầu không hợp lệ"}}
    assert "Điều 8" not in r.text
    assert "Điều 8" not in caplog.text


async def test_unknown_route_standard_shape(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_method_not_allowed(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/health")
    assert r.status_code == 405
    assert r.json()["error"]["code"] == "method_not_allowed"
