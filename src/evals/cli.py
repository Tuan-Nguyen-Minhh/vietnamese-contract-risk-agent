"""CLI eval: `validate`, `run`, `judge`, `calibrate`."""

from __future__ import annotations

import argparse
import asyncio
import inspect
import os
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import cast

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncEngine

from src.agent.cancel import CancelToken
from src.agent.cli import (
    DEFAULT_LAWS,
    FALLBACK_LLM_CONFIG,
    _build_llm_client,
    _build_postgres_law_store,
    build_checklists,
    build_rules_engine,
    load_fake_llm,
)
from src.agent.context import AgentConfig, AgentDeps
from src.agent.trace import MemoryTraceSink, TraceSink
from src.domain.codes import load_codes
from src.evals.dataset import DATASET_ROOT, load_dataset
from src.evals.judge import _slug, calibrate, judge_eval
from src.evals.runner import RunOptions, RunSplit, run_eval
from src.evals.validate import Issue, validate_dataset
from src.llm.client import LLMLike
from src.llm.config import LLMConfig, load_llm_config
from src.llm.langfuse_client import langfuse_from_env
from src.prompts.loader import PromptSet
from src.retrieval.store import InMemoryLawStore, LawStore


def _render_issue(issue: Issue) -> str:
    level = issue.level.upper()
    contract_id = issue.contract_id if issue.contract_id is not None else "-"
    return f"{level} {contract_id} {issue.code}: {issue.message}"


def _make_deps_factory(
    *,
    llm_config: Path,
    fake_llm: Path | None,
    law_store: LawStore,
    prompts: PromptSet,
    rules_path: Path,
    checklists_path: Path,
) -> Callable[[TraceSink], AgentDeps]:
    """Dựng `AgentDeps` theo trace của từng lượt, dùng lại loader của CLI agent.

    Quy tắc/checklist/prompt/kho luật nạp một lần dùng chung; mỗi lượt nhận
    `LLMClient` mới gắn trace của lượt đó (và `FakeLLM` mới nếu `--fake-llm`,
    vì kịch bản bị tiêu thụ theo từng lượt).
    """
    codes = load_codes()
    rules_engine = build_rules_engine(rules_path, codes)
    checklists = build_checklists(checklists_path, codes)

    def factory(trace: TraceSink) -> AgentDeps:
        llm: LLMLike
        if fake_llm is not None:
            llm = load_fake_llm(fake_llm)
        else:
            llm = _build_llm_client(llm_config, trace)
        return AgentDeps(
            llm=llm,
            law_store=law_store,
            rules_engine=rules_engine,
            checklists=checklists,
            trace=trace,
            clock=time.monotonic,
            cancel=CancelToken(),
            config=AgentConfig(),
            prompts=prompts,
            codes=codes,
        )

    return factory


async def _run_eval_command(args: argparse.Namespace) -> int:
    database_url = os.environ.get("DATABASE_URL", "")
    if args.law_store == "postgres" and not database_url:
        print("Thiếu DATABASE_URL (đặt trong .env)", file=sys.stderr)
        return 2

    llm_config = Path(str(args.llm_config))
    if args.fake_llm is None and not llm_config.exists():
        llm_config = Path(FALLBACK_LLM_CONFIG)

    engine: AsyncEngine | None = None
    law_store: LawStore
    if args.law_store == "postgres":
        # Kho Postgres dùng chung cả đợt; embedder/store ghi trace vào sink
        # bộ nhớ ở đây, trace từng lượt nằm trong `deps.trace` của agent.
        law_store, engine = _build_postgres_law_store(
            database_url, llm_config, MemoryTraceSink()
        )
    else:
        law_store = InMemoryLawStore.load(Path(str(args.laws)))

    lf_client = None if args.langfuse is False else langfuse_from_env()
    if args.langfuse is True and lf_client is None:
        print(
            "Chưa bật được Langfuse (thiếu LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY/LANGFUSE_HOST)",
            file=sys.stderr,
        )

    contracts_arg = str(args.contracts) if args.contracts else ""
    contracts = [item.strip() for item in contracts_arg.split(",") if item.strip()] or None
    trace_content = bool(args.trace_content) or os.environ.get("EVAL_TRACE_CONTENT") == "1"

    opts = RunOptions(
        split=cast(RunSplit, str(args.split)),
        contracts=contracts,
        repeats=int(args.repeats),
        concurrency=int(args.concurrency),
        langfuse=lf_client is not None,
        trace_content=trace_content,
        retry_failed=bool(args.retry_failed),
        results_root=Path(str(args.results_root)),
        llm_cfg_path=llm_config,
        rules_dir=Path(str(args.rules)) if Path(str(args.rules)).is_dir() else Path("rules"),
        laws_dir=Path("laws"),
    )
    factory = _make_deps_factory(
        llm_config=llm_config,
        fake_llm=Path(str(args.fake_llm)) if args.fake_llm else None,
        law_store=law_store,
        prompts=PromptSet.load(),
        rules_path=Path(str(args.rules)),
        checklists_path=Path(str(args.checklists)),
    )
    try:
        eval_id = await run_eval(
            opts, factory, load_dataset(Path(str(args.root))), lf_client, date.today()
        )
    finally:
        if engine is not None:
            await engine.dispose()
    # Task 9 (score/report) chưa có: không --no-score cũng chỉ in eval_id;
    # judge chạy bằng lệnh `judge` riêng (Task 8).
    print(eval_id)
    return 0


