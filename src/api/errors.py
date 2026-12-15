import json
import logging
import traceback
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("api")


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, resets_at: datetime | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.resets_at = resets_at


def error_body(code: str, message: str, resets_at: datetime | None = None) -> dict[str, object]:
    err: dict[str, object] = {"code": code, "message": message}
    if resets_at is not None:
        err["resets_at"] = resets_at.isoformat()
    return {"error": err}


def _where(exc: BaseException) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return "unknown"
    last = frames[-1]
    module = last.filename.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".py")
    return f"{module}:{last.lineno}"


def internal_error_response(exc: Exception) -> JSONResponse:
    # Không bao giờ log str(exc): có thể chứa nội dung hợp đồng từ parser.
    log.error(
        json.dumps({"event": "unhandled", "error_type": type(exc).__name__, "where": _where(exc)})
    )
    return JSONResponse(error_body("internal", "Lỗi hệ thống"), status_code=500)


_HTTP_ERRORS = {
    404: ("not_found", "Không tìm thấy"),
    405: ("method_not_allowed", "Phương thức không được hỗ trợ"),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            error_body(exc.code, exc.message, exc.resets_at), status_code=exc.status
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Chỉ log vị trí lỗi; không bao giờ log input/msg (có thể chứa nội dung).
        locs = [".".join(str(x) for x in e.get("loc", ())) for e in exc.errors()]
        log.info(json.dumps({"event": "invalid_request", "loc": locs}, ensure_ascii=False))
        return JSONResponse(error_body("invalid_request", "Yêu cầu không hợp lệ"), status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, message = _HTTP_ERRORS.get(
            exc.status_code, (f"http_{exc.status_code}", "Yêu cầu không thành công")
        )
        return JSONResponse(
            error_body(code, message), status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(Exception)
    async def _internal(_: Request, exc: Exception) -> JSONResponse:
        return internal_error_response(exc)
