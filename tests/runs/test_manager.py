import asyncio
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from src.agent.cancel import CancelToken
from src.agent.cli import load_fake_llm
from src.agent.context import AgentConfig, AgentDeps, ContractSource, RunInput
from src.agent.langfuse_sink import LangfuseTraceSink
from src.agent.trace import LangfuseFactory, TraceSink
from src.domain.codes import load_codes
from src.domain.types import RunKind
from src.llm.client import LLMLike
from src.prompts.loader import PromptSet
from src.retrieval.store import InMemoryLawStore
from src.rules_engine.checklists import StubChecklists
from src.rules_engine.engine import StubRulesEngine
from src.runs.manager import RunManager
from src.runs.trace import BufferedTraceSink
from src.storage.memory import InMemoryStore
from src.storage.models import EventRow, RunRow, SessionRow
from tests.fakes.langfuse import FakeLangfuse

CONTRACT = Path("tests/fixtures/contracts/mua_ban_gia.txt").read_text(encoding="utf-8")
FAKE = Path("tests/fixtures/fake_llm/mua_ban_gia.yaml")
NOW = datetime(2026, 12, 5, tzinfo=UTC)
SECRET = "BI_MAT_HOP_DONG"


class CancelBeforeB3:
    """Bọc LLM: hủy token ngay khi gặp lời gọi B3 đầu tiên."""

    def __init__(self, inner: Any, cancel: CancelToken) -> None:
        self._inner, self._cancel = inner, cancel

    async def call(self, purpose: str, *a: Any, **k: Any) -> Any:
        if purpose.startswith("b3"):
            self._cancel.cancel()
        return await self._inner.call(purpose, *a, **k)


class FlakyStore(InMemoryStore):
    def __init__(self, fail_after: int) -> None:
        super().__init__()
        self.fail_after = fail_after
        self.n = 0

    async def append_event(self, ev: EventRow) -> None:
        self.n += 1
        if self.n > self.fail_after and ev.event != "error":
            raise RuntimeError(SECRET)
        await super().append_event(ev)


def make_deps(cancel: CancelToken, trace: TraceSink, wrap: bool = False) -> AgentDeps:
    llm: LLMLike = load_fake_llm(FAKE)
    if wrap:
        llm = CancelBeforeB3(llm, cancel)
    return AgentDeps(
        llm=llm,
        law_store=InMemoryLawStore.load(Path("tests/fixtures/laws/fake_laws.yaml")),
        rules_engine=StubRulesEngine.load(Path("tests/fixtures/rules/fake_rules.yaml")),
        checklists=StubChecklists.load(Path("tests/fixtures/checklists/fake_checklists.yaml")),
        trace=trace,
        clock=time.monotonic,
        cancel=cancel,
        config=AgentConfig(),
        prompts=PromptSet.load(),
        codes=load_codes(),
    )


async def setup(
    store: InMemoryStore,
    kind: RunKind = "initial",
    wrap: bool = False,
    langfuse_factory: LangfuseFactory | None = None,
) -> tuple[RunManager, RunRow, RunInput]:
    await store.create_session(
        SessionRow(
            id="s1", client_hash="h", title="Mới", title_locked=False, role="auto",
            source_kind="sample", sample_id="x", source_name="x",
            created_at=NOW, last_active_at=NOW,
        ),
        None,
    )
    run = RunRow(
        id="r1", session_id="s1", kind=kind, request={}, status="running",
        report_version=1, started_at=NOW, finished_at=None,
    )
    assert await store.create_run_if_idle(run)
    mgr = RunManager(
        store, lambda c, t: make_deps(c, t, wrap), lambda: NOW,
        langfuse_factory=langfuse_factory,
    )
    inp = RunInput(
        run_id="r1", kind="initial", contract=ContractSource(text=CONTRACT),
        content_origin="sample", upload_date=date(2026, 3, 20), report_version=1,
    )
    return mgr, run, inp


async def collect(q: "asyncio.Queue[EventRow | None]", store: InMemoryStore) -> list[EventRow]:
    out: list[EventRow] = []
    while True:
        ev = await asyncio.wait_for(q.get(), 30)
        if ev is None:
            return out
        persisted = {e.seq for e in await store.events_after(ev.run_id, 0)}
        assert ev.seq in persisted  # persist-then-broadcast
        out.append(ev)


async def wait_done(mgr: RunManager) -> None:
    for _ in range(3000):
        if mgr.broadcaster("r1") is None:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("run not finished")