def _resolve_llm_config(args: argparse.Namespace) -> Path:
    llm_config = Path(str(args.llm_config))
    if not llm_config.exists():
        llm_config = Path(FALLBACK_LLM_CONFIG)
    return llm_config


def _build_judge_llm(
    llm_config: Path, fake_llm: Path | None
) -> tuple[LLMLike, LLMConfig]:
    """LLM cho judge/calibrate; trace bộ nhớ để đọc `cost_usd` của `llm_call`."""
    cfg = load_llm_config(llm_config)
    if fake_llm is not None:
        return load_fake_llm(fake_llm), cfg
    return _build_llm_client(llm_config, MemoryTraceSink()), cfg


async def _judge_command(args: argparse.Namespace) -> int:
    database_url = os.environ.get("DATABASE_URL", "")
    if args.law_store == "postgres" and not database_url:
        print("Thiếu DATABASE_URL (đặt trong .env)", file=sys.stderr)
        return 2
    llm_config = _resolve_llm_config(args)
    engine: AsyncEngine | None = None
    law_store: LawStore
    if args.law_store == "postgres":
        law_store, engine = _build_postgres_law_store(
            database_url, llm_config, MemoryTraceSink()
        )
    else:
        law_store = InMemoryLawStore.load(Path(str(args.laws)))
    results_root = Path(str(args.results_root))
    try:
        start = getattr(law_store, "start", None)
        if callable(start):
            started = start()
            if inspect.isawaitable(started):
                await started
        llm, llm_cfg = _build_judge_llm(
            llm_config, Path(str(args.fake_llm)) if args.fake_llm else None
        )
        rules_engine = build_rules_engine(Path(str(args.rules)), load_codes())
        await judge_eval(
            str(args.eval_id),
            results_root=results_root,
            cases=load_dataset(Path(str(args.root))),
            llm=llm,
            llm_cfg=llm_cfg,
            engine=rules_engine,
            laws=law_store,
            max_cost_usd=float(args.max_cost),
        )
    finally:
        if engine is not None:
            await engine.dispose()
    print(results_root / "runs" / str(args.eval_id) / "judge.json")
    return 0


