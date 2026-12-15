"""`RunManager`: chạy agent nền, ghi sự kiện, đóng run (spec backend mục 8.2, 8.5)."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.agent.cancel import CancelToken
from src.agent.context import AgentDeps, RunInput, RunResult
from src.agent.langfuse_sink import LangfuseTraceSink
from src.agent.runner import run_agent
from src.agent.trace import CompositeTraceSink, LangfuseFactory, TraceSink, build_trace_sinks
from src.runs.broadcast import Broadcaster
from src.runs.sink import PersistingSink
from src.runs.trace import BufferedTraceSink
from src.storage.models import EventRow, RunRow, RunStatus
from src.storage.store import Store

logger = logging.getLogger("runs.manager")

INTERNAL_ERROR = {"code": "internal", "message": "Lỗi hệ thống", "retryable": True}


@dataclass
class _Handle:
    task: "asyncio.Task[None]"
    cancel: CancelToken
    broadcaster: Broadcaster


class RunManager:
    def __init__(
        self,
        store: Store,
        deps_factory: Callable[[CancelToken, TraceSink], AgentDeps],
        clock: Callable[[], datetime],
        langfuse_factory: LangfuseFactory | None = None,
    ) -> None:
        self._store = store
        self._deps_factory = deps_factory
        self._clock = clock
        self._langfuse_factory = langfuse_factory
        self._runs: dict[str, _Handle] = {}

    def broadcaster(self, run_id: str) -> Broadcaster | None:
        h = self._runs.get(run_id)
        return h.broadcaster if h else None

    async def start(self, run: RunRow, inp: RunInput, temp_path: Path | None) -> Broadcaster:
        try:
            cancel = CancelToken()
            buffered = BufferedTraceSink()
            trace = build_trace_sinks(
                entry="api",
                content_origin=inp.content_origin,
                trace_content=False,
                run_id=run.id,
                base=[buffered],
                langfuse=self._langfuse_factory,
            )
            deps = self._deps_factory(cancel, trace)
            broadcaster = Broadcaster()
            sink = PersistingSink(run.id, run.session_id, self._store, broadcaster, cancel.cancel)
            task = asyncio.get_running_loop().create_task(
                self._execute(run, inp, deps, sink, trace, buffered, broadcaster, temp_path)
            )
        except BaseException:
            _unlink(temp_path)
            raise
        self._runs[run.id] = _Handle(task, cancel, broadcaster)
        return broadcaster

    async def cancel(self, run_id: str, timeout_s: float = 70) -> None:
        h = self._runs.get(run_id)
        if h is None:
            return
        h.cancel.cancel()
        done, _ = await asyncio.wait({h.task}, timeout=timeout_s)
        if not done:
            h.task.cancel()
            await asyncio.wait({h.task}, timeout=10)

    async def shutdown(self) -> None:
        tasks = [h.task for h in self._runs.values()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        self._runs.clear()

    async def _execute(
        self,
        run: RunRow,
        inp: RunInput,
        deps: AgentDeps,
        sink: PersistingSink,
        trace: CompositeTraceSink,
        buffered: BufferedTraceSink,
        broadcaster: Broadcaster,
        temp_path: Path | None,
    ) -> None:
        result: RunResult | None = None
        try:
            try:
                result = await run_agent(inp, sink, deps)
            except BaseException as exc:  # gồm cả hủy cứng của task
                logger.error("run crashed run_id=%s type=%s", run.id, type(exc).__name__)
            try:
                await sink.drain()
            except BaseException as exc:
                sink.abort()
                logger.error("drain failed run_id=%s type=%s", run.id, type(exc).__name__)
                sink.failed = True
            await self._finalize(run, result, sink, trace, buffered, broadcaster)
        finally:
            _unlink(temp_path)
            broadcaster.close()
            self._runs.pop(run.id, None)

    async def _finalize(
        self,
        run: RunRow,
        result: RunResult | None,
        sink: PersistingSink,
        trace: CompositeTraceSink,
        buffered: BufferedTraceSink,
        broadcaster: Broadcaster,
    ) -> None:
        crashed = result is None or sink.failed
        status: RunStatus = "error" if result is None else result.status
        if sink.failed:
            status = "error"
        await self._best_effort(
            "finish_run", self._store.finish_run(run.id, status, self._clock())
        )
        snapshot = result.snapshot if result is not None else None
        if snapshot is not None and run.kind != "followup":
            await self._best_effort(
                "save_snapshot",
                self._store.save_snapshot(run.id, snapshot.model_dump(mode="json")),
            )
        await self._best_effort("trace", buffered.flush(self._store, run.id))
        # Đóng sink Langfuse sau khi flush trace vào DB (best-effort, không làm run fail).
        for sub in trace.sinks:
            if isinstance(sub, LangfuseTraceSink):
                try:
                    await asyncio.to_thread(sub.close)
                except Exception as exc:
                    logger.error("langfuse close failed type=%s", type(exc).__name__)
        if crashed:
            row = EventRow(
                run_id=run.id, seq=sink.last_seq + 1, event="error", data=dict(INTERNAL_ERROR)
            )
            await self._best_effort("append_event", self._store.append_event(row))
            broadcaster.publish(row)

    async def _best_effort(self, what: str, coro: Awaitable[object]) -> None:
        try:
            await coro
        except Exception as exc:
            logger.error("%s failed type=%s", what, type(exc).__name__)


def _unlink(path: Path | None) -> None:
    if path is not None:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
