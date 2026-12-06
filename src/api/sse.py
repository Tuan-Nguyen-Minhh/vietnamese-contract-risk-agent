"""Định dạng và phát luồng SSE của một lượt chạy (spec backend mục 8.3, 8.4)."""

import asyncio
import json
from collections.abc import AsyncIterator

from src.runs.broadcast import Broadcaster
from src.storage.models import EventRow
from src.storage.store import Store

PING = b": ping\n\n"
TERMINAL = {"run_finished", "error"}


def format_event(ev: EventRow, run_id: str) -> bytes:
    payload = {"event": ev.event, "run_id": run_id, "seq": ev.seq, "data": ev.data}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"event: {ev.event}\nid: {ev.seq}\ndata: {data}\n\n".encode()


async def stream_run(
    store: Store,
    broadcaster: Broadcaster | None,
    run_id: str,
    after_seq: int,
    ping_s: float = 15.0,
) -> AsyncIterator[bytes]:
    """Phát lại sự kiện `seq > after_seq` từ DB, rồi nối tiếp sự kiện mới từ broadcaster.

    Đăng ký hàng đợi trước khi đọc DB để không lọt sự kiện; `last` loại trùng.
    """
    queue = broadcaster.subscribe() if broadcaster is not None else None
    last = after_seq
    for ev in await store.events_after(run_id, after_seq):
        yield format_event(ev, run_id)
        last = ev.seq
        if ev.event in TERMINAL:
            return
    if queue is None:
        return
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), ping_s)
        except TimeoutError:
            yield PING
            continue
        if item is None:
            # Đóng bình thường hoặc bị ngắt vì chậm: đọc DB nốt phần chưa gửi.
            for ev in await store.events_after(run_id, last):
                yield format_event(ev, run_id)
            return
        if item.seq <= last:
            continue
        yield format_event(item, run_id)
        last = item.seq
        if item.event in TERMINAL:
            return