async def _calibrate_command(args: argparse.Namespace) -> int:
    llm_config = _resolve_llm_config(args)
    llm, llm_cfg = _build_judge_llm(
        llm_config, Path(str(args.fake_llm)) if args.fake_llm else None
    )
    results_root = Path(str(args.results_root))
    result = await calibrate(
        llm, llm_cfg, Path(str(args.path)), results_dir=results_root
    )
    print(results_root / f"calibration-{_slug(result.model)}-v{result.prompt_version}.json")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="src.evals.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Kiểm chứng dataset eval")
    validate_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    validate_parser.add_argument("--laws", type=Path, default=Path("laws"))
    validate_parser.add_argument("--rules", type=Path, default=Path("rules"))
    validate_parser.add_argument("--strict", action="store_true")

    run_parser = subparsers.add_parser("run", help="Chạy các lượt của một đợt eval")
    run_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    run_parser.add_argument(
        "--split", default="all", choices=["dev", "holdout", "all"], help="Tập hợp đồng."
    )
    run_parser.add_argument(
        "--contracts", default=None, help="Danh sách id hợp đồng, cách nhau dấu phẩy."
    )
    run_parser.add_argument("--repeats", type=int, default=3, help="Số lượt lặp mỗi hợp đồng.")
    run_parser.add_argument("--concurrency", type=int, default=2, help="Số lượt song song.")
    run_parser.add_argument(
        "--langfuse",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Gửi trace/dataset lên Langfuse (mặc định bật khi đủ biến môi trường LANGFUSE_*).",
    )
    run_parser.add_argument(
        "--trace-content",
        action="store_true",
        help=(
            "Ghi nội dung vào trace Langfuse (chỉ eval trên mẫu; hoặc EVAL_TRACE_CONTENT=1)."
        ),
    )
    run_parser.add_argument(
        "--retry-failed", action="store_true", help="Chạy lại cả lượt đã kết thúc `error`."
    )
    run_parser.add_argument(
        "--no-score",
        action="store_true",
        help="Chỉ chạy các lượt, không chấm điểm (score/judge/report chưa có ở Task 7).",
    )
    run_parser.add_argument(
        "--llm-config", default="config/llm.yaml", help="File cấu hình LLM YAML."
    )
    run_parser.add_argument(
        "--fake-llm", default=None, help="Kịch bản FakeLLM YAML (không gọi mạng)."
    )
    run_parser.add_argument(
        "--rules", default="rules", help="Thư mục quy tắc thật hoặc file quy tắc giả."
    )
    run_parser.add_argument(
        "--checklists", default="checklists", help="Thư mục checklist thật hoặc file giả."
    )
    run_parser.add_argument(
        "--laws", default=DEFAULT_LAWS, help="Kho luật YAML khi --law-store fixture."
    )
    run_parser.add_argument(
        "--law-store",
        default="fixture",
        choices=["fixture", "postgres"],
        help="Kho luật: `fixture` dùng --laws; `postgres` dùng DATABASE_URL như backend.",
    )
    run_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )

    judge_parser = subparsers.add_parser(
        "judge", help="Chấm giải thích/đề xuất của một đợt eval bằng LLM giám khảo"
    )
    judge_parser.add_argument("eval_id", help="Mã đợt eval trong runs/<eval_id>.")
    judge_parser.add_argument(
        "--max-cost", type=float, default=2.0, help="Trần chi phí giám khảo (USD)."
    )
    judge_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    judge_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )
    judge_parser.add_argument(
        "--llm-config", default="config/llm.yaml", help="File cấu hình LLM YAML."
    )
    judge_parser.add_argument(
        "--fake-llm", default=None, help="Kịch bản FakeLLM YAML (không gọi mạng)."
    )
    judge_parser.add_argument(
        "--rules", default="rules", help="Thư mục quy tắc thật hoặc file quy tắc giả."
    )
    judge_parser.add_argument(
        "--laws", default=DEFAULT_LAWS, help="Kho luật YAML khi --law-store fixture."
    )
    judge_parser.add_argument(
        "--law-store",
        default="fixture",
        choices=["fixture", "postgres"],
        help="Kho luật: `fixture` dùng --laws; `postgres` dùng DATABASE_URL như backend.",
    )

    calibrate_parser = subparsers.add_parser(
        "calibrate", help="Hiệu chỉnh giám khảo trên evals/judge/calibration.yaml"
    )
    calibrate_parser.add_argument(
        "--path",
        type=Path,
        default=Path("evals/judge/calibration.yaml"),
        help="File bộ hiệu chỉnh YAML.",
    )
    calibrate_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )
    calibrate_parser.add_argument(
        "--llm-config", default="config/llm.yaml", help="File cấu hình LLM YAML."
    )
    calibrate_parser.add_argument(
        "--fake-llm", default=None, help="Kịch bản FakeLLM YAML (không gọi mạng)."
    )

    args = parser.parse_args(argv)
    if args.command == "validate":
        issues = validate_dataset(
            root=args.root,
            laws_dir=args.laws,
            rules_dir=args.rules,
            codes=load_codes(),
        )
        for issue in issues:
            print(_render_issue(issue))
        has_error = any(issue.level == "error" for issue in issues)
        has_warning = any(issue.level == "warning" for issue in issues)
        return int(has_error or (args.strict and has_warning))
    if args.command == "run":
        # Chỉ lệnh `run` cần `.env` (DATABASE_URL/khóa Langfuse); `validate`
        # giữ hermetic như trước và không làm ô nhiễm môi trường của tiến trình.
        load_dotenv()
        return asyncio.run(_run_eval_command(args))
    if args.command == "judge":
        load_dotenv()
        return asyncio.run(_judge_command(args))
    if args.command == "calibrate":
        load_dotenv()
        return asyncio.run(_calibrate_command(args))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
