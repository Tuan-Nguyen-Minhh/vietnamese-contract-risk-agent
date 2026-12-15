"""Tải trang nguồn của văn bản vào `laws/raw/<slug>.html` (bytes nguyên trạng).

Chạy: `uv run python -m scripts.laws.fetch <slug>... [--laws-dir laws]`.
Gọi tuần tự, nghỉ 1 giây giữa hai request; không gửi cookie hay thông tin cá nhân.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

from scripts.laws._io import use_utf8_stdout
from src.retrieval.corpus import load_sources
from src.retrieval.models import LawSource

USER_AGENT = "contract-law-loader/0.1"
PAUSE_SECONDS = 1.0


class FetchError(Exception):
    """Trang nguồn trả HTTP khác 200."""


async def fetch_source(source: LawSource, out_dir: Path, client: httpx.AsyncClient) -> Path:
    resp = await client.get(source.source_url, headers={"User-Agent": USER_AGENT})
    if resp.status_code != 200:
        raise FetchError(f"{source.slug}: HTTP {resp.status_code}")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{source.slug}.html"
    path.write_bytes(resp.content)
    return path


async def _drop_cookie(request: httpx.Request) -> None:
    """Không bao giờ gửi Cookie, kể cả cookie do server đặt hoặc khi theo redirect."""
    request.headers.pop("Cookie", None)


async def _run(
    sources: list[LawSource],
    out_dir: Path,
    transport: httpx.AsyncBaseTransport | None,
    sleep: Callable[[float], Awaitable[None]],
) -> int:
    status = 0
    async with httpx.AsyncClient(
        transport=transport,
        follow_redirects=True,
        timeout=30,
        event_hooks={"request": [_drop_cookie]},
    ) as client:
        for i, source in enumerate(sources):
            if i:
                await sleep(PAUSE_SECONDS)
            try:
                path = await fetch_source(source, out_dir, client)
            except (FetchError, httpx.HTTPError) as exc:
                print(f"LỖI {source.slug}: {exc}")
                status = 1
            else:
                print(f"{source.slug}: {path} ({path.stat().st_size} byte)")
    return status


def main(
    argv: list[str] | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> int:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--laws-dir", default="laws", type=Path)
    args = ap.parse_args(argv)
    laws_dir: Path = args.laws_dir
    by_slug = {s.slug: s for s in load_sources(laws_dir)}
    missing = [s for s in args.slugs if s not in by_slug]
    if missing:
        print(f"Không có trong sources.yaml: {', '.join(missing)}")
        return 2
    sources = [by_slug[s] for s in args.slugs]
    return asyncio.run(_run(sources, laws_dir / "raw", transport, sleep))


if __name__ == "__main__":
    raise SystemExit(main())
