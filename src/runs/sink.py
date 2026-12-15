"""`PersistingSink`: ghi DB trước, đẩy tới subscriber sau (spec backend mục 8.2)."""

import asyncio
import logging
from collections.abc import Callable

from src.agent.events import AgentEvent
from src.runs.broadcast import Broadcaster
from src.storage.models import EventRow
from src.storage.store import Store

logger = logging.getLogger("runs.sink")


class PersistingSink:
    """Cài `EventSink`. `put` đồng bộ, không chặn; một task ghi lần lượt theo thứ tự."""

    def __init__(
        self,
        run_id: str,
        session_id: str,
        store: Store,
        broadcaster: Broadcaster,
        on_failure: Callable[[], None] = lambda: None,
    ) -> None:
        self.run_id = run_id
        self.session_id = session_id
        self.failed = False
        self.last_seq = 0  # seq lớn nhất đã ghi và đã phát
        self._store = store
        self._broadcaster = broadcaster
        self._on_failure = on_failure
        self._queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        self._closed = False
        self._writer = asyncio.get_running_loop().create_task(self._write_loop())

    def put(self, ev: AgentEvent) -> None:
        if not self._closed:
            self._queue.put_nowait(ev)

    async def drain(self) -> None:
        if not self._closed:
            self._closed = True
            self._queue.put_nowait(None)
        await self._writer

    def abort(self) -> None:
        self._closed = True
        self._writer.cancel()

    async def _write_loop(self) -> None:
        while True:
            ev = await self._queue.get()
            if ev is None:
                return
            if self.failed:
                continue
            try:
                row = EventRow(run_id=ev.run_id, seq=ev.seq, event=ev.event, data=ev.data)
                await self._store.append_event(row)
                self.last_seq = ev.seq
                self._broadcaster.publish(row)
                if ev.event == "metadata":
                    title = ev.data.get("title")
                    if isinstance(title, str) and title.strip():
                        await self._store.set_auto_title(self.session_id, title)
            except Exception as exc:
                logger.error("sink failure run_id=%s type=%s", self.run_id, type(exc).__name__)
                self.failed = True
                self._on_failure()
