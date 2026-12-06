import json
import logging
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.api.errors import error_body, internal_error_response

log = logging.getLogger("api")


def configure_logging() -> None:
    logging.getLogger("uvicorn.access").disabled = True
    if not log.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = True


def install_request_logging(app: FastAPI, max_body: int) -> None:
    @app.middleware("http")
    async def _log(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        response: Response
        length = request.headers.get("content-length")
        if length is not None and length.isdigit() and int(length) > max_body:
            response = JSONResponse(
                error_body("too_large", "Dữ liệu gửi lên quá lớn"), status_code=413
            )
        else:
            try:
                response = await call_next(request)
            except Exception as exc:
                response = internal_error_response(exc)
        route = request.scope.get("route")
        entry = {
            "method": request.method,
            "route": getattr(route, "path", "unmatched"),
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - start) * 1000, 1),
            "size": int(length) if length is not None and length.isdigit() else 0,
        }
        log.info(json.dumps(entry, ensure_ascii=False))
        return response
