"""Trace sink ghi lại quyết định của agent, không chứa nội dung hợp đồng."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

FORBIDDEN_TRACE_KEYS: frozenset[str] = frozenset(
    {"text", "content", "prompt", "quote", "query", "messages"}
)


class TraceSink(Protocol):
    """Ghi lại một sự kiện trace mà không lộ nội dung hợp đồng."""

    def record(self, kind: str, **fields: Any) -> None:
        """Record một trace event; reject keys that may carry contract content."""
        ...


def _has_forbidden_key(fields: Mapping[str, Any]) -> bool:
    for key, value in fields.items():
        if key in FORBIDDEN_TRACE_KEYS:
            return True
        if isinstance(value, Mapping):
            if _has_forbidden_key(value):
                return True
        elif isinstance(value, (list, tuple)):
            if any(isinstance(item, Mapping) and _has_forbidden_key(item) for item in value):
                return True
    return False


def check_trace_fields(fields: Mapping[str, Any]) -> None:
    """Ném `ValueError` nếu `fields` chứa khóa có thể mang nội dung hợp đồng.

    Dùng chung cho mọi `TraceSink` ngoài module này để cùng một bộ lọc khóa cấm.
    """
    if _has_forbidden_key(fields):
        raise ValueError("Không ghi vào trace các khóa có thể chứa nội dung hợp đồng.")


class MemoryTraceSink:
    """Sink giữ toàn bộ trace records trong bộ nhớ."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        self.records.append({"kind": kind, **fields})


class JsonlTraceSink:
    """Sink ghi mỗi trace record thành một dòng JSON, flush sau mỗi dòng."""

    def __init__(self, path: Path) -> None:
        self.path: Path = path

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        line = json.dumps({"kind": kind, **fields}, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
