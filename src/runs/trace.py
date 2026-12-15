"""Trace giữ trong bộ nhớ trong lúc chạy, ghi vào DB khi run kết thúc."""

import logging
from typing import Any

from src.agent.trace import check_trace_fields
from src.storage.store import Store

logger = logging.getLogger("runs.trace")


class BufferedTraceSink:
    """Cùng bộ lọc khóa cấm với các sink của agent (`check_trace_fields`)."""

    wants_content = False

    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = []

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        self.lines.append({"kind": kind, **fields})

    def record_content(self, kind: str, **fields: Any) -> None:
        """Sink không nhận nội dung: bỏ qua mọi lời gọi (không ghi gì)."""
        return None

    async def flush(self, store: Store, run_id: str) -> None:
        if not self.lines:
            return
        lines, self.lines = self.lines, []
        await store.append_traces(run_id, lines)
