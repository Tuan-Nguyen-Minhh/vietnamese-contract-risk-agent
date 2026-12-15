"""CLI eval: `validate`, `run`, `score`, `judge`, `report`, `triage`, `calibrate`."""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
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
from src.evals.dataset import DATASET_ROOT, ContractCase, load_dataset
from src.evals.judge import _slug, calibrate, judge_eval
from src.evals.langfuse_push import push_scores
from src.evals.metrics import Summary
from src.evals.report import (
    load_demo_ids,
    load_judge_items,
    promote_baseline,
    score_eval,
    write_report,
)
from src.evals.runner import RunOptions, RunSplit, run_eval
from src.evals.triage import apply_triage, write_triage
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

    results_root = Path(str(args.results_root))
    cases = load_dataset(Path(str(args.root)))
    opts = RunOptions(
        split=cast(RunSplit, str(args.split)),
        contracts=contracts,
        repeats=int(args.repeats),
        concurrency=int(args.concurrency),
        langfuse=lf_client is not None,
        trace_content=trace_content,
        retry_failed=bool(args.retry_failed),
        results_root=results_root,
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
        eval_id = await run_eval(opts, factory, cases, lf_client, date.today())
        print(eval_id)
        if not args.no_score:
            # Task 9: nối score -> judge (chỉ khi judge chạy được) -> report + đẩy score.
            scores = score_eval(eval_id, results_root=results_root, cases=cases)
            await _maybe_judge_after_run(args, llm_config, eval_id, results_root, cases, law_store)
            json_path, md_path = write_report(
                eval_id,
                results_root=results_root,
                cases=cases,
                demo_ids=load_demo_ids(Path("samples/samples.yaml")),
                baseline=_default_baseline(results_root),
                scores=scores,
            )
            print(json_path)
            print(md_path)
            if lf_client is not None:
                judge_items = load_judge_items(results_root / "runs" / eval_id / "judge.json")
                errors = push_scores(lf_client, eval_id, scores, judge_items, cases=cases)
                if errors:
                    print(
                        f"Cảnh báo: đẩy {errors} score lên Langfuse lỗi; báo cáo đã ghi đầy đủ.",
                        file=sys.stderr,
                    )
    finally:
        if engine is not None:
            await engine.dispose()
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


def _load_baseline(path: Path) -> Summary:
    return Summary.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _default_baseline(results_root: Path) -> Summary | None:
    """Baseline mặc định cho chuỗi `run`; file hỏng thì cảnh báo theo loại lỗi và bỏ qua."""
    path = results_root / "baseline.json"
    if not path.exists():
        return None
    try:
        return _load_baseline(path)
    except Exception as exc:
        message = (
            f"Cảnh báo: không đọc được baseline mặc định ({type(exc).__name__}); "
            "bỏ qua chênh lệch."
        )
        print(message, file=sys.stderr)
        return None


def _judge_skip_reason(args: argparse.Namespace, llm_config: Path) -> str | None:
    """Lý do bỏ qua bước judge khi nối `run`; `None` nghĩa là judge chạy được.

    Ruling Task 9: judge cần LLM thật (hoặc kịch bản FakeLLM có `eval.judge`);
    thiếu khóa/config thì ghi nhận bỏ qua có log rõ ràng thay vì làm `run` fail.
    """
    fake_llm = getattr(args, "fake_llm", None)
    if fake_llm:
        try:
            script = getattr(load_fake_llm(Path(str(fake_llm))), "_script", {})
        except Exception as exc:
            return f"không đọc được kịch bản FakeLLM ({type(exc).__name__})"
        if not isinstance(script, dict) or "eval.judge" not in script:
            return "kịch bản FakeLLM không có purpose eval.judge"
        return None
    try:
        cfg = load_llm_config(llm_config)
    except Exception as exc:
        return f"config LLM không đọc được ({type(exc).__name__})"
    by_name = {provider.name: provider for provider in cfg.providers}
    for name in cfg.routes.get("eval.judge", []):
        provider = by_name.get(name)
        if provider is not None and provider.supports_json and os.environ.get(provider.api_key_env):
            return None
    return "thiếu khóa API cho provider eval.judge (khóa nằm trong .env theo api_key_env)"


async def _maybe_judge_after_run(
    args: argparse.Namespace,
    llm_config: Path,
    eval_id: str,
    results_root: Path,
    cases: list[ContractCase],
    law_store: LawStore,
) -> None:
    reason = _judge_skip_reason(args, llm_config)
    if reason is not None:
        print(f"Bỏ qua judge: {reason}.", file=sys.stderr)
        return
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
            eval_id,
            results_root=results_root,
            cases=cases,
            llm=llm,
            llm_cfg=llm_cfg,
            engine=rules_engine,
            laws=law_store,
            max_cost_usd=2.0,
        )
    except Exception as exc:
        # Chỉ ghi loại lỗi: thông điệp lỗi có thể chứa dữ liệu ngoài metadata.
        print(f"Bỏ qua judge vì lỗi {type(exc).__name__}.", file=sys.stderr)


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


