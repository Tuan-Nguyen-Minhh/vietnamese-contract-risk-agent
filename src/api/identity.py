import hashlib
import hmac
import uuid
from dataclasses import dataclass

from fastapi import Request

from src.api.errors import ApiError
from src.api.settings import Settings


@dataclass(frozen=True)
class Client:
    hash: str
    ip_hash: str | None


def _parse_client_id(value: str | None) -> str:
    if value is None:
        raise ApiError(400, "invalid_client_id", "Thiếu hoặc sai mã trình duyệt")
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise ApiError(400, "invalid_client_id", "Thiếu hoặc sai mã trình duyệt") from None
    if str(parsed) != value.lower():
        raise ApiError(400, "invalid_client_id", "Thiếu hoặc sai mã trình duyệt")
    return value.lower()


def _client_ip(request: Request, settings: Settings) -> str | None:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # Một proxy tin cậy nối IP thật vào cuối; phần client tự chèn nằm bên trái.
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            if parts:
                return parts[-1]
    return request.client.host if request.client else None


async def current_client(request: Request) -> Client:
    settings: Settings = request.app.state.settings
    client_id = _parse_client_id(request.headers.get("x-client-id"))
    ip = _client_ip(request, settings)
    ip_hash = (
        hmac.new(settings.ip_hash_secret.encode(), ip.encode(), hashlib.sha256).hexdigest()
        if ip
        else None
    )
    client = Client(hashlib.sha256(client_id.encode()).hexdigest(), ip_hash)
    if not request.app.state.minute_limiter.hit(client.hash):
        raise ApiError(429, "rate_limited", "Bạn gửi yêu cầu quá nhanh, thử lại sau ít phút")
    if client.ip_hash is not None and not request.app.state.ip_minute_limiter.hit(client.ip_hash):
        raise ApiError(429, "rate_limited", "Bạn gửi yêu cầu quá nhanh, thử lại sau ít phút")
    return client