async def test_initial_run_done_with_snapshot_title_and_temp_cleanup(tmp_path: Path) -> None:
    store = InMemoryStore()
    mgr, run, inp = await setup(store)
    tmp = tmp_path / "up.bin"
    tmp.write_bytes(b"x")
    b = await mgr.start(run, inp, tmp)
    events = await collect(b.subscribe(), store)
    await wait_done(mgr)
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs) and seqs[0] == 1
    assert events[-1].event == "run_finished"
    runs = await store.list_runs("s1")
    assert runs[0].status == "done" and runs[0].finished_at == NOW
    assert await store.latest_snapshot("s1") is not None
    sess = await store.get_session("h", "s1")
    assert sess is not None and sess.title == "Hợp đồng mua bán hàng hóa giả"
    assert not tmp.exists()
    assert mgr.broadcaster("r1") is None


async def test_followup_saves_no_snapshot() -> None:
    store = InMemoryStore()
    mgr, run, inp = await setup(store, kind="followup")
    # followup thiếu previous/question -> agent báo lỗi, snapshot None: không lưu
    inp = inp.model_copy(update={"kind": "followup", "question": "hỏi"})
    b = await mgr.start(run, inp, None)
    await collect(b.subscribe(), store)
    await wait_done(mgr)
    assert await store.latest_snapshot("s1") is None


async def test_cancel_before_b3() -> None:
    store = InMemoryStore()
    mgr, run, inp = await setup(store, wrap=True)
    b = await mgr.start(run, inp, None)
    events = await collect(b.subscribe(), store)
    await wait_done(mgr)
    assert events[-1].event == "error" and events[-1].data["code"] == "cancelled"
    assert (await store.list_runs("s1"))[0].status == "error"
    assert await store.latest_snapshot("s1") is not None


async def test_cancel_api_stops_running_task() -> None:
    store = InMemoryStore()
    mgr, run, inp = await setup(store)
    await mgr.start(run, inp, None)
    await mgr.cancel("r1", timeout_s=5)
    await wait_done(mgr)
    assert (await store.list_runs("s1"))[0].status in {"error", "done"}
    await mgr.cancel("missing")  # không lỗi


async def test_store_failure_marks_error_and_emits_internal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = FlakyStore(fail_after=5)
    mgr, run, inp = await setup(store)
    b = await mgr.start(run, inp, None)
    events = await collect(b.subscribe(), store)
    await wait_done(mgr)
    assert events[-1].event == "error" and events[-1].data["code"] == "internal"
    assert events[-1].data == {"code": "internal", "message": "Lỗi hệ thống", "retryable": True}
    assert events[-1].seq == 6
    assert (await store.list_runs("s1"))[0].status == "error"
    assert SECRET not in caplog.text


async def test_trace_buffer_rejects_forbidden_and_flushes() -> None:
    t = BufferedTraceSink()
    t.record("llm_call", purpose="b1", tokens_in=3)
    with pytest.raises(ValueError):
        t.record("llm_call", prompt="x")
    store = InMemoryStore()
    mgr, run, _ = await setup(store)
    await t.flush(store, "r1")
    assert store._traces["r1"] == [{"kind": "llm_call", "purpose": "b1", "tokens_in": 3}]


async def test_run_with_langfuse_factory_content_false_tag_and_close() -> None:
    fake = FakeLangfuse()
    created: list[tuple[bool, dict[str, str]]] = []

    def factory(run_id: str, content: bool, tags: dict[str, str]) -> LangfuseTraceSink:
        created.append((content, tags))
        return LangfuseTraceSink(fake, run_id, content, tags)

    store = InMemoryStore()
    mgr, run, inp = await setup(store, langfuse_factory=factory)
    b = await mgr.start(run, inp, None)
    await collect(b.subscribe(), store)
    await wait_done(mgr)

    assert created, "RunManager phải dựng sink Langfuse qua factory"
    content, tags = created[0]
    assert content is False
    assert tags["entry"] == "api"
    traces = [c for c in fake.calls if c["method"] == "trace"]
    assert traces and "entry:api" in traces[0]["tags"]
    # close() được gọi khi run xong -> flush tới client.
    assert any(c["method"] == "flush" for c in fake.calls)
    # Trace vào DB vẫn qua BufferedTraceSink (base sink), không mất.
    assert store._traces.get("r1")


async def test_shutdown_cancels_tasks() -> None:
    store = InMemoryStore()
    mgr, run, inp = await setup(store)
    await mgr.start(run, inp, None)
    await mgr.shutdown()
    assert mgr.broadcaster("r1") is None
