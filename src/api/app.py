import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.bodylimit import BodyLimitMiddleware
from src.api.errors import install_error_handlers
from src.api.logging import configure_logging, install_request_logging
from src.api.routes_laws import router as laws_router
from src.api.routes_runs import router as runs_router
from src.api.routes_sessions import router as sessions_router
from src.api.services import Services, build_services
from src.api.settings import Settings
from src.jobs.cleanup import cleanup, cleanup_loop
from src.jobs.orphans import mark_orphans
from src.quota.minute import MinuteLimiter
from src.runs.deps import build_deps, make_capacity_fn
from src.runs.manager import RunManager


def create_app(settings: Settings, services: Services) -> FastAPI:
    configure_logging()
    if services.run_manager is None:
        services.run_manager = RunManager(
            services.store,
            lambda c, t: build_deps(services, settings, c, t),
            services.clock,
            langfuse_factory=services.langfuse_factory,
        )
    if services.capacity_fn is None:
        services.capacity_fn = make_capacity_fn(services, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Kho luật nạp chỉ mục BM25 trong RAM trước khi nhận request (plan kho luật
        # Task 10); `InMemoryLawStore` không có `start` nên bỏ qua. Postgres không
        # truy cập được thì khởi động dừng ở đây (spec kho luật mục 9.3).
        start = getattr(services.law_store, "start", None)
        if start is not None:
            await start()
        # mark_orphans chạy trước khi nhận request (spec backend mục 8).
        now = services.clock()
        await mark_orphans(services.store, now)
        await cleanup(services.store, now)
        task = asyncio.get_running_loop().create_task(
            cleanup_loop(services.store, services.clock)
        )
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if services.run_manager is not None:
                await services.run_manager.shutdown()
            close_laws = getattr(services.law_store, "aclose", None)
            if callable(close_laws):
                await close_laws()
            if services.engine is not None:
                await services.engine.dispose()

    app = FastAPI(title="Vietnamese contract risk agent", lifespan=lifespan)
    app.state.settings = settings
    app.state.services = services
    app.state.minute_limiter = MinuteLimiter(
        settings.requests_per_client_per_minute, time.monotonic
    )
    app.state.ip_minute_limiter = MinuteLimiter(
        settings.requests_per_ip_per_minute, time.monotonic
    )

    # Thứ tự: middleware thêm sau nằm ngoài; giới hạn body trong cùng (log thấy 413),
    # log nằm trong CORS để preflight và 413 vẫn có header.
    max_body = settings.upload_max_bytes + 65536
    app.add_middleware(BodyLimitMiddleware, max_body=max_body)
    install_request_logging(app, max_body)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["X-Client-Id", "Content-Type", "Last-Event-ID"],
        allow_credentials=False,
    )
    install_error_handlers(app)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        # Chỉ đọc trạng thái kho luật đã giữ trong RAM, không chạm DB: endpoint này
        # để frontend đánh thức máy chủ ngủ (spec backend mục 12, kho luật mục 9.3).
        laws: str = getattr(services.law_store, "status", "fixture")
        return {"status": "ok", "laws": laws}

    app.include_router(sessions_router)
    app.include_router(runs_router)
    app.include_router(laws_router)
    return app


_settings = Settings()
app = create_app(_settings, build_services(_settings))
