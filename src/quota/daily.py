"""Quota theo ngày (UTC+7) trên bảng `quota_usage` qua `Store.incr_quota` (spec backend mục 9)."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.api.errors import ApiError
from src.api.identity import Client
from src.api.settings import Settings
from src.storage.store import Store

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _utcnow() -> datetime:
    return datetime.now(UTC)


class DailyQuota:
    def __init__(
        self,
        store: Store,
        settings: Settings,
        tz: ZoneInfo = VN_TZ,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._store = store
        self._s = settings
        self._tz = tz
        self._clock = clock

    def today(self) -> date:
        return self._clock().astimezone(self._tz).date()

    def resets_at(self) -> datetime:
        return datetime.combine(self.today() + timedelta(days=1), time(0), tzinfo=self._tz)

    def _exhausted(self) -> ApiError:
        return ApiError(429, "quota_exhausted", "Demo đã hết lượt hôm nay", self.resets_at())

    async def _take(self, scope: str, key: str, limit: int) -> None:
        if await self._store.incr_quota(scope, key, self.today(), limit) is None:
            raise self._exhausted()

    async def take_run(self, client: Client) -> None:
        # Lần tăng trước vẫn được tính nếu trần sau đầy (spec §8.1: trừ khi bắt đầu).
        await self._take("client", client.hash, self._s.runs_per_client_per_day)
        if client.ip_hash is not None:
            await self._take("ip", client.ip_hash, self._s.runs_per_ip_per_day)
        await self._take("global", "all", self._s.runs_global_per_day)

    async def take_upload(self, client: Client) -> None:
        await self._take("upload", client.hash, self._s.uploads_per_client_per_day)
        if client.ip_hash is not None:
            await self._take("upload_ip", client.ip_hash, self._s.uploads_per_ip_per_day)
        await self._take("upload_global", "all", self._s.uploads_global_per_day)

    async def left(self, client: Client) -> dict[str, object]:
        day = self.today()
        runs = await self._store.quota_used("client", client.hash, day)
        uploads = await self._store.quota_used("upload", client.hash, day)
        return {
            "runs_left_today": max(0, self._s.runs_per_client_per_day - runs),
            "uploads_left_today": max(0, self._s.uploads_per_client_per_day - uploads),
            "resets_at": self.resets_at().isoformat(),
        }
