"""Bộ chạy eval có thể chạy lại (resume) phần dở dang (plan eval Task 7).

Mỗi lượt `(case, i)` ghi vào `runs/<eval_id>/<id>/<i>/` với `events.jsonl`
và `trace.jsonl`. Chạy lại bỏ qua lượt đã kết thúc `run_finished` (và lượt
`error` trừ khi `retry_failed`); thư mục dở dang bị xóa và chạy lại từ đầu.
Trace nội dung chỉ bật qua `build_trace_sinks(entry="eval", ...)` trên
hợp đồng mẫu; Langfuse (nếu có) nhận một `upsert_dataset_item` mỗi case
và một `link_dataset_run` sau mỗi lượt.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from src.agent.context import AgentDeps, ContractSource, RunInput
from src.agent.events import JsonlSink
from src.agent.langfuse_sink import LangfuseTraceSink
from src.agent.runner import run_agent
from src.agent.trace import JsonlTraceSink, LangfuseFactory, TraceSink, build_trace_sinks
from src.evals.config_hash import config_parts, make_eval_id
from src.evals.dataset import ContractCase
from src.llm.langfuse_client import LangfuseLike
from src.retrieval.hybrid import HybridLawStore

RunSplit = Literal["dev", "holdout", "all"]

DATASET_NAME = "contract-eval"


@dataclass
class RunOptions:
    """Tùy chọn một đợt eval; `quick` tự bật khi `repeats == 1` hoặc có `contracts`."""

    split: RunSplit = "all"
    contracts: list[str] | None = None
    repeats: int = 3
    concurrency: int = 2
    langfuse: bool = False
    trace_content: bool = False
    retry_failed: bool = False
    quick: bool = False
    results_root: Path = Path("evals/results")
    llm_cfg_path: Path = Path("config/llm.yaml")
    rules_dir: Path = Path("rules")
    laws_dir: Path = Path("laws")

    def __post_init__(self) -> None:
        if self.repeats == 1 or self.contracts:
            self.quick = True


def _select_cases(cases: list[ContractCase], opts: RunOptions) -> list[ContractCase]:
    """Chỉ case `scorable`, lọc theo `split`/`contracts` của đợt chạy."""
    selected: list[ContractCase] = []
    for case in cases:
        if not case.manifest.scorable:
            continue
        if opts.split != "all" and case.manifest.split != opts.split:
            continue
        if opts.contracts and case.manifest.id not in opts.contracts:
            continue
        selected.append(case)
    return selected


def _last_event_kind(events_path: Path) -> str | None:
    """Tên sự kiện ở dòng cuối `events.jsonl`; hỏng/thiếu thì `None` (coi là dở dang)."""
    try:
        lines = events_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            parsed: object = json.loads(line)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict):
            event = parsed.get("event")
            return event if isinstance(event, str) else None
        return None
    return None


def _should_skip(run_dir: Path, *, retry_failed: bool) -> bool:
    kind = _last_event_kind(run_dir / "events.jsonl")
    if kind == "run_finished":
        return True
    return kind == "error" and not retry_failed


async def _ensure_law_store_ready(
    deps: AgentDeps, started: set[int], lock: asyncio.Lock
) -> None:
    """Nạp kho luật một lần theo từng instance; kho Postgres rỗng thì dừng trước khi chạy.

    Dùng API sẵn có của `HybridLawStore` (`start()` + `status`): InMemory và
    các store giả trong test không có hai thứ này (hoặc `status` khác
    `"empty"`) nên không bị ảnh hưởng. Khóa `lock` tránh race khi nhiều lượt
    song song cùng chờ `start()` lần đầu.
    """
    store = deps.law_store
    async with lock:
        start = getattr(store, "start", None)
        if callable(start) and id(store) not in started:
            result = start()
            if inspect.isawaitable(result):
                await result
            started.add(id(store))
    if isinstance(store, HybridLawStore) and store.status == "empty":
        raise RuntimeError("Kho luật chưa đồng bộ")


def _langfuse_factory(
    client: LangfuseLike | None, *, eval_id: str, contract_id: str, run_index: int
) -> LangfuseFactory | None:
    """Factory sink Langfuse gắn tag `eval_id`/`contract_id`/`run_index` cho lượt này."""
    if client is None:
        return None

    def factory(run_id: str, content: bool, tags: dict[str, str]) -> LangfuseTraceSink:
        merged = {
            **tags,
            "eval_id": eval_id,
            "contract_id": contract_id,
            "run_index": str(run_index),
        }
        return LangfuseTraceSink(client, run_id, content, merged)

    return factory


def _upsert_dataset_item(client: LangfuseLike, case: ContractCase) -> None:
    """Một item mỗi case; nhãn gửi đi bỏ `anchor`/`rationale` để không chép nguyên văn."""
    manifest = case.manifest
    client.upsert_dataset_item(
        dataset=DATASET_NAME,
        item_id=manifest.id,
        input={
            "contract_id": manifest.id,
            "contract_type": manifest.contract_type,
            "run_role": manifest.run_role,
        },
        expected_output={
            "labels": [
                label.model_dump(mode="json", exclude={"rationale", "anchor"})
                for label in manifest.scored_labels
            ]
        },
    )


async def run_eval(
    opts: RunOptions,
    deps_factory: Callable[[TraceSink], AgentDeps],
    cases: list[ContractCase],
    langfuse: LangfuseLike | None,
    today: date,
) -> str:
    """Chạy mọi lượt `(case, i)` chưa xong của đợt eval; trả `eval_id`."""
    selected = _select_cases(cases, opts)
    parts = config_parts(
        cases=selected,
        repeats=opts.repeats,
        llm_cfg_path=opts.llm_cfg_path,
        rules_dir=opts.rules_dir,
        laws_dir=opts.laws_dir,
    )
    eval_id = make_eval_id(parts, today)
    run_root = opts.results_root / "runs" / eval_id
    run_root.mkdir(parents=True, exist_ok=True)

    quick = opts.quick or opts.repeats == 1 or bool(opts.contracts)
    config_path = run_root / "config.json"
    if config_path.exists():
        stored = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(stored, dict) or stored.get("parts") != parts:
            raise RuntimeError(
                f"config.json trong {run_root} khác cấu hình hiện tại; không ghi đè"
            )
    else:
        payload = {"parts": parts, "quick": quick}
        config_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    runnable = [
        (case, index)
        for case in selected
        for index in range(opts.repeats)
        if not _should_skip(
            run_root / case.manifest.id / str(index), retry_failed=opts.retry_failed
        )
    ]
    if langfuse is not None:
        seen: set[str] = set()
        for case, _index in runnable:
            if case.manifest.id not in seen:
                seen.add(case.manifest.id)
                _upsert_dataset_item(langfuse, case)

    semaphore = asyncio.Semaphore(opts.concurrency)
    started_stores: set[int] = set()
    store_lock = asyncio.Lock()

    async def run_one(case: ContractCase, index: int) -> None:
        async with semaphore:
            run_dir = run_root / case.manifest.id / str(index)
            if _should_skip(run_dir, retry_failed=opts.retry_failed):
                return
            run_id = f"eval-{eval_id}-{case.manifest.id}-{index}"
            trace = build_trace_sinks(
                entry="eval",
                content_origin="sample",
                trace_content=opts.trace_content,
                run_id=run_id,
                base=[JsonlTraceSink(run_dir / "trace.jsonl")],
                langfuse=_langfuse_factory(
                    langfuse,
                    eval_id=eval_id,
                    contract_id=case.manifest.id,
                    run_index=index,
                ),
            )
            try:
                deps = deps_factory(trace)
                await _ensure_law_store_ready(deps, started_stores, store_lock)
                if run_dir.exists():
                    shutil.rmtree(run_dir)
                run_dir.mkdir(parents=True, exist_ok=True)
                inp = RunInput(
                    run_id=run_id,
                    kind="initial",
                    contract=ContractSource(path=str(case.input_path), text=None),
                    content_origin="sample",
                    role=case.manifest.run_role,
                    upload_date=case.manifest.upload_date,
                    report_version=1,
                )
                await run_agent(inp, JsonlSink(run_dir / "events.jsonl"), deps)
            finally:
                for sink in trace.sinks:
                    close = getattr(sink, "close", None)
                    if callable(close):
                        await asyncio.to_thread(close)
            if langfuse is not None:
                langfuse.link_dataset_run(
                    dataset=DATASET_NAME,
                    run_name=eval_id,
                    item_id=case.manifest.id,
                    trace_id=run_id,
                )

    await asyncio.gather(*(run_one(case, index) for case, index in runnable))
    return eval_id


__all__ = ["RunOptions", "RunSplit", "run_eval"]
