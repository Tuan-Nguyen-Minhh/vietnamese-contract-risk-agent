"""Phát sự kiện của một lượt chạy tới các subscriber (spec backend mục 8.2)."""

import asyncio

from src.storage.models import EventRow

QUEUE_MAX = 1000


class Broadcaster:
    """Mỗi run một `Broadcaster`; subscriber chậm bị ngắt, client nối lại bằng `after_seq`."""

    def __init__(self) -> None:
        self._subs: list[asyncio.Queue[EventRow | None]] = []
        self._closed = False

    def subscribe(self) -> asyncio.Queue[EventRow | None]:
        q: asyncio.Queue[EventRow | None] = asyncio.Queue(maxsize=QUEUE_MAX)
        if self._closed:
            q.put_nowait(None)
        else:
            self._subs.append(q)
        return q

    def publish(self, ev: EventRow) -> None:
        for q in list(self._subs):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                # Bỏ phần tồn đọng để sentinel chắc chắn vào được; client nối lại qua DB.
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)
                self._subs.remove(q)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for q in self._subs:
            try:
                q.put_nowait(None)
            except asyncio.QueueFull:
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)
        self._subs.clear()
