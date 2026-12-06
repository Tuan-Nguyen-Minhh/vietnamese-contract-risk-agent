"""Gọi thử từng provider trong config/llm.yaml: chat, tool calling, JSON mode.

Prompt là câu tự soạn, không có nội dung hợp đồng. Chỉ in metadata (trạng thái, token,
thời gian, model). Provider chưa có khóa trong .env thì bỏ qua.

    uv run python -m scripts.llm.smoke                    # mọi provider
    uv run python -m scripts.llm.smoke groq zai           # chỉ vài provider
    uv run python -m scripts.llm.smoke --list-models openrouter
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
from dotenv import load_dotenv

from src.llm.adapters.base import ChatAdapter, ProviderError
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.config import ProviderConfig, load_llm_config
from src.llm.types import Message, ToolDef

Status = Literal["ok", "fail", "skip"]

WEATHER_TOOL = ToolDef(
    name="get_weather",
    description="Lấy thời tiết hiện tại của một thành phố.",
    parameters={
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
    },
)


@dataclass
class CheckResult:
    provider: str
    check: str
    status: Status
    detail: str = ""
    ms: int = 0


async def _timed(
    adapter: ChatAdapter,
    provider: ProviderConfig,
    check: str,
    messages: list[Message],
    tools: list[ToolDef] | None,
    json_mode: bool,
    timeout_s: float,
) -> CheckResult:
    start = time.perf_counter()
    try:
        resp = await adapter.complete(provider, messages, tools, json_mode, timeout_s)
    except ProviderError as e:
        ms = int((time.perf_counter() - start) * 1000)
        return CheckResult(provider.name, check, "fail", str(e)[:200], ms)
    ms = int((time.perf_counter() - start) * 1000)
    usage = f"model={resp.model} in={resp.tokens_in} out={resp.tokens_out}"
    if check == "tools":
        if not resp.tool_calls:
            return CheckResult(provider.name, check, "fail", f"không gọi tool; {usage}", ms)
        names = ",".join(tc.name for tc in resp.tool_calls)
        return CheckResult(provider.name, check, "ok", f"tool={names}; {usage}", ms)
    if check == "json":
        try:
            json.loads(resp.content or "")
        except json.JSONDecodeError:
            return CheckResult(provider.name, check, "fail", f"không phải JSON; {usage}", ms)
    if not resp.content:
        return CheckResult(provider.name, check, "fail", f"phản hồi rỗng; {usage}", ms)
    return CheckResult(provider.name, check, "ok", usage, ms)


async def probe_provider(
    provider: ProviderConfig, adapter: ChatAdapter, timeout_s: float = 60.0
) -> list[CheckResult]:
    """Chạy lần lượt chat, tools (nếu supports_tools), json (nếu supports_json)."""
    if not os.environ.get(provider.api_key_env):
        return [CheckResult(provider.name, "key", "skip", f"thiếu {provider.api_key_env}")]
    results = [
        await _timed(
            adapter, provider, "chat",
            [Message(role="user", content="Trả lời đúng một từ: pong")],
            None, False, timeout_s,
        )
    ]
    if provider.supports_tools:
        results.append(await _timed(
            adapter, provider, "tools",
            [Message(role="user", content="Thời tiết ở Hà Nội thế nào? Hãy dùng tool.")],
            [WEATHER_TOOL], False, timeout_s,
        ))
    if provider.supports_json:
        results.append(await _timed(
            adapter, provider, "json",
            [Message(role="user", content='Trả về JSON đúng dạng {"ok": true}, không thêm gì.')],
            None, True, timeout_s,
        ))
    return results


async def list_models(provider: ProviderConfig) -> list[str]:
    key = os.environ.get(provider.api_key_env, "")
    url = provider.base_url.rstrip("/") + "/models"
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    data = r.json()
    items = data.get("data", data.get("models", []))
    return sorted(str(m.get("id") or m.get("name")) for m in items)


async def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("providers", nargs="*", help="tên provider; bỏ trống là tất cả")
    parser.add_argument("--config", default="config/llm.yaml")
    parser.add_argument("--list-models", action="store_true")
    args = parser.parse_args(argv)

    load_dotenv()
    cfg = load_llm_config(Path(args.config))
    chosen = [p for p in cfg.providers if not args.providers or p.name in args.providers]
    unknown = set(args.providers) - {p.name for p in cfg.providers}
    if unknown:
        print(f"Không có provider: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2

    if args.list_models:
        for p in chosen:
            try:
                models = await list_models(p)
            except httpx.HTTPError as e:
                print(f"[{p.name}] lỗi: {e}")
                continue
            print(f"[{p.name}] {len(models)} model")
            for m in models:
                print(f"  {m}")
        return 0

    adapter = OpenAICompatAdapter()
    failed = False
    for p in chosen:
        for r in await probe_provider(p, adapter):
            failed |= r.status == "fail"
            print(f"{r.provider:<11} {r.check:<6} {r.status:<5} {r.ms:>6}ms  {r.detail}")
    return 1 if failed else 0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(_main(sys.argv[1:])))


if __name__ == "__main__":
    main()
