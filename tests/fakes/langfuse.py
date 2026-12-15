"""Fake `LangfuseLike` cho test: ghi mọi lời gọi, giả lập lỗi/độ trễ."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Literal


class FakeLangfuse:
    """Ghi mọi lời gọi vào `calls`; `fail` ném sau khi ghi, `delay_s` ngủ trước khi ném/trả."""

    def __init__(self, fail: Exception | None = None, delay_s: float = 0.0) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = fail
        self.delay_s = delay_s
        self._lock = threading.Lock()

    def _record(self, method: str, **kwargs: Any) -> None:
        with self._lock:
            self.calls.append({"method": method, **kwargs})
        if self.delay_s > 0:
            time.sleep(self.delay_s)
        if self.fail is not None:
            raise self.fail

    def trace(
        self, *, id: str, name: str, tags: list[str], metadata: dict[str, Any]
    ) -> None:
        self._record("trace", id=id, name=name, tags=tags, metadata=metadata)

    def observation(
        self,
        *,
        trace_id: str,
        id: str,
        parent_id: str | None,
        kind: Literal["span", "generation", "event"],
        name: str,
        start: datetime,
        end: datetime | None,
        metadata: dict[str, Any],
        model: str | None = None,
        usage: dict[str, int] | None = None,
        input: Any = None,
        output: Any = None,
    ) -> None:
        self._record(
            "observation",
            trace_id=trace_id,
            id=id,
            parent_id=parent_id,
            kind=kind,
            name=name,
            start=start,
            end=end,
            metadata=metadata,
            model=model,
            usage=usage,
            input=input,
            output=output,
        )

    def score(
        self, *, trace_id: str, name: str, value: float, comment: str | None = None
    ) -> None:
        self._record("score", trace_id=trace_id, name=name, value=value, comment=comment)

    def upsert_dataset_item(
        self, *, dataset: str, item_id: str, input: dict[str, Any], expected_output: dict[str, Any]
    ) -> None:
        self._record(
            "upsert_dataset_item",
            dataset=dataset,
            item_id=item_id,
            input=input,
            expected_output=expected_output,
        )

    def link_dataset_run(
        self, *, dataset: str, run_name: str, item_id: str, trace_id: str
    ) -> None:
        self._record(
            "link_dataset_run",
            dataset=dataset,
            run_name=run_name,
            item_id=item_id,
            trace_id=trace_id,
        )

    def flush(self, timeout_s: float) -> None:
        self._record("flush", timeout_s=timeout_s)
