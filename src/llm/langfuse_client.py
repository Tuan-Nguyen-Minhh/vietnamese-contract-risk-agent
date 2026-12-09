"""Client Langfuse qua interface `LangfuseLike` (plan eval Task 6).

`SdkLangfuse` nhận client SDK đã dựng sẵn (dependency injection) và ủy quyền
cùng tên phương thức, để test bằng stub ghi lời gọi; cách ánh xạ observation
của SDK thật chốt ở Task 11 (phiếu kiểm SDK) — xem ledger eval. `langfuse_from_env`
chỉ trả `SdkLangfuse` khi đủ ba biến môi trường và import được gói `langfuse`;
thiếu hoặc lỗi dựng client thì trả `None`, không bao giờ ném.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any, Literal, Protocol

logger = logging.getLogger("llm.langfuse_client")


class LangfuseLike(Protocol):
    """Phần bề mặt Langfuse mà sink và bộ chạy eval dùng."""

    def trace(self, *, id: str, name: str, tags: list[str], metadata: dict[str, Any]) -> None:
        ...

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
        ...

    def score(self, *, trace_id: str, name: str, value: float, comment: str | None = None) -> None:
        ...

    def upsert_dataset_item(
        self, *, dataset: str, item_id: str, input: dict[str, Any], expected_output: dict[str, Any]
    ) -> None:
        ...

    def link_dataset_run(self, *, dataset: str, run_name: str, item_id: str, trace_id: str) -> None:
        ...

    def flush(self, timeout_s: float) -> None:
        ...


class SdkLangfuse:
    """`LangfuseLike` ủy quyền cho client SDK đã dựng (tiêm vào, không tự dựng)."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def trace(self, *, id: str, name: str, tags: list[str], metadata: dict[str, Any]) -> None:
        self._client.trace(id=id, name=name, tags=tags, metadata=metadata)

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
        self._client.observation(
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

    def score(self, *, trace_id: str, name: str, value: float, comment: str | None = None) -> None:
        self._client.score(trace_id=trace_id, name=name, value=value, comment=comment)

    def upsert_dataset_item(
        self, *, dataset: str, item_id: str, input: dict[str, Any], expected_output: dict[str, Any]
    ) -> None:
        self._client.upsert_dataset_item(
            dataset=dataset, item_id=item_id, input=input, expected_output=expected_output
        )

    def link_dataset_run(self, *, dataset: str, run_name: str, item_id: str, trace_id: str) -> None:
        self._client.link_dataset_run(
            dataset=dataset, run_name=run_name, item_id=item_id, trace_id=trace_id
        )

    def flush(self, timeout_s: float) -> None:
        self._client.flush(timeout_s)


def langfuse_from_env() -> LangfuseLike | None:
    """Dựng `SdkLangfuse` từ `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_HOST`.

    Thiếu bất kỳ biến nào, import gói `langfuse` thất bại, hoặc SDK từ chối dựng
    client thì trả `None` (sink không bật), không ném.
    """
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY", "")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY", "")
    host = os.environ.get("LANGFUSE_HOST", "")
    if not (public_key and secret_key and host):
        return None
    try:
        from langfuse import Langfuse
    except Exception as exc:  # gói chưa cài / import hỏng: tắt sink, không chặn lượt chạy
        logger.warning("langfuse import failed: %s", type(exc).__name__)
        return None
    try:
        client = Langfuse(public_key=public_key, secret_key=secret_key, host=host)
    except Exception as exc:
        logger.warning("langfuse client unavailable: %s", type(exc).__name__)
        return None
    return SdkLangfuse(client)
