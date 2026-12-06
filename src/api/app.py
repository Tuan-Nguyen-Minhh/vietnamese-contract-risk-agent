import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.bodylimit import BodyLimitMiddleware
from src.api.errors import install_error_handlers
from src.api.logging import configure_logging, install_request_logging
from src.api.routes_runs import router as runs_router
from src.api.routes_sessions import router as sessions_router
from src.api.services import Services, build_services
from src.api.settings import Settings
from src.quota.minute import MinuteLimiter
from src.runs.deps import build_deps, make_capacity_fn
from src.runs.manager import RunManager


def create_app(settings: Settings, services: Services) -> FastAPI:
    configure_logging()
    if services.run_manager is None:
        services.run_manager = RunManager(
            services.store, lambda c, t: build_deps(services, settings, c, t), services.clock
        )
    if services.capacity_fn is None:
        services.capacity_fn = make_capacity_fn(services, settings)
    app = FastAPI(title="Vietnamese contract risk agent")
    app.state.settings = settings
    app.state.services = services
    app.state.minute_limiter = MinuteLimiter(
        settings.requests_per_client_per_minute, time.monotonic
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
        return {"status": "ok"}

    app.include_router(sessions_router)
    app.include_router(runs_router)
    return app


_settings = Settings()
app = create_app(_settings, build_services(_settings))
