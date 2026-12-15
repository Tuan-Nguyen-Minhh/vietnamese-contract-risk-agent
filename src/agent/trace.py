"""Trace sink ghi lại quyết định của agent, không chứa nội dung hợp đồng.

Ngoại lệ duy nhất (spec eval §9.4): sink có `wants_content=True` (Langfuse ở chế độ
nội dung của eval trên hợp đồng mẫu) nhận thêm `record_content`; mọi sink còn lại
bỏ qua mọi lời gọi `record_content`, nên `record` vẫn bị bộ lọc khóa cấm chặn.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, Protocol

from src.domain.types import ContentOrigin

FORBIDDEN_TRACE_KEYS: frozenset[str] = frozenset(
    {"text", "content", "prompt", "quote", "query", "messages"}
)


class TraceSink(Protocol):
    """Ghi lại một sự kiện trace mà không lộ nội dung hợp đồng."""

    wants_content: bool

    def record(self, kind: str, **fields: Any) -> None:
        """Record một trace event; reject keys that may carry contract content."""
        ...

    def record_content(self, kind: str, **fields: Any) -> None:
        """Ghi một sự kiện chứa nội dung; chỉ sink `wants_content` mới được gọi."""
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

    wants_content = False

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        self.records.append({"kind": kind, **fields})

    def record_content(self, kind: str, **fields: Any) -> None:
        """Sink không nhận nội dung: bỏ qua mọi lời gọi (không ghi gì)."""
        return None


class JsonlTraceSink:
    """Sink ghi mỗi trace record thành một dòng JSON, flush sau mỗi dòng."""

    wants_content = False

    def __init__(self, path: Path) -> None:
        self.path: Path = path

    def record(self, kind: str, **fields: Any) -> None:
        check_trace_fields(fields)
        line = json.dumps({"kind": kind, **fields}, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()

    def record_content(self, kind: str, **fields: Any) -> None:
        """Sink không nhận nội dung: bỏ qua mọi lời gọi (không ghi gì)."""
        return None


class CompositeTraceSink:
    """Gộp nhiều sink: lỗi của một sink không chặn các sink còn lại.

    `record` gọi từng sink và đếm lỗi vào `errors`. `record_content` chỉ gọi các
    sink có `wants_content=True`.
    """

    def __init__(self, sinks: list[TraceSink]) -> None:
        self.sinks: list[TraceSink] = list(sinks)
        self.errors: int = 0
        # Thuộc tính (không phải property) để thỏa `TraceSink`; danh sách sink cố
        # định từ lúc tạo nên giá trị này không đổi trong vòng đời của composite.
        self.wants_content: bool = any(
            getattr(sink, "wants_content", False) for sink in self.sinks
        )

    def record(self, kind: str, **fields: Any) -> None:
        for sink in self.sinks:
            try:
                sink.record(kind, **fields)
            except Exception:
                self.errors += 1

    def record_content(self, kind: str, **fields: Any) -> None:
        for sink in self.sinks:
            if not getattr(sink, "wants_content", False):
                continue
            try:
                sink.record_content(kind, **fields)
            except Exception:
                self.errors += 1


Entry = Literal["api", "cli", "eval"]

# Factory tạo sink nội dung (Langfuse): (run_id, content, tags) -> TraceSink.
LangfuseFactory = Callable[[str, bool, dict[str, str]], TraceSink]


class ConfigError(Exception):
    """Cấu hình trace nội dung sai cổng: nội dung chỉ dùng cho eval trên hợp đồng mẫu."""


def build_trace_sinks(
    *,
    entry: Entry,
    content_origin: ContentOrigin,
    trace_content: bool,
    run_id: str,
    base: list[TraceSink],
    langfuse: LangfuseFactory | None,
) -> CompositeTraceSink:
    """Dựng bộ sink cho một lượt chạy; chặn nội dung ngoài eval trên hợp đồng mẫu.

    `trace_content=True` chỉ hợp lệ khi `entry="eval"` và `content_origin="sample"`;
    trường hợp khác ném `ConfigError` trước khi tạo sink nào có nội dung.
    """
    if trace_content and not (entry == "eval" and content_origin == "sample"):
        raise ConfigError("trace_content chỉ dùng cho eval trên hợp đồng mẫu")
    sinks: list[TraceSink] = list(base)
    if langfuse is not None:
        tags: dict[str, str] = {"entry": entry, "content_origin": content_origin}
        sinks.append(langfuse(run_id, trace_content, tags))
    return CompositeTraceSink(sinks)
