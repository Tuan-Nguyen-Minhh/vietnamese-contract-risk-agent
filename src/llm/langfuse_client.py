"""Client Langfuse qua interface `LangfuseLike` (plan eval Task 6, chốt API ở Task 11).

`SdkLangfuse` nhận client SDK đã dựng sẵn (dependency injection) và dịch các
phương thức của `LangfuseLike` sang Python SDK thật đã kiểm bằng `inspect`
(Task 11, gói `langfuse==5.3.0`): SDK v5 không còn `trace()`/`observation()`/
`score()`/`upsert_dataset_item()`/`link_dataset_run()` và `flush()` không nhận
tham số. Ánh xạ: trace_id của ta (run_id bất kỳ) được đổi thành trace id
32 ký tự hex của SDK bằng `create_trace_id(seed=run_id)`; observation span/
generation đi qua `start_observation(trace_context=...)`, event qua
`create_event()`, score qua `create_score()`, dataset item qua
`create_dataset_item()` (upsert khi trùng id). Span/generation không kết thúc
ngay khi phát (sink có thể cập nhật cùng id, ví dụ `llm_io` gắn input/output
vào generation đã phát) mà kết thúc ở `flush()`.

Giới hạn đã biết của bản dịch này (ghi trong `docs/eval/frames-review.md`,
chờ người dùng duyệt): SDK v5 không có API công khai liên kết một trace có sẵn
vào dataset run nên `link_dataset_run` chỉ ghi lại liên kết và cảnh báo, không
gọi SDK; tên trace và tags không đặt trực tiếp qua `start_observation` (SDK
dùng `propagate_attributes` theo context) nên được gộp vào metadata của
observation đầu tiên của trace; `flush()` kết thúc mọi span đang mở của client
dùng chung nên kết thúc sớm một lượt chạy khác có thể xảy ra khi nhiều lượt
chạy song song dùng chung một client.

`langfuse_from_env` chỉ trả `SdkLangfuse` khi đủ ba biến môi trường và import
được gói `langfuse`; thiếu hoặc lỗi dựng client thì trả `None`, không bao giờ
ném.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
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


def _end_time_ns(end: datetime) -> int:
    return int(end.timestamp() * 1_000_000_000)


class SdkLangfuse:
    """`LangfuseLike` dịch sang client Langfuse Python SDK v5 đã dựng (tiêm vào)."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._lock = threading.RLock()
        self._sdk_trace_ids: dict[str, str] = {}
        self._traces: dict[str, dict[str, Any]] = {}
        self._observations: dict[str, Any] = {}
        self._observation_ends: dict[str, int] = {}
        self._ended_observations: set[str] = set()
        self._traces_seen_observation: set[str] = set()
        self.dataset_links: list[dict[str, str]] = []

    def _sdk_trace_id(self, trace_id: str) -> str:
        known = self._sdk_trace_ids.get(trace_id)
        if known is not None:
            return known
        create = getattr(self._client, "create_trace_id", None)
        if callable(create):
            sdk_trace_id = str(create(seed=trace_id))
        else:
            sdk_trace_id = hashlib.sha256(trace_id.encode("utf-8")).hexdigest()[:32]
        self._sdk_trace_ids[trace_id] = sdk_trace_id
        return sdk_trace_id

    def trace(self, *, id: str, name: str, tags: list[str], metadata: dict[str, Any]) -> None:
        # SDK v5 không có hàm tạo trace tường minh: trace hình thành từ
        # observation gốc đầu tiên. Ở đây chỉ lưu thông tin (gộp vào metadata
        # của observation đầu) và chốt trace id của SDK.
        with self._lock:
            self._traces[id] = {"name": name, "tags": list(tags), "metadata": dict(metadata)}
            self._sdk_trace_id(id)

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
        with self._lock:
            trace_context: dict[str, Any] = {"trace_id": self._sdk_trace_id(trace_id)}
            if parent_id is not None and parent_id in self._observations:
                parent_sdk_id = getattr(self._observations[parent_id], "id", None)
                if parent_sdk_id is not None:
                    trace_context["parent_span_id"] = parent_sdk_id
            obs_metadata = dict(metadata)
            if trace_id not in self._traces_seen_observation:
                self._traces_seen_observation.add(trace_id)
                info = self._traces.get(trace_id)
                if info is not None:
                    merged = dict(info["metadata"])
                    merged.update(obs_metadata)
                    if info["tags"] and "tags" not in merged:
                        merged["tags"] = list(info["tags"])
                    obs_metadata = merged
            if kind == "event":
                event = self._client.create_event(
                    trace_context=trace_context,
                    name=name,
                    input=input,
                    output=output,
                    metadata=obs_metadata,
                )
                event_end = _end_time_ns(end) if end is not None else None
                event.end(end_time=event_end)
                return
            wrapper = self._observations.get(id)
            if wrapper is None:
                kwargs: dict[str, Any] = {
                    "trace_context": trace_context,
                    "name": name,
                    "as_type": kind,
                    "input": input,
                    "output": output,
                    "metadata": obs_metadata,
                }
                if model is not None:
                    kwargs["model"] = model
                if usage is not None:
                    kwargs["usage_details"] = usage
                if kind == "generation":
                    kwargs["completion_start_time"] = start
                wrapper = self._client.start_observation(**kwargs)
                self._observations[id] = wrapper
            else:
                update_kwargs: dict[str, Any] = {
                    "name": name,
                    "input": input,
                    "output": output,
                    "metadata": obs_metadata,
                }
                if model is not None:
                    update_kwargs["model"] = model
                if usage is not None:
                    update_kwargs["usage_details"] = usage
                if kind == "generation":
                    update_kwargs["completion_start_time"] = start
                wrapper.update(**update_kwargs)
            if end is not None:
                self._observation_ends[id] = _end_time_ns(end)

    def score(self, *, trace_id: str, name: str, value: float, comment: str | None = None) -> None:
        with self._lock:
            sdk_trace_id = self._sdk_trace_id(trace_id)
        self._client.create_score(trace_id=sdk_trace_id, name=name, value=value, comment=comment)

    def upsert_dataset_item(
        self, *, dataset: str, item_id: str, input: dict[str, Any], expected_output: dict[str, Any]
    ) -> None:
        # `create_dataset_item` của SDK v5 upsert nếu item cùng id đã tồn tại.
        self._client.create_dataset_item(
            dataset_name=dataset, id=item_id, input=input, expected_output=expected_output
        )

    def link_dataset_run(self, *, dataset: str, run_name: str, item_id: str, trace_id: str) -> None:
        # SDK v5 không có API công khai liên kết trace có sẵn vào dataset run
        # (việc này do `run_experiment` của SDK quản lý nội bộ): ghi lại liên
        # kết tại adapter và cảnh báo, không gọi SDK. Xem phiếu Task 11.
        with self._lock:
            self.dataset_links.append(
                {
                    "dataset": dataset,
                    "run_name": run_name,
                    "item_id": item_id,
                    "trace_id": trace_id,
                }
            )
        logger.warning(
            "langfuse dataset run link not supported by SDK v5 adapter: dataset=%s run=%s item=%s",
            dataset,
            run_name,
            item_id,
        )

    def flush(self, timeout_s: float) -> None:
        # Kết thúc mọi observation đang mở (kèm thời điểm kết thúc đã biết,
        # nếu có) rồi flush của SDK (không nhận tham số thời gian chờ).
        with self._lock:
            for obs_id, wrapper in self._observations.items():
                if obs_id in self._ended_observations:
                    continue
                wrapper.end(end_time=self._observation_ends.get(obs_id))
                self._ended_observations.add(obs_id)
        self._client.flush()


def langfuse_from_env() -> LangfuseLike | None:
    """Dựng `SdkLangfuse` từ `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_HOST`.

    Thiếu bất kỳ biến nào, import gói `langfuse` thất bại, hoặc SDK từ chối dựng
    client thì trả `None` (sink không bật), không ném. SDK v5 đặt tên tham số
    vùng dữ liệu là `base_url` (`host` chỉ còn là bí danh đã cũ).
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
        client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=host)
    except Exception as exc:
        logger.warning("langfuse client unavailable: %s", type(exc).__name__)
        return None
    return SdkLangfuse(client)
