"""Test bộ đo retrieval và soạn nháp câu hỏi (spec kho luật §11)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import yaml

from scripts import eval_retrieval as er
from scripts.laws import draft_queries as dq
from src.agent.trace import MemoryTraceSink
from src.llm.embeddings import EmbeddingUnavailable, FakeEmbeddingClient
from src.llm.fake import FakeLLM
from src.llm.types import LLMResponse, Message
from src.prompts.loader import PromptSet
from src.retrieval.eval import (
    EvalQuery,
    LawRef,
    coverage,
    load_queries,
    mrr,
    must_not_violations,
    recall_at,
    run_eval,
    scored,
)
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.models import ArticleVersion
from src.retrieval.store import PREFER_BONUS
from tests.retrieval.test_hybrid import LAW, Clock, make_repo

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "laws_pipeline"
A, B, C = (LawRef(law=LAW, article=x) for x in "ABC")


def q(
    qid: str,
    query: str,
    article: str | None,
    status: str = "reviewed",
    must_not: list[LawRef] | None = None,
    on: date = date(2026, 3, 15),
) -> EvalQuery:
    return EvalQuery(
        id=qid,
        query=query,
        style="clause",
        on_date=on,
        group="L1",
        expected=[LawRef(law=LAW, article=article)] if article else [],
        must_not=must_not or [],
        status=status,  # type: ignore[arg-type]
    )


def test_metrics() -> None:
    assert recall_at([A, B, C], [C], 2) == 0.0
    assert recall_at([A, B, C], [C], 3) == 1.0
    assert recall_at([A], [], 5) is None
    assert mrr([A, C], [C]) == 0.5
    assert mrr([A], [C]) == 0.0
    assert mrr([A], []) is None
    assert must_not_violations([A, B], [B]) == 1
    assert must_not_violations([A], []) == 0


def test_scored_and_coverage() -> None:
    qs = [q("1", "x", "1"), q("2", "y", "2", status="draft"), q("3", "z", "1", status="rejected")]
    assert [x.id for x in scored(qs)] == ["1"]
    assert coverage(qs, [LAW, "other"]) == {LAW: 1, "other": 0}


def test_load_queries_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "queries.yaml"
    path.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "q001",
                    "query": "Bên bán giao hàng chậm.",
                    "style": "clause",
                    "on_date": date(2026, 9, 15),
                    "group": "L1",
                    "expected": [{"law": LAW, "article": "1"}],
                    "status": "reviewed",
                    "reviewed_by": "tuan",
                }
            ],
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (loaded,) = load_queries(path)
    assert loaded.must_not == [] and loaded.expected[0].article == "1"
    # Tương thích ngược: YAML cũ không có cross_doc/contract_type dùng mặc định.
    assert loaded.cross_doc is False
    assert loaded.contract_type is None


def test_eval_query_validates_contract_type_and_cross_doc() -> None:
    import pytest
    from pydantic import ValidationError

    ok = EvalQuery(
        id="q900",
        query="Kiểm tra mã loại hợp đồng.",
        style="legal",
        on_date=date(2026, 9, 15),
        group="L2",
        expected=[LawRef(law=LAW, article="1")],
        cross_doc=True,
        contract_type="dich_vu",
    )
    assert ok.cross_doc is True and ok.contract_type == "dich_vu"

    with pytest.raises(ValidationError):
        EvalQuery(
            id="q901",
            query="Mã sai.",
            style="legal",
            on_date=date(2026, 9, 15),
            contract_type="khong_ton_tai",
        )

    with pytest.raises(ValidationError):
        EvalQuery(
            id="q902",
            query="Nhóm sai.",
            style="legal",
            on_date=date(2026, 9, 15),
            group="B9",
        )


def test_repo_queries_yaml_valid_and_covered() -> None:
    from src.retrieval.corpus import load_sources

    qs = load_queries(ROOT / "evals" / "retrieval" / "queries.yaml")
    rev = scored(qs)
    laws = [s.law for s in load_sources(ROOT / "laws") if s.gated]
    assert len(rev) >= 150
    assert er.coverage_warnings(qs, laws) == []
    groups = {item.group for item in rev if item.group is not None}
    assert groups == {f"{p}{i}" for p in "LB" for i in range(1, 6)}
    assert sum(1 for item in rev if item.cross_doc) >= 10


async def test_run_eval_passes_prefer_laws_fn() -> None:
    repo = await make_repo()
    seen: list[tuple[str, list[str] | None]] = []

    class RecordingStore(HybridLawStore):
        async def search(
            self,
            query: str,
            on_date: date,
            k: int,
            prefer_laws: list[str] | None = None,
        ):  # type: ignore[override]
            seen.append((query, prefer_laws))
            return await super().search(query, on_date, k, prefer_laws=prefer_laws)

    def make_store(mode: str, tokenizer: str) -> HybridLawStore:
        return RecordingStore(
            repo,
            FakeEmbeddingClient(),
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,  # type: ignore[arg-type]
            tokenizer=tokenizer,
            prefer_bonus=0.5,
        )

    qs = [
        EvalQuery(
            id="1",
            query="Khoản giả hai",
            style="clause",
            on_date=date(2026, 3, 15),
            expected=[LawRef(law=LAW, article="2")],
            contract_type="dich_vu",
            status="reviewed",
        ),
        EvalQuery(
            id="2",
            query="điều giả số một",
            style="legal",
            on_date=date(2026, 3, 15),
            expected=[LawRef(law=LAW, article="1")],
            contract_type=None,
            status="reviewed",
        ),
    ]

    def prefer_fn(item: EvalQuery) -> list[str] | None:
        return [LAW] if item.contract_type == "dich_vu" else None

    await run_eval(
        qs,
        make_store,
        modes=("bm25",),
        tokenizers=("syllable_bigram",),
        prefer_laws_fn=prefer_fn,
    )
    assert seen == [("Khoản giả hai", [LAW]), ("điều giả số một", None)]


async def test_eval_retrieval_use_prefer_laws_flag(tmp_path: Path) -> None:
    qpath = tmp_path / "queries.yaml"
    qpath.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "q001",
                    "query": "Khoản giả hai",
                    "style": "clause",
                    "on_date": date(2026, 3, 15),
                    "group": "L1",
                    "contract_type": "mua_ban_hang_hoa",
                    "cross_doc": False,
                    "expected": [{"law": LAW, "article": "2"}],
                    "status": "reviewed",
                    "reviewed_by": "tuan",
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    repo = await make_repo()
    seen: list[list[str] | None] = []
    seen_bonus: list[float | None] = []

    class RecordingStore(HybridLawStore):
        async def search(
            self,
            query: str,
            on_date: date,
            k: int,
            prefer_laws: list[str] | None = None,
        ):  # type: ignore[override]
            seen.append(prefer_laws)
            return await super().search(query, on_date, k, prefer_laws=prefer_laws)

    def make_store(mode: str, tokenizer: str, bonus: float) -> HybridLawStore:
        return RecordingStore(
            repo,
            FakeEmbeddingClient(),
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,  # type: ignore[arg-type]
            tokenizer=tokenizer,
            prefer_bonus=bonus,
        )

    async def _noop() -> None:
        return None

    async def build(args) -> er.EvalEnv:  # type: ignore[no-untyped-def]
        seen_bonus.append(args.prefer_bonus)
        bonus = PREFER_BONUS if args.prefer_bonus is None else args.prefer_bonus
        meta = await repo.meta()
        assert meta is not None
        return er.EvalEnv(
            lambda m, t: make_store(m, t, bonus),
            meta,
            [LAW],
            bonus,
            _noop,
        )

    outdir = tmp_path / "results"
    code = await er.amain(
        [
            "--queries",
            str(qpath),
            "--out-dir",
            str(outdir),
            "--tokenizers",
            "syllable_bigram",
            "--use-prefer-laws",
            "--prefer-bonus",
            "0.05",
        ],
        build=build,
    )
    assert code == 0
    assert seen_bonus == [0.05]
    # Ba chế độ bm25, dense, hybrid đều nhận prefer_laws của mua_ban_hang_hoa
    assert len(seen) == 3
    expected_laws = [
        "36/2005/QH11",
        "91/2015/QH13",
        "19/2023/QH15",
        "54/2010/QH12",
        "20/2023/QH15",
    ]
    assert all(p == expected_laws for p in seen)
    (result,) = outdir.glob("retrieval-*.json")
    data = json.loads(result.read_text(encoding="utf-8"))
    assert data["prefer_bonus"] == 0.05
    assert data["use_prefer_laws"] is True


async def test_run_eval_modes_and_by_law() -> None:
    repo = await make_repo()

    def make_store(mode: str, tokenizer: str) -> HybridLawStore:
        return HybridLawStore(
            repo,
            FakeEmbeddingClient(),
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,  # type: ignore[arg-type]
            tokenizer=tokenizer,
        )

    qs = [
        q("1", "Khoản giả hai", "2"),
        q("2", "điều giả số một", "1"),
        q("3", "Khoản giả hai", None, must_not=[LawRef(law=LAW, article="3")]),
    ]
    res = await run_eval(qs, make_store, tokenizers=("syllable_bigram",))
    assert {"bm25|syllable_bigram", "dense|syllable_bigram", "hybrid|syllable_bigram"} <= set(res)
    hyb = res["hybrid|syllable_bigram"]
    assert hyb["must_not_violations"] == 0
    assert hyb["recall@10"] == 1.0 and hyb["mrr"] > 0.5
    assert hyb["by_law"][LAW]["n"] == 3
    assert hyb["dense_latency_ms_mean"] is not None
    bm = res["bm25|syllable_bigram"]
    assert bm["recall@5"] == 1.0 and bm["dense_latency_ms_mean"] is None


async def test_run_eval_marks_unavailable_tokenizer() -> None:
    repo = await make_repo()

    def make_store(mode: str, tokenizer: str) -> HybridLawStore:
        return HybridLawStore(
            repo,
            FakeEmbeddingClient(),
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,
            tokenizer=tokenizer,  # type: ignore[arg-type]
        )

    res = await run_eval(
        [q("1", "Khoản giả hai", "2")],
        make_store,
        modes=("bm25",),
        tokenizers=("syllable_bigram", "no_such_tokenizer"),
    )
    assert res["bm25|no_such_tokenizer"] == "unavailable"
    assert isinstance(res["bm25|syllable_bigram"], dict)


async def test_store_override_does_not_change_default() -> None:
    repo = await make_repo()
    store = HybridLawStore(repo, FakeEmbeddingClient(), MemoryTraceSink(), clock=Clock())
    await store.start()
    hits = await store.search("Khoản giả hai", date(2026, 3, 15), k=3)
    assert hits[0].article == "2"
    only = HybridLawStore(
        repo, FakeEmbeddingClient(), MemoryTraceSink(), clock=Clock(), mode="bm25"
    )
    await only.start()
    assert (await only.search("Khoản giả hai", date(2026, 3, 15), k=3))[0].article == "2"
    assert only.trace.records[-1]["mode"] == "bm25_only"  # type: ignore[attr-defined]


def version(start: date, end: date | None) -> ArticleVersion:
    return ArticleVersion(
        law=LAW,
        article="1",
        version_id="v",
        title="t",
        text="x",
        effective_from=start,
        effective_to=end,
    )


def test_pick_on_date() -> None:
    assert dq.pick_on_date(version(date(2027, 1, 1), None)) == date(2027, 1, 1)
    assert dq.pick_on_date(version(date(2020, 1, 1), date(2030, 6, 30))) == date(2026, 9, 15)
    assert dq.pick_on_date(version(date(2020, 1, 1), date(2025, 6, 30))) == date(2020, 1, 1)


def draft(query: str = "Bên A giao hàng trễ hạn thì bị xử lý thế nào.") -> object:
    return FakeLLM.json({"query": query, "style": "clause", "group": "L1"})


def test_draft_queries_appends_without_overwrite(tmp_path: Path) -> None:
    out = tmp_path / "queries.yaml"
    out.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "q001",
                    "query": "cũ",
                    "style": "legal",
                    "on_date": date(2026, 9, 15),
                    "group": None,
                    "expected": [],
                    "status": "reviewed",
                    "reviewed_by": "tuan",
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    llm = FakeLLM({"eval.draft_queries": [draft(), draft("Câu hỏi khác về điều này, rất khác.")]})
    code = dq.main(
        [
            "--laws-dir",
            str(FIXTURE),
            "--queries",
            str(out),
            "--per-law",
            "2",
            "--law",
            LAW,
            "--seed",
            "1",
        ],
        llm=llm,
    )
    assert code == 0
    items = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert [i["id"] for i in items] == ["q001", "q002", "q003"]
    assert items[0]["query"] == "cũ" and items[0]["status"] == "reviewed"
    new = items[1:]
    assert all(i["status"] == "draft" and i["reviewed_by"] is None for i in new)
    assert all(i["expected"][0]["law"] == LAW for i in new)
    # chỉ nguyên văn điều luật được gửi đi
    for _, msgs in llm.calls:
        assert msgs[1].content and msgs[1].content.startswith("<dieu_luat>")
    assert [c[0] for c in llm.calls] == ["eval.draft_queries"] * 2


async def test_draft_rejects_copied_text() -> None:
    (art2,) = [v for v in dq.load_versions(FIXTURE)[LAW] if v.article == "2"]

    def copy_article(messages: list[Message]) -> LLMResponse:
        lines = (messages[1].content or "").splitlines()
        body = " ".join(lines[2:-1])  # nguyên văn điều, bỏ thẻ và dòng tiêu đề
        return FakeLLM.json({"query": " ".join(body.split()[:8]), "style": "clause", "group": None})

    llm = FakeLLM({"eval.draft_queries": [copy_article, draft()]})
    prompt = PromptSet.load().render([dq.PROMPT_ID])
    assert await dq._draft_one(llm, prompt, art2) is None
    ok = await dq._draft_one(llm, prompt, art2)
    assert ok is not None and ok.style == "clause"
    assert dq.copied_run("a b c d", "x a b c y") == 3


async def test_eval_retrieval_main_and_warnings(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    qpath = tmp_path / "queries.yaml"
    qpath.write_text(
        yaml.safe_dump(
            [
                {
                    "id": "q001",
                    "query": "Khoản giả hai",
                    "style": "clause",
                    "on_date": date(2026, 3, 15),
                    "group": "L1",
                    "expected": [{"law": LAW, "article": "2"}],
                    "status": "reviewed",
                    "reviewed_by": "tuan",
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    repo = await make_repo()

    def make_store(mode: str, tokenizer: str) -> HybridLawStore:
        return HybridLawStore(
            repo,
            FakeEmbeddingClient(),
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,
            tokenizer=tokenizer,  # type: ignore[arg-type]
        )

    async def build(args: object) -> er.EvalEnv:
        meta = await repo.meta()
        assert meta is not None
        return er.EvalEnv(make_store, meta, [LAW], 1 / 65, lambda: _noop())

    async def _noop() -> None:
        return None

    outdir = tmp_path / "results"
    code = await er.amain(
        ["--queries", str(qpath), "--out-dir", str(outdir), "--tokenizers", "syllable_bigram"],
        build=build,
    )
    assert code == 0
    (result,) = outdir.glob("retrieval-*.json")
    data = json.loads(result.read_text(encoding="utf-8"))
    assert data["corpus_hash"] == "h1" and data["model"] == FakeEmbeddingClient().model
    assert "hybrid|syllable_bigram" in data["results"] and "prefer_bonus" in data
    out = capsys.readouterr().out
    assert "| hybrid | syllable_bigram | 1 |" in out
    assert "Khoản giả hai" not in json.dumps(data, ensure_ascii=False)
    assert "Cảnh báo" in out  # mỗi văn bản < 4 câu, < 10 câu must_not


def test_coverage_warnings() -> None:
    qs = [q(str(i), "x", "1") for i in range(3)]
    warns = er.coverage_warnings(qs, [LAW, "91/2015/QH13"])
    text = "\n".join(warns)
    assert LAW in text and "91/2015/QH13" in text and "must_not" in text


def _store_factory(repo: object, emb: FakeEmbeddingClient):  # type: ignore[no-untyped-def]
    def make_store(mode: str, tokenizer: str) -> HybridLawStore:
        return HybridLawStore(
            repo,  # type: ignore[arg-type]
            emb,
            MemoryTraceSink(),
            clock=Clock(),
            mode=mode,  # type: ignore[arg-type]
            tokenizer=tokenizer,
        )

    return make_store


async def test_degraded_embedding_marks_combo_invalid() -> None:
    repo = await make_repo()
    emb = FakeEmbeddingClient(fail=EmbeddingUnavailable("rate_limited"))
    res = await run_eval(
        [q("1", "Khoản giả hai", "2")], _store_factory(repo, emb), tokenizers=("syllable_bigram",)
    )
    assert res["dense|syllable_bigram"] == "invalid"
    assert res["hybrid|syllable_bigram"] == "invalid"
    assert res["bm25|syllable_bigram"]["degraded"] == 0


async def test_healthy_combo_reports_zero_degraded() -> None:
    repo = await make_repo()
    res = await run_eval(
        [q("1", "Khoản giả hai", "2")],
        _store_factory(repo, FakeEmbeddingClient()),
        tokenizers=("syllable_bigram",),
    )
    assert all(r["degraded"] == 0 for r in res.values())


async def test_unknown_mode_raises() -> None:
    import pytest

    repo = await make_repo()
    with pytest.raises(ValueError):
        await run_eval(
            [q("1", "x", "2")],
            _store_factory(repo, FakeEmbeddingClient()),
            modes=("bogus",),  # type: ignore[arg-type]
        )


def test_coverage_thresholds_distinguish_big_and_small() -> None:
    def many(law: str, n: int) -> list[EvalQuery]:
        return [
            EvalQuery(
                id=f"{law}{i}",
                query="x",
                style="clause",
                on_date=date(2026, 9, 15),
                expected=[LawRef(law=law, article="1")],
                status="reviewed",
            )
            for i in range(n)
        ]

    qs = many("91/2015/QH13", 5) + many("99/2020/TEST", 5)
    text = " ".join(er.coverage_warnings(qs, ["91/2015/QH13", "99/2020/TEST"]))
    assert "91/2015/QH13: 5 câu" in text
    assert "99/2020/TEST" not in text


async def test_draft_all_saves_per_law_and_survives_provider_failure(tmp_path: Path) -> None:
    saved: list[int] = []
    versions = dq.load_versions(FIXTURE)
    llm = FakeLLM(
        {"eval.draft_queries": [draft(), RuntimeError("boom"), draft("Câu khác hẳn, ổn.")]}
    )
    new, skipped = await dq.draft_all(
        llm, versions, {LAW: 3}, [], __import__("random").Random(1), lambda n: saved.append(len(n))
    )
    assert len(new) == 2 and skipped == 1
    assert saved == [2]


async def test_override_store_reloads_with_override_tokenizer() -> None:
    repo = await make_repo()
    clock = Clock()
    store = HybridLawStore(
        repo, FakeEmbeddingClient(), MemoryTraceSink(), clock=clock, tokenizer="syllable_bigram"
    )
    await store.start()
    other = await make_repo(corpus_hash="h2", suffix=" MARKERXYZ")
    repo._meta = other._meta  # type: ignore[attr-defined]
    repo._chunks = other._chunks  # type: ignore[attr-defined]
    clock.now += 120
    hits = await store.search("MARKERXYZ", date(2026, 3, 15), k=3)
    assert hits and store.bm25_available
