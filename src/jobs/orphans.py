"""Lượt chạy mồ côi: run còn `running` khi máy chủ khởi động lại (spec backend mục 8)."""

import json
import logging
from datetime import datetime

from src.storage.models import EventRow
from src.storage.store import Store

log = logging.getLogger("jobs.orphans")

INTERRUPTED_MESSAGE = "Lượt chạy bị gián đoạn do máy chủ khởi động lại"


async def mark_orphans(store: Store, now: datetime) -> int:
    """Đánh dấu mọi run `running` là `interrupted`, thêm sự kiện `error`. Chạy lại không đổi gì."""
    marked = 0
    for run in await store.running_runs():
        events = await store.events_after(run.id, 0)
        seq = (events[-1].seq if events else 0) + 1
        await store.append_event(
            EventRow(
                run_id=run.id,
                seq=seq,
                event="error",
                data={"code": "interrupted", "message": INTERRUPTED_MESSAGE, "retryable": True},
            )
        )
        await store.finish_run(run.id, "interrupted", now)
        marked += 1
    log.info(json.dumps({"job": "mark_orphans", "marked": marked}))
    return marked
