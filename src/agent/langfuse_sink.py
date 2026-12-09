"""`LangfuseTraceSink`: gửi trace sang Langfuse bất đồng bộ (plan eval Task 6).

Mọi lời gọi client chạy trong một luồng nền (`queue.Queue` + thread daemon) nên
`record` không bao giờ chặn; lỗi nền chỉ tăng `errors`. Ngoại lệ duy nhất được
ném ra ngoài là `ValueError` khi `record` chứa khóa cấm trong chế độ không nội
dung (như mọi sink khác). `record_content` chỉ hoạt động khi `content=True`;
khi đó `llm_io` gắn input/output vào generation gần nhất cùng `purpose` và
`tool_io` gắn vào span tool gần nhất cùng tên tool (dòng `tool_call` của
`ToolRunner` không mang `call_id` nên khớp theo hàng đợi FIFO theo tên tool).
"""

from __future__ import annotations

import queue
import random
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from src.agent.trace import LangfuseFactory, check_trace_fields
from src.llm.langfuse_client import LangfuseLike

_SENTINEL: tuple[str, dict[str, Any]] = ("__close__", {})


def _now() -> datetime:
    return datetime.now(UTC)


class LangfuseTraceSink:
    """Cài `TraceSink`: ánh xạ step/llm_call/tool_call/guardrail sang Langfuse."""

    def __init__(
        self,
        client: LangfuseLike,
        run_id: str,
        content: bool,
        tags: dict[str, str],
        sample_rate: float = 1.0,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self._run_id = run_id
        self.wants_content: bool = content
        self._tags: dict[str, str] = dict(tags)
        self.errors: int = 0
        # Quyết định lấy mẫu một lần lúc tạo: `rng() >= sample_rate` thì không gửi gì.
        self._sampled: bool = rng() < sample_rate
        self._queue: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        self._closed: bool = False
        self._lock = threading.Lock()
        # Trạng thái xử lý chỉ luồng nền chạm tới.
        self._trace_created: bool = False
        self._steps: list[dict[str, Any]] = []
        self._generations: dict[str, dict[str, Any]] = {}
        self._tool_spans: dict[str, list[dict[str, Any]]] = {}
        self._thread: threading.Thread | None = None
        if self._sampled:
            self._thread = threading.Thread(
                target=self._worker, name=f"langfuse-sink-{run_id}", daemon=True
            )
            self._thread.start()

    # -- TraceSink ---------------------------------------------------------

    def record(self, kind: str, **fields: Any) -> None:
        if not self.wants_content:
            check_trace_fields(fields)
        if not self._sampled or self._closed:
            return
        self._queue.put_nowait((kind, fields))

    def record_content(self, kind: str, **fields: Any) -> None:
        if not self.wants_content or not self._sampled or self._closed:
            return
        self._queue.put_nowait((f"content:{kind}", fields))

    def close(self, timeout_s: float = 10.0) -> None:
        """Chờ hàng đợi rỗng tối đa `timeout_s`, rồi `client.flush`; quá giờ tính lỗi."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if not self._sampled or self._thread is None:
            return
        self._queue.put_nowait(_SENTINEL)
        self._thread.join(timeout_s)
        if self._thread.is_alive():
            self.errors += max(1, self._queue.qsize())
            return
        try:
            self._client.flush(timeout_s)
        except Exception:
            self.errors += 1

    # -- Luồng nền ---------------------------------------------------------

    def _worker(self) -> None:
        while True:
            kind, fields = self._queue.get()
            try:
                if kind == _SENTINEL[0]:
                    return
                self._process(kind, fields)
            except Exception:
                self.errors += 1
            finally:
                self._queue.task_done()

    def _ensure_trace(self) -> None:
        if self._trace_created:
            return
        self._trace_created = True
        tags = [f"{key}:{value}" for key, value in self._tags.items()]
        self._client.trace(
            id=self._run_id, name="run", tags=tags, metadata=dict(self._tags)
        )

    def _current_step_id(self) -> str | None:
        return self._steps[-1]["id"] if self._steps else None

    def _emit(self, **kwargs: Any) -> str:
        obs_id = str(kwargs.pop("id", None) or uuid.uuid4().hex)
        self._client.observation(trace_id=self._run_id, id=obs_id, **kwargs)
        return obs_id

    def _process(self, kind: str, fields: dict[str, Any]) -> None:
        self._ensure_trace()
        if kind == "step":
            self._process_step(fields)
        elif kind == "llm_call":
            self._process_llm_call(fields)
        elif kind == "tool_call":
            self._process_tool_call(fields)
        elif kind == "content:llm_io":
            self._process_llm_io(fields)
        elif kind == "content:tool_io":
            self._process_tool_io(fields)
        else:
            # guardrail và mọi dòng khác: event (`guardrail` giữ nguyên metadata).
            self._emit(
                parent_id=self._current_step_id(),
                kind="event",
                name=kind,
                start=_now(),
                end=_now(),
                metadata=dict(fields),
            )

    def _process_step(self, fields: dict[str, Any]) -> None:
        step = str(fields.get("step", "step"))
        phase = fields.get("phase")
        if phase == "start":
            span_id = uuid.uuid4().hex
            self._steps.append({"step": step, "id": span_id, "start": _now()})
            self._emit(
                id=span_id,
                parent_id=self._steps[-2]["id"] if len(self._steps) > 1 else None,
                kind="span",
                name=step,
                start=self._steps[-1]["start"],
                end=None,
                metadata={"step": step},
            )
        elif phase == "end":
            for index in range(len(self._steps) - 1, -1, -1):
                if self._steps[index]["step"] != step:
                    continue
                opened = self._steps.pop(index)
                parent_id = self._steps[index - 1]["id"] if index > 0 else None
                self._emit(
                    id=opened["id"],
                    parent_id=parent_id,
                    kind="span",
                    name=step,
                    start=opened["start"],
                    end=_now(),
                    metadata={"step": step},
                )
                break

    def _process_llm_call(self, fields: dict[str, Any]) -> None:
        end = _now()
        latency_ms = fields.get("latency_ms", 0)
        latency = latency_ms if isinstance(latency_ms, (int, float)) else 0
        start = end - timedelta(milliseconds=latency)
        purpose = str(fields.get("purpose", "llm_call"))
        obs: dict[str, Any] = {
            "parent_id": self._current_step_id(),
            "kind": "generation",
            "name": purpose,
            "start": start,
            "end": end,
            "metadata": {
                k: v
                for k, v in fields.items()
                if k not in ("tokens_in", "tokens_out", "model")
            },
            "model": fields.get("model") if isinstance(fields.get("model"), str) else None,
            "usage": {
                "input": int(fields.get("tokens_in", 0) or 0),
                "output": int(fields.get("tokens_out", 0) or 0),
            },
        }
        obs_id = self._emit(**obs)
        self._generations[purpose] = {"id": obs_id, **obs}

    def _process_tool_call(self, fields: dict[str, Any]) -> None:
        end = _now()
        duration_ms = fields.get("duration_ms", 0)
        start = end - timedelta(
            milliseconds=duration_ms if isinstance(duration_ms, (int, float)) else 0
        )
        tool = str(fields.get("tool", "tool_call"))
        obs: dict[str, Any] = {
            "parent_id": self._current_step_id(),
            "kind": "span",
            "name": tool,
            "start": start,
            "end": end,
            "metadata": {k: v for k, v in fields.items() if k != "tool"},
        }
        obs_id = self._emit(**obs)
        self._tool_spans.setdefault(tool, []).append({"id": obs_id, **obs})

    def _process_llm_io(self, fields: dict[str, Any]) -> None:
        purpose = str(fields.get("purpose", ""))
        gen = self._generations.get(purpose)
        if gen is None:
            return
        metadata = dict(gen["metadata"])
        if "tool_calls" in fields:
            metadata["tool_calls"] = fields["tool_calls"]
        self._emit(
            id=gen["id"],
            parent_id=gen["parent_id"],
            kind="generation",
            name=gen["name"],
            start=gen["start"],
            end=gen["end"],
            metadata=metadata,
            model=gen["model"],
            usage=gen["usage"],
            input=fields.get("messages"),
            output=fields.get("output"),
        )

    def _process_tool_io(self, fields: dict[str, Any]) -> None:
        tool = str(fields.get("tool", ""))
        pending = self._tool_spans.get(tool)
        if not pending:
            return
        span = pending.pop(0)
        self._emit(
            id=span["id"],
            parent_id=span["parent_id"],
            kind="span",
            name=span["name"],
            start=span["start"],
            end=span["end"],
            metadata=span["metadata"],
            input=fields.get("args"),
            output=fields.get("result"),
        )


def make_langfuse_factory(
    client: LangfuseLike, sample_rate: float = 1.0
) -> LangfuseFactory:
    """Factory `(run_id, content, tags) -> LangfuseTraceSink` cho `build_trace_sinks`."""

    def factory(run_id: str, content: bool, tags: dict[str, str]) -> LangfuseTraceSink:
        return LangfuseTraceSink(client, run_id, content, tags, sample_rate=sample_rate)

    return factory