def _score_command(args: argparse.Namespace) -> int:
    cases = load_dataset(Path(str(args.root)))
    score_eval(str(args.eval_id), results_root=Path(str(args.results_root)), cases=cases)
    print(str(args.eval_id))
    return 0


def _report_command(args: argparse.Namespace) -> int:
    results_root = Path(str(args.results_root))
    cases = load_dataset(Path(str(args.root)))
    baseline_path: Path | None = None
    if args.baseline:
        baseline_path = Path(str(args.baseline))
        if not baseline_path.exists():
            print(f"Thiếu file baseline: {baseline_path}", file=sys.stderr)
            return 2
    else:
        default_baseline = results_root / "baseline.json"
        baseline_path = default_baseline if default_baseline.exists() else None
    baseline: Summary | None = None
    if baseline_path is not None:
        try:
            baseline = _load_baseline(baseline_path)
        except Exception as exc:
            print(
                f"Baseline không đọc được ({type(exc).__name__}): {baseline_path}",
                file=sys.stderr,
            )
            return 2

    eval_id = str(args.eval_id)
    scores = score_eval(eval_id, results_root=results_root, cases=cases)
    json_path, md_path = write_report(
        eval_id,
        results_root=results_root,
        cases=cases,
        demo_ids=load_demo_ids(Path(str(args.samples))),
        baseline=baseline,
        scores=scores,
    )
    print(json_path)
    print(md_path)

    if not args.no_langfuse:
        client = langfuse_from_env()
        if client is None:
            print(
                "Langfuse chưa bật (thiếu LANGFUSE_*); bỏ qua đẩy score.",
                file=sys.stderr,
            )
        else:
            judge_items = load_judge_items(results_root / "runs" / eval_id / "judge.json")
            errors = push_scores(client, eval_id, scores, judge_items, cases=cases)
            if errors:
                print(
                    f"Cảnh báo: đẩy {errors} score lên Langfuse lỗi; báo cáo đã ghi đầy đủ.",
                    file=sys.stderr,
                )
    if args.promote_baseline:
        try:
            promote_baseline(eval_id, results_root, cases)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"Đã thăng baseline: {results_root / 'baseline.json'}", file=sys.stderr)
    return 0


def _triage_command(args: argparse.Namespace) -> int:
    cases = load_dataset(Path(str(args.root)))
    if args.apply:
        try:
            apply_triage(Path(str(args.apply)), cases)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(str(args.apply))
        return 0
    if not args.eval_id:
        print("triage cần <eval_id> hoặc --apply <file>.", file=sys.stderr)
        return 2
    path = write_triage(
        str(args.eval_id),
        results_root=Path(str(args.results_root)),
        cases=cases,
        out_dir=Path(str(args.out_dir)),
    )
    print(path)
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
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
        help="Chỉ chạy các lượt, không chạy tiếp score/judge/report.",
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

    score_parser = subparsers.add_parser(
        "score", help="Chấm điểm bằng code một đợt eval đã chạy"
    )
    score_parser.add_argument("eval_id", help="Mã đợt eval trong runs/<eval_id>.")
    score_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    score_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )

    report_parser = subparsers.add_parser(
        "report", help="Ghi báo cáo tóm tắt của một đợt eval và đẩy score lên Langfuse"
    )
    report_parser.add_argument("eval_id", help="Mã đợt eval trong runs/<eval_id>.")
    report_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    report_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )
    report_parser.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="File baseline để tính chênh lệch (mặc định dùng baseline.json nếu có).",
    )
    report_parser.add_argument(
        "--promote-baseline",
        action="store_true",
        help="Thăng báo cáo này thành baseline.json (chỉ đợt đầy đủ tập all).",
    )
    report_parser.add_argument(
        "--no-langfuse", action="store_true", help="Không đẩy score lên Langfuse."
    )
    report_parser.add_argument(
        "--samples",
        type=Path,
        default=Path("samples/samples.yaml"),
        help="File samples.yaml để suy nhóm mẫu demo từ eval_id_ref.",
    )

    triage_parser = subparsers.add_parser(
        "triage", help="Sinh hoặc áp phiếu phân loại báo nhầm của một đợt eval"
    )
    triage_parser.add_argument("eval_id", nargs="?", default=None, help="Mã đợt eval.")
    triage_parser.add_argument(
        "--apply", type=Path, default=None, help="Phiếu triage đã đánh dấu để áp quyết định."
    )
    triage_parser.add_argument("--root", type=Path, default=DATASET_ROOT)
    triage_parser.add_argument(
        "--results-root", type=Path, default=Path("evals/results"), help="Thư mục kết quả eval."
    )
    triage_parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("docs/eval/triage"),
        help="Thư mục ghi phiếu phân loại.",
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
    if args.command == "score":
        return _score_command(args)
    if args.command == "report":
        load_dotenv()
        return _report_command(args)
    if args.command == "triage":
        return _triage_command(args)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
