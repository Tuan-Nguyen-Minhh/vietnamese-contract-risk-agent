"""Nạp `events.jsonl` / `trace.jsonl` của một lượt eval thành `RunLog`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from src.agent.events import AgentEvent, RetractedData, RunStats
from src.domain.types import Assumption, Party
from src.report.schema import Finding

RunStatus = Literal["done", "incomplete", "error", "unfinished"]


class RunLog(BaseModel):
    contract_id: str
    index: int
    status: RunStatus
    error_code: str | None
    findings_all: list[Finding]
    findings_pre_b5: list[Finding]
    findings_final: list[Finding]
    retracted: dict[str, str | None]
    parties: list[Party]
    assumptions: list[Assumption]
    stats: RunStats | None
    guardrail: list[dict[str, Any]]
    llm_l1_drops: list[str]
    bm25_only: int


def _schema_message(exc: ValidationError) -> str:
    details = exc.errors(include_url=False, include_context=False, include_input=False)
    rendered: list[str] = []
    for error in details:
        loc = ".".join(str(part) for part in error.get("loc", ()))
        msg = error.get("msg", "dữ liệu không hợp lệ")
        rendered.append(f"{loc}: {msg}" if loc else str(msg))
    return "; ".join(rendered) or str(exc)


def _read_jsonl(path: Path, *, missing_ok: bool = False) -> list[Any]:
    if missing_ok and not path.exists():
        return []
    rows: list[Any] = []
    with path.open(encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                raise ValueError(f"{path}:{line_number}: dòng JSON trống/hỏng")
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: JSON hỏng: {exc.msg}") from exc
    return rows


def _validate_event(raw: Any, path: Path, line_number: int) -> AgentEvent:
    try:
        return AgentEvent.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(
            f"{path}:{line_number}: AgentEvent không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _events(path: Path) -> list[AgentEvent]:
    raw_rows = _read_jsonl(path)
    parsed = [_validate_event(raw, path, index) for index, raw in enumerate(raw_rows, start=1)]
    return sorted(parsed, key=lambda event: event.seq)


def _finding(event: AgentEvent) -> Finding:
    try:
        return Finding.model_validate(event.data)
    except ValidationError as exc:
        raise ValueError(
            f"event seq={event.seq}: Finding không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _retracted(event: AgentEvent) -> RetractedData:
    try:
        return RetractedData.model_validate(event.data)
    except ValidationError as exc:
        raise ValueError(
            f"event seq={event.seq}: RetractedData không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _stats(raw: Any, *, event_seq: int) -> RunStats:
    try:
        return RunStats.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(
            f"event seq={event_seq}: RunStats không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _party(raw: Any, *, event_seq: int) -> Party:
    try:
        return Party.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(
            f"event seq={event_seq}: Party không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _metadata_parties(event: AgentEvent) -> list[Party]:
    return [_party(item, event_seq=event.seq) for item in event.data.get("parties", [])]


def _assumption(event: AgentEvent) -> Assumption:
    try:
        return Assumption.model_validate(event.data)
    except ValidationError as exc:
        raise ValueError(
            f"event seq={event.seq}: Assumption không hợp lệ: {_schema_message(exc)}"
        ) from exc


def _trace(dir: Path) -> list[dict[str, Any]]:
    trace_path = dir / "trace.jsonl"
    raw_rows = _read_jsonl(trace_path, missing_ok=True)
    rows: list[dict[str, Any]] = []
    for line_number, raw in enumerate(raw_rows, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"{trace_path}:{line_number}: trace line phải là JSON object")
        rows.append(raw)
    return rows


def load_run(dir: Path, contract_id: str, index: int) -> RunLog:
    """Đọc một run `events.jsonl`, trace tùy chọn; sự kiện sắp theo `seq`.

    `findings_pre_b5`: finding trước `step_started(step="B5")` đầu tiên; không
    có B5 thì toàn bộ. `retracted` id -> replaced_by. `findings_final` loại
    mọi id đã `finding_retracted`. Nhiều terminal `run_finished` / `error`:
    terminal có `seq` lớn nhất quyết định trạng thái. `error_code` lấy từ
    `data["code"]` khi terminal cuối là `error`. `stats` lấy từ
    `run_finished.data["stats"]` nếu có; không có `run_finished` -> `None`.
    `stats.incomplete` quyết định `incomplete` vs `done` khi terminal cuối là
    `run_finished`. Không có `run_finished` / `error` -> `unfinished`.
    """
    events_path = dir / "events.jsonl"
    events = _events(events_path)

    finding_events = [event for event in events if event.event == "finding"]
    findings_all = [_finding(event) for event in finding_events]

    first_b5 = next(
        (
            event
            for event in events
            if event.event == "step_started" and event.data.get("step") == "B5"
        ),
        None,
    )
    if first_b5 is None:
        findings_pre_b5 = list(findings_all)
    else:
        findings_pre_b5 = [
            _finding(event) for event in finding_events if event.seq < first_b5.seq
        ]

    retracted_events = [event for event in events if event.event == "finding_retracted"]
    retracted_data = [_retracted(event) for event in retracted_events]
    retracted = {item.id: item.replaced_by for item in retracted_data}
    findings_final = [finding for finding in findings_all if finding.id not in retracted]

    parties: list[Party] = []
    metadata_events = [event for event in events if event.event == "metadata"]
    if metadata_events:
        parties = _metadata_parties(metadata_events[-1])

    assumptions = [_assumption(event) for event in events if event.event == "assumption"]

    stats: RunStats | None = None
    finished_events = [event for event in events if event.event == "run_finished"]
    if finished_events:
        last_finished = finished_events[-1]
        raw_stats = last_finished.data.get("stats")
        if raw_stats is not None:
            stats = _stats(raw_stats, event_seq=last_finished.seq)

    terminal_events = [
        event for event in events if event.event in {"run_finished", "error"}
    ]
    status: RunStatus = "unfinished"
    error_code: str | None = None
    if terminal_events:
        terminal = terminal_events[-1]
        if terminal.event == "error":
            status = "error"
            raw_code = terminal.data.get("code")
            if not isinstance(raw_code, str):
                raise ValueError(f"event seq={terminal.seq}: error `code` phải là string")
            error_code = raw_code
        else:
            status = "incomplete" if stats and stats.incomplete else "done"
            error_code = None

    trace = _trace(dir)
    guardrail = [row for row in trace if row.get("kind") == "guardrail"]
    llm_l1_drops = [
        clause_id
        for row in guardrail
        if row.get("check") == "llm_l1" and isinstance(row.get("clause_id"), str)
        for clause_id in [row["clause_id"]]
    ]
    bm25_only = sum(
        row.get("kind") in {"retrieval_search", "retrieval.search"}
        and row.get("mode") == "bm25_only"
        for row in trace
    )

    return RunLog(
        contract_id=contract_id,
        index=index,
        status=status,
        error_code=error_code,
        findings_all=findings_all,
        findings_pre_b5=findings_pre_b5,
        findings_final=findings_final,
        retracted=retracted,
        parties=parties,
        assumptions=assumptions,
        stats=stats,
        guardrail=guardrail,
        llm_l1_drops=llm_l1_drops,
        bm25_only=bm25_only,
    )


__all__ = ["RunLog", "RunStatus", "load_run"]