"""Dọn dữ liệu: session không hoạt động quá 7 ngày, quota cũ (spec backend mục 11)."""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from src.quota.daily import VN_TZ
from src.storage.store import Store

log = logging.getLogger("jobs.cleanup")

RETENTION = timedelta(days=7)
USAGE_KEEP_DAYS = 2
INTERVAL_S = 3600


async def cleanup(store: Store, now: datetime) -> int:
    started = time.monotonic()
    deleted = await store.delete_inactive(now - RETENTION)
    today = now.astimezone(VN_TZ).date()
    await store.delete_usage_before(today - timedelta(days=USAGE_KEEP_DAYS))
    log.info(
        json.dumps(
            {
                "job": "cleanup",
                "deleted_sessions": deleted,
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        )
    )
    return deleted


async def cleanup_loop(
    store: Store, clock: Callable[[], datetime], interval_s: float = INTERVAL_S
) -> None:
    """Gọi `cleanup` định kỳ; lỗi một lượt chỉ log loại lỗi, không dừng vòng lặp."""
    while True:
        await asyncio.sleep(interval_s)
        try:
            await cleanup(store, clock().astimezone(UTC))
        except Exception as exc:
            log.error(json.dumps({"job": "cleanup", "error_type": type(exc).__name__}))
