from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport

from src.api.app import create_app
from src.api.services import build_services
from src.api.settings import Settings

CLIENT_ID = "123e4567-e89b-42d3-a456-426614174000"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        frontend_origin="http://localhost:5173",
        ip_hash_secret="test-secret",
        upload_max_bytes=2_097_152,
        llm_config_path=Path("config/llm.example.yaml"),
    )


@pytest.fixture
def app(settings: Settings):  # type: ignore[no-untyped-def]
    return create_app(settings, build_services(settings))


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def cid() -> str:
    return CLIENT_ID


@pytest.fixture
def headers(cid: str) -> dict[str, str]:
    return {"X-Client-Id": cid}


@pytest.fixture
def make_client():  # type: ignore[no-untyped-def]
    """Dựng app với cờ settings tùy ý (và đồng hồ cố định nếu cần)."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _make(clock=None, **overrides):  # type: ignore[no-untyped-def]
        overrides.setdefault("llm_config_path", Path("config/llm.example.yaml"))
        s = Settings(_env_file=None, ip_hash_secret="test-secret", **overrides)  # type: ignore[call-arg]
        services = build_services(s)
        if clock is not None:
            services.clock = clock
        application = create_app(s, services)
        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c

    return _make


class Gate:
    """Chặn lời gọi LLM B3 đầu tiên tới khi `release()` hoặc run bị hủy."""

    def __init__(self) -> None:
        import asyncio

        self.reached = asyncio.Event()
        self._open = asyncio.Event()

    def release(self) -> None:
        self._open.set()

    async def wait(self, cancel) -> None:  # type: ignore[no-untyped-def]
        import asyncio

        self.reached.set()
        while not self._open.is_set() and not cancel.is_cancelled:
            await asyncio.sleep(0.01)


class GatedLLM:
    def __init__(self, inner, gate: Gate, cancel) -> None:  # type: ignore[no-untyped-def]
        self._inner, self._gate, self._cancel = inner, gate, cancel
        self._done = False

    async def call(self, purpose: str, *a, **k):  # type: ignore[no-untyped-def]
        if purpose.startswith("b3") and not self._done:
            self._done = True
            await self._gate.wait(self._cancel)
        return await self._inner.call(purpose, *a, **k)


@pytest.fixture
def gate() -> Gate:
    return Gate()


class _EmptyTailLLM:
    """Trả kết quả rỗng khi hợp đồng mẫu thật có nhiều lô B3/B4 hơn kịch bản `mua_ban_gia`."""

    _TAIL: dict[str, dict[str, list[object]]] = {
        "b3.loop": {"findings": []},
        "b4.loop": {"findings": []},
        "b5.critique": {"verdicts": []},
    }

    def __init__(self, inner) -> None:  # type: ignore[no-untyped-def]
        self._inner = inner

    async def call(self, purpose: str, *a, **k):  # type: ignore[no-untyped-def]
        from src.llm.fake import FakeLLM

        try:
            return await self._inner.call(purpose, *a, **k)
        except IndexError:
            if purpose not in self._TAIL:
                raise
            resp = FakeLLM.json(self._TAIL[purpose])
            model = k.get("response_model")
            if model is not None and resp.content:
                resp.parsed = model.model_validate_json(resp.content)
            return resp


@pytest.fixture
def make_run_app():  # type: ignore[no-untyped-def]
    """App với `RunManager` dùng `FakeLLM` (kịch bản mới mỗi run); `gate` tùy chọn chặn B3."""
    from datetime import UTC, datetime

    from src.runs.manager import RunManager
    from tests.runs.test_manager import make_deps

    def _make(gate: Gate | None = None, capacity: int = 1000, **overrides):  # type: ignore[no-untyped-def]
        overrides.setdefault("llm_config_path", Path("config/llm.example.yaml"))
        s = Settings(_env_file=None, ip_hash_secret="test-secret", **overrides)  # type: ignore[call-arg]
        services = build_services(s)

        def factory(cancel, trace):  # type: ignore[no-untyped-def]
            deps = make_deps(cancel, trace)
            deps.llm = _EmptyTailLLM(deps.llm)
            if gate is not None:
                deps.llm = GatedLLM(deps.llm, gate, cancel)
            return deps

        services.run_manager = RunManager(
            services.store, factory, lambda: datetime.now(UTC)
        )

        async def cap(purposes, origin):  # type: ignore[no-untyped-def]
            return capacity

        services.capacity_fn = cap
        return create_app(s, services), services

    return _make
