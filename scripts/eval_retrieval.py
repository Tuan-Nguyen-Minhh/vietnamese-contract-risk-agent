"""Chạy bộ đo retrieval (spec kho luật §11.2).

Chạy: `uv run python -m scripts.eval_retrieval [--queries evals/retrieval/queries.yaml]
[--laws-dir laws] [--config config/llm.yaml] [--out-dir evals/results]`. Cần `DATABASE_URL`,
`config/llm.yaml` (khối `embeddings`) và khóa embedding. Ghi `retrieval-YYYY-MM-DD.json`
(không chứa nội dung câu hỏi) và in bảng Markdown.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from scripts.laws._io import use_utf8_stdout
from src.agent.trace import MemoryTraceSink
from src.llm.config import load_llm_config
from src.llm.embeddings import OpenAICompatEmbeddingClient
from src.quota.usage import PostgresUsageStore
from src.retrieval.corpus import load_sources
from src.retrieval.eval import EvalQuery, coverage, load_queries, run_eval, scored
from src.retrieval.hybrid import HybridLawStore, SearchMode
from src.retrieval.repo import IndexMeta, PgLawRepo
from src.retrieval.store import PREFER_BONUS, normalize_law
from src.retrieval.tokenize import TOKENIZERS
from src.storage.postgres import make_engine
from src.tools.law_tools import prefer_laws_for

MIN_PER_LAW = 4
MIN_PER_BIG_LAW = 15
BIG_LAWS = ("91/2015/QH13", "36/2005/QH11", "45/2019/QH14")
MIN_MUST_NOT = 10


@dataclass
class EvalEnv:
    make_store: Callable[[SearchMode, str], HybridLawStore]
    meta: IndexMeta
    laws: list[str]
    prefer_bonus: float
    close: Callable[[], Awaitable[None]]


BuildFn = Callable[[argparse.Namespace], Awaitable[EvalEnv]]


def coverage_warnings(qs: list[EvalQuery], laws: list[str]) -> list[str]:
    counts = coverage(qs, sorted(set(laws) | set(BIG_LAWS)))
    in_corpus = {normalize_law(x) for x in laws}
    out: list[str] = []
    for law, n in counts.items():
        if normalize_law(law) not in in_corpus:
            continue
        need = MIN_PER_BIG_LAW if normalize_law(law) in BIG_LAWS else MIN_PER_LAW
        if n < need:
            out.append(f"{law}: {n} câu reviewed, cần ít nhất {need}")
    n_must_not = sum(1 for q in scored(qs) if q.must_not)
    if n_must_not < MIN_MUST_NOT:
        out.append(f"must_not: {n_must_not} câu reviewed, cần ít nhất {MIN_MUST_NOT}")
    return out


def _fmt(x: Any) -> str:
    return "-" if x is None else f"{x:.3f}" if isinstance(x, float) else str(x)


def format_table(results: dict[str, Any]) -> str:
    head = (
        "| mode | tokenizer | n | recall@5 | recall@10 | mrr | must_not | dense ms (mean/p95) |\n"
        "|---|---|---|---|---|---|---|---|\n"
    )
    rows = []
    for key, r in results.items():
        mode, _, tok = key.partition("|")
        if isinstance(r, str):  # unavailable | invalid
            rows.append(f"| {mode} | {tok} | {r} | | | | | |")
            continue
        lat = f"{_fmt(r['dense_latency_ms_mean'])}/{_fmt(r['dense_latency_ms_p95'])}"
        rows.append(
            f"| {mode} | {tok} | {r['n']} | {_fmt(r['recall@5'])} | {_fmt(r['recall@10'])} "
            f"| {_fmt(r['mrr'])} | {r['must_not_violations']} | {lat} |"
        )
    return head + "\n".join(rows)


async def _default_build(args: argparse.Namespace) -> EvalEnv:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("Thiếu DATABASE_URL (đặt trong .env)")
    if not args.config.exists():
        raise SystemExit(f"Không tìm thấy {args.config} (chép từ config/llm.example.yaml)")
    cfg = load_llm_config(args.config)
    if cfg.embeddings is None:
        raise SystemExit(f"{args.config} thiếu khối embeddings")
    engine = make_engine(url)
    repo = PgLawRepo(engine)
    meta = await repo.meta()
    if meta is None:
        await engine.dispose()
        raise SystemExit("Kho luật chưa đồng bộ (chạy scripts.laws.sync_db)")
    embedder = OpenAICompatEmbeddingClient(
        cfg.embeddings, PostgresUsageStore(engine), MemoryTraceSink()
    )

    bonus = PREFER_BONUS if args.prefer_bonus is None else float(args.prefer_bonus)

    def make_store(mode: SearchMode, tokenizer: str) -> HybridLawStore:
        return HybridLawStore(
            repo,
            embedder,
            MemoryTraceSink(),
            mode=mode,
            tokenizer=tokenizer,  # type: ignore[arg-type]
            prefer_bonus=bonus,
        )

    async def _close() -> None:
        await embedder.aclose()
        await engine.dispose()

    laws = [s.law for s in load_sources(args.laws_dir) if s.gated]
    return EvalEnv(make_store, meta, laws, bonus, _close)


async def amain(argv: list[str] | None = None, *, build: BuildFn = _default_build) -> int:
    use_utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--queries", type=Path, default=Path("evals/retrieval/queries.yaml"))
    ap.add_argument("--laws-dir", type=Path, default=Path("laws"))
    ap.add_argument("--config", type=Path, default=Path("config/llm.yaml"))
    ap.add_argument("--out-dir", type=Path, default=Path("evals/results"))
    ap.add_argument("--tokenizers", nargs="+", default=list(TOKENIZERS), choices=sorted(TOKENIZERS))
    ap.add_argument("--prefer-bonus", type=float, default=None)
    ap.add_argument("--use-prefer-laws", action="store_true", default=False)
    args = ap.parse_args(argv)
    load_dotenv()

    queries = load_queries(args.queries)
    if not scored(queries):
        print(f"Không có câu reviewed trong {args.queries}", file=sys.stderr)
        return 1
    prefer_fn = (
        (lambda q: prefer_laws_for(q.contract_type) if q.contract_type else None)
        if args.use_prefer_laws
        else None
    )
    env = await build(args)
    try:
        results = await run_eval(
            queries,
            env.make_store,
            tokenizers=tuple(args.tokenizers),
            prefer_laws_fn=prefer_fn,
        )
    finally:
        await env.close()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / f"retrieval-{date.today().isoformat()}.json"
    payload = {
        "date": date.today().isoformat(),
        "corpus_hash": env.meta.corpus_hash,
        "model": env.meta.embedding_model,
        "stored_tokenizer": env.meta.tokenizer,
        "prefer_bonus": env.prefer_bonus,
        "use_prefer_laws": bool(args.use_prefer_laws),
        "n_queries": len(scored(queries)),
        "results": results,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(format_table(results))
    invalid = [k for k, r in results.items() if r == "invalid"]
    if invalid:
        print(
            "\nCảnh báo: tổ hợp bị lùi nhánh (embedding lỗi hoặc kho thiếu dense), "
            f"không tính số liệu: {', '.join(invalid)}"
        )
    warnings = coverage_warnings(queries, env.laws)
    if warnings:
        print("\nCảnh báo độ phủ của bộ câu hỏi:")
        for w in warnings:
            print(f"- {w}")
    print(f"\nĐã ghi {path}")
    return 0


def main(argv: list[str] | None = None, *, build: BuildFn = _default_build) -> int:
    return asyncio.run(amain(argv, build=build))


if __name__ == "__main__":
    sys.exit(main())
