"""Kiểm tra `fetch_source` và `main` của scripts/laws/fetch.py (không gọi mạng)."""

from __future__ import annotations

import shutil
from pathlib import Path

import httpx
import pytest

from scripts.laws import fetch as fetch_script
from scripts.laws.fetch import FetchError, fetch_source
from src.retrieval.corpus import load_sources
from src.retrieval.models import LawSource

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
BODY = "<html>Điều 1. nội dung giả</html>".encode()


def _source() -> LawSource:
    return load_sources(FIXTURE)[0]


async def test_fetch_writes_raw_bytes_with_user_agent(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=BODY)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        path = await fetch_source(_source(), tmp_path, client)
    assert path == tmp_path / "01-2026-test.html"
    assert path.read_bytes() == BODY
    assert seen[0].headers["User-Agent"] == "contract-law-loader/0.1"
    assert "cookie" not in seen[0].headers


async def test_fetch_non_200_raises(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(403)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(FetchError, match="403"):
            await fetch_source(_source(), tmp_path, client)
    assert not (tmp_path / "01-2026-test.html").exists()


def test_main_fetches_slugs_sequentially_with_pause(tmp_path: Path) -> None:
    laws = tmp_path / "laws"
    shutil.copytree(FIXTURE, laws)
    handler = lambda req: httpx.Response(200, content=BODY)  # noqa: E731
    pauses: list[float] = []

    async def fake_sleep(s: float) -> None:
        pauses.append(s)

    code = fetch_script.main(
        ["01-2026-test", "02-2026-nd-test", "--laws-dir", str(laws)],
        transport=httpx.MockTransport(handler),
        sleep=fake_sleep,
    )
    assert code == 0
    assert (laws / "raw" / "02-2026-nd-test.html").read_bytes() == BODY
    assert pauses == [1.0]


def test_main_unknown_slug_and_http_error(tmp_path: Path) -> None:
    laws = tmp_path / "laws"
    shutil.copytree(FIXTURE, laws)
    ok = httpx.MockTransport(lambda req: httpx.Response(200, content=BODY))
    assert fetch_script.main(["nope", "--laws-dir", str(laws)], transport=ok) == 2
    bad = httpx.MockTransport(lambda req: httpx.Response(500))
    assert fetch_script.main(["01-2026-test", "--laws-dir", str(laws)], transport=bad) == 1


def test_main_never_sends_cookie_even_after_set_cookie_and_redirect(tmp_path: Path) -> None:
    laws = tmp_path / "laws"
    shutil.copytree(FIXTURE, laws)
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path == "/luat-thu-nghiem":
            return httpx.Response(302, headers={"Location": "/moved", "Set-Cookie": "sid=abc"})
        return httpx.Response(200, content=BODY, headers={"Set-Cookie": "sid=abc"})

    async def no_sleep(s: float) -> None:
        return None

    code = fetch_script.main(
        ["01-2026-test", "02-2026-nd-test", "--laws-dir", str(laws)],
        transport=httpx.MockTransport(handler),
        sleep=no_sleep,
    )
    assert code == 0
    assert len(seen) == 3  # redirect + 2 trang
    assert all("cookie" not in r.headers for r in seen)
