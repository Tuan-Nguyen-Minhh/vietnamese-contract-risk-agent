"""Test bộ chạy eval `run_eval` (plan eval Task 7 Step 1; FakeLLM, không mạng)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import src.evals.runner as runner_module
from src.agent.cancel import CancelToken
from src.agent.context import AgentConfig, AgentDeps
from src.agent.trace import MemoryTraceSink, TraceSink
from src.domain.codes import load_codes
from src.evals.dataset import ContractCase, load_dataset
from src.evals.runner import RunOptions, run_eval
from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse
from src.prompts.loader import PromptSet
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.repo import MemoryLawRepo
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from tests.fakes.langfuse import FakeLangfuse

FIXTURE = Path("tests/fixtures/evals/dataset")
TODAY = date(2026, 12, 9)


def _script() -> dict[str, list[LLMResponse]]:
    """Kịch bản FakeLLM tối thiểu cho một lượt `initial` (mẫu `test_runner` agent)."""
    return {
        "b1.metadata": [
            FakeLLM.json(
                {
                    "contract_type": "mua_ban_hang_hoa",
                    "title": "Hợp đồng mua bán",
                    "parties": [
                        {"id": "p1", "name": "Công ty A", "role_code": "ben_ban"},
                        {"id": "p2", "name": "Công ty B", "role_code": "ben_mua"},
                    ],
                    "signed_date": "2026-03-15",
                    "value": "1 tỷ VND",
                    "uncertain": [],
                    "clause_topics": {"c1": ["phat_vi_pham"]},
                }
            )
        ],
        "b2.plan": [
            FakeLLM.json(
                {
                    "items": [
                        {
                            "clause_ids": ["c1"],
                            "checks": ["illegal", "unfavorable"],
                            "reason": "điều khoản cần kiểm",
                        }
                    ]
                }
            )
        ],
        "b3.loop": [FakeLLM.json({"findings": []})],
        "b4.loop": [FakeLLM.json({"findings": []})],
    }


def _make_deps(llm: FakeLLM, trace: TraceSink, **overrides: object) -> AgentDeps:
    deps = AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore(articles=[]),
        rules_engine=StubRulesEngine(rules=[]),
        checklists=StubChecklists(items=[]),
        trace=trace,
        clock=lambda: 0.0,
        cancel=CancelToken(),
        config=AgentConfig(),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )
    for key, value in overrides.items():
        setattr(deps, key, value)
    return deps


def _factory(**overrides: object) -> Callable[[TraceSink], AgentDeps]:
    def factory(trace: TraceSink) -> AgentDeps:
        return _make_deps(FakeLLM(_script()), trace, **overrides)

    return factory


def _case(contract_id: str = "tst-01") -> ContractCase:
    for case in load_dataset(FIXTURE):
        if case.manifest.id == contract_id:
            return case
    raise AssertionError(contract_id)


def _draft_case() -> ContractCase:
    case = _case()
    manifest = case.manifest.model_copy(
        update={
            "id": "tst-draft",
            "labels": [
                label.model_copy(update={"status": "draft"}) for label in case.manifest.labels
            ],
        }
    )
    return case.model_copy(update={"manifest": manifest})


def _opts(tmp_path: Path, **overrides: Any) -> RunOptions:
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    laws_dir = tmp_path / "laws"
    laws_dir.mkdir(parents=True, exist_ok=True)
    values: dict[str, Any] = {
        "split": "all",
        "contracts": None,
        "repeats": 2,
        "concurrency": 2,
        "langfuse": False,
        "trace_content": False,
        "retry_failed": False,
        "results_root": tmp_path / "results",
        "llm_cfg_path": Path("config/llm.example.yaml"),
        "rules_dir": rules_dir,
        "laws_dir": laws_dir,
    }
    values.update(overrides)
    return RunOptions(**values)


def _count_run_agent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    original = runner_module.run_agent

    async def counting_run_agent(*args: Any, **kwargs: Any) -> Any:
        calls.append(str(args[0].run_id) if args else str(kwargs.get("inp", "")))
        return await original(*args, **kwargs)

    monkeypatch.setattr(runner_module, "run_agent", counting_run_agent)
    return calls


def _run_dir(opts: RunOptions, eval_id: str, contract_id: str, index: int) -> Path:
    return opts.results_root / "runs" / eval_id / contract_id / str(index)


def _last_event(run_dir: Path) -> str:
    lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    return str(json.loads(lines[-1])["event"])


def _has_forbidden_key(payload: Any) -> bool:
    if isinstance(payload, dict):
        return any(
            key in {"anchor", "rationale"} or _has_forbidden_key(value)
            for key, value in payload.items()
        )
    if isinstance(payload, list):
        return any(_has_forbidden_key(item) for item in payload)
    return False


async def test_repeats2_creates_finished_dirs_with_trace(tmp_path: Path) -> None:
    opts = _opts(tmp_path)

    eval_id = await run_eval(opts, _factory(), [_case()], None, TODAY)

    for index in (0, 1):
        run_dir = _run_dir(opts, eval_id, "tst-01", index)
        assert _last_event(run_dir) == "run_finished"
        trace_path = run_dir / "trace.jsonl"
        assert trace_path.exists() and trace_path.read_text(encoding="utf-8").strip()
    config = json.loads(
        (opts.results_root / "runs" / eval_id / "config.json").read_text(encoding="utf-8")
    )
    assert config["parts"]["contracts"] == ["tst-01"]
    assert config["parts"]["repeats"] == 2


async def test_rerun_skips_finished_without_calling_run_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opts = _opts(tmp_path)
    eval_id = await run_eval(opts, _factory(), [_case()], None, TODAY)

    calls = _count_run_agent(monkeypatch)
    again = await run_eval(opts, _factory(), [_case()], None, TODAY)

    assert again == eval_id
    assert calls == []


async def test_unfinished_dir_reruns_only_that_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opts = _opts(tmp_path)
    eval_id = await run_eval(opts, _factory(), [_case()], None, TODAY)

    unfinished = _run_dir(opts, eval_id, "tst-01", 0)
    lines = (unfinished / "events.jsonl").read_text(encoding="utf-8").splitlines()
    (unfinished / "events.jsonl").write_text(
        "\n".join(lines[:2]) + "\n", encoding="utf-8"
    )

    calls = _count_run_agent(monkeypatch)
    await run_eval(opts, _factory(), [_case()], None, TODAY)

    assert len(calls) == 1
    assert _last_event(unfinished) == "run_finished"
    assert _last_event(_run_dir(opts, eval_id, "tst-01", 1)) == "run_finished"


async def test_error_dir_skipped_unless_retry_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opts = _opts(tmp_path)
    eval_id = await run_eval(opts, _factory(), [_case()], None, TODAY)

    error_dir = _run_dir(opts, eval_id, "tst-01", 0)
    error_line = json.dumps(
        {"event": "error", "run_id": "x", "seq": 1, "data": {"code": "internal"}}
    )
    (error_dir / "events.jsonl").write_text(error_line + "\n", encoding="utf-8")

    calls = _count_run_agent(monkeypatch)
    await run_eval(opts, _factory(), [_case()], None, TODAY)
    assert calls == []
    assert _last_event(error_dir) == "error"

    await run_eval(replace(opts, retry_failed=True), _factory(), [_case()], None, TODAY)
    assert len(calls) == 1
    assert _last_event(error_dir) == "run_finished"


async def test_draft_case_is_not_run(tmp_path: Path) -> None:
    opts = _opts(tmp_path, repeats=1)

    eval_id = await run_eval(opts, _factory(), [_draft_case(), _case()], None, TODAY)

    assert _last_event(_run_dir(opts, eval_id, "tst-01", 0)) == "run_finished"
    assert not (opts.results_root / "runs" / eval_id / "tst-draft").exists()


async def test_langfuse_upsert_once_link_per_run_and_clean_expected_output(
    tmp_path: Path,
) -> None:
    fake = FakeLangfuse()
    opts = _opts(tmp_path, langfuse=True)

    eval_id = await run_eval(opts, _factory(), [_case()], fake, TODAY)

    upserts = [c for c in fake.calls if c["method"] == "upsert_dataset_item"]
    links = [c for c in fake.calls if c["method"] == "link_dataset_run"]
    assert len(upserts) == 1
    assert upserts[0]["dataset"] == "contract-eval"
    assert upserts[0]["item_id"] == "tst-01"
    assert upserts[0]["input"] == {
        "contract_id": "tst-01",
        "contract_type": "mua_ban_hang_hoa",
        "run_role": "ben_mua",
    }
    assert not _has_forbidden_key(upserts[0]["expected_output"])
    assert len(links) == 2
    assert {link["run_name"] for link in links} == {eval_id}
    assert {link["item_id"] for link in links} == {"tst-01"}

    trace_calls = [c for c in fake.calls if c["method"] == "trace"]
    all_tags = [tag for call in trace_calls for tag in call["tags"]]
    assert f"eval_id:{eval_id}" in all_tags
    assert "contract_id:tst-01" in all_tags
    assert "run_index:0" in all_tags and "run_index:1" in all_tags
    assert "entry:eval" in all_tags


async def test_existing_config_with_different_parts_raises(tmp_path: Path) -> None:
    opts = _opts(tmp_path)
    eval_id = await run_eval(opts, _factory(), [_case()], None, TODAY)

    config_path = opts.results_root / "runs" / eval_id / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["parts"]["repeats"] = 99
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(RuntimeError):
        await run_eval(opts, _factory(), [_case()], None, TODAY)


async def test_hybrid_law_store_not_synced_raises(tmp_path: Path) -> None:
    repo = MemoryLawRepo([], [], [], {}, {}, None)
    store = HybridLawStore(repo, None, MemoryTraceSink())
    opts = _opts(tmp_path, repeats=1)

    with pytest.raises(RuntimeError, match="Kho luật chưa đồng bộ"):
        await run_eval(opts, _factory(law_store=store), [_case()], None, TODAY)


async def test_hybrid_law_store_concurrent_start_waits_for_first(tmp_path: Path) -> None:
    """Khi concurrency > 1, lượt 2 phải chờ start() xong thay vì thấy empty."""
    from src.retrieval.repo import IndexMeta

    class _SlowStartHybridStore(HybridLawStore):
        def __init__(self) -> None:
            super().__init__(
                MemoryLawRepo(
                    [],
                    [],
                    [],
                    {},
                    {},
                    IndexMeta(
                        corpus_hash="h",
                        embedding_model="m",
                        tokenizer="syllable_bigram",
                        dim=1024,
                        chunk_count=1,
                        synced_at="2026-12-22T00:00:00Z",
                    ),
                ),
                None,
                MemoryTraceSink(),
            )
            self.start_calls = 0
            self._ready = False

        @property
        def status(self) -> str:
            return "ready" if self._ready else "empty"

        async def start(self) -> None:
            self.start_calls += 1
            await asyncio.sleep(0.05)
            self._ready = True

    store = _SlowStartHybridStore()
    opts = _opts(tmp_path, repeats=2, concurrency=2)

    eval_id = await run_eval(opts, _factory(law_store=store), [_case()], None, TODAY)
    assert store.start_calls == 1
    assert (opts.results_root / "runs" / eval_id / "tst-01" / "0" / "events.jsonl").exists()
    assert (opts.results_root / "runs" / eval_id / "tst-01" / "1" / "events.jsonl").exists()


def test_run_options_quick_when_repeats1_or_contracts(tmp_path: Path) -> None:
    assert _opts(tmp_path, repeats=1).quick is True
    assert _opts(tmp_path, contracts=["tst-01"]).quick is True
    assert _opts(tmp_path, repeats=3).quick is False

