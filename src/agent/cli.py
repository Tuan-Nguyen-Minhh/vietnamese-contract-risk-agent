"""CLI: `python -m src.agent.cli run <path> ...` (spec agent §6.1; plan agent Task 19).

Chạy một lượt `initial` bằng `run_agent`. Mặc định in mọi sự kiện ra **stdout** theo
định dạng JSONL `{"event", "run_id", "seq", "data"}` (`ensure_ascii=False`), không in
gì khác. Đọc `.env` bằng python-dotenv. `--fake-llm` nạp kịch bản YAML thành `FakeLLM`;
`--origin` mặc định `upload` (an toàn hơn). Kho luật mặc định là bản giả (`--laws`);
`--law-store postgres` dùng kho luật Postgres qua `DATABASE_URL` như backend.
Không bao giờ ghi nội dung hợp đồng vào
`args_summary`/`summary`/`reason`/trace/log (CLAUDE.md §7).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import cast, get_args

import yaml
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncEngine

from src.agent.budget import Budget, BudgetConfig
from src.agent.cancel import CancelToken
from src.agent.context import AgentConfig, AgentDeps, AgentError, ContractSource, RunInput
from src.agent.events import AgentEvent, EventSink, JsonlSink
from src.agent.langfuse_sink import LangfuseTraceSink, make_langfuse_factory
from src.agent.runner import run_agent
from src.agent.trace import (
    JsonlTraceSink,
    MemoryTraceSink,
    TraceSink,
    build_trace_sinks,
)
from src.domain.codes import Codes, load_codes
from src.domain.types import ContentOrigin, RoleCode
from src.guardrails.text import nfc
from src.llm.adapters.base import ChatAdapter
from src.llm.adapters.openai_compat import OpenAICompatAdapter
from src.llm.client import LLMClient, LLMLike
from src.llm.config import load_llm_config
from src.llm.embeddings import EmbeddingClient, OpenAICompatEmbeddingClient
from src.llm.fake import FakeLLM
from src.llm.langfuse_client import langfuse_from_env
from src.llm.types import LLMResponse, Message, ToolCallRequest
from src.prompts.loader import PromptSet
from src.quota.usage import PostgresUsageStore
from src.retrieval.hybrid import HybridLawStore
from src.retrieval.repo import PgLawRepo
from src.retrieval.store import InMemoryLawStore, LawStore
from src.rules_engine.checklists import Checklists, StubChecklists, YamlChecklists
from src.rules_engine.engine import RulesEngine, StubRulesEngine, YamlRulesEngine
from src.storage.postgres import make_engine

#: `RoleCode` — một nguồn duy nhất (CLAUDE.md §6).
ROLE_CODES: tuple[str, ...] = get_args(RoleCode)

#: Giá trị `FakeLLM` nhận cho một lời gọi đã kịch bản hóa.
_ScriptValue = LLMResponse | Exception | Callable[[list[Message]], LLMResponse]

DEFAULT_LAWS = "tests/fixtures/laws/fake_laws.yaml"
DEFAULT_RULES = "tests/fixtures/rules/fake_rules.yaml"
DEFAULT_CHECKLISTS = "tests/fixtures/checklists/fake_checklists.yaml"
DEFAULT_LLM_CONFIG = "config/llm.yaml"
FALLBACK_LLM_CONFIG = "config/llm.example.yaml"

# ---------------------------------------------------------------------------
# Event sinks
# ---------------------------------------------------------------------------


class _StdoutSink:
    """In mỗi sự kiện một dòng JSON (`ensure_ascii=False`), flush ngay."""

    def put(self, ev: AgentEvent) -> None:
        line = json.dumps(ev.model_dump(mode="json"), ensure_ascii=False)
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


class _MultiSink:
    """Đẩy sự kiện vào nhiều sink."""

    def __init__(self, sinks: list[EventSink]) -> None:
        self._sinks = sinks

    def put(self, ev: AgentEvent) -> None:
        for sink in self._sinks:
            sink.put(ev)


# ---------------------------------------------------------------------------
# `--fake-llm`: nạp kịch bản YAML -> FakeLLM
# ---------------------------------------------------------------------------


def _fake_response(content: str | None, tool_calls: list[ToolCallRequest]) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=tool_calls,
        tokens_in=0,
        tokens_out=0,
        provider="fake",
        model="fake",
        latency_ms=0,
    )


def _parse_script_response(entry: object, purpose: str, index: int) -> LLMResponse:
    """Một mục kịch bản YAML -> `LLMResponse`. Không chứa nội dung hợp đồng."""
    where = f"{purpose}[{index}]"
    if isinstance(entry, str):
        return _fake_response(entry, [])
    if not isinstance(entry, dict):
        raise ValueError(f"Kịch bản {where} phải là mapping hoặc chuỗi.")
    raw: dict[str, object] = {str(k): v for k, v in entry.items()}

    if "json" in raw:
        return _fake_response(json.dumps(raw["json"], ensure_ascii=False), [])

    tool_calls_raw: object = None
    if "tool_calls" in raw:
        tool_calls_raw = raw["tool_calls"]
    elif "tool" in raw:
        tool_calls_raw = [
            {
                "name": raw["tool"],
                "arguments": raw.get("arguments", raw.get("args", {})),
            }
        ]

    if tool_calls_raw is not None:
        if not isinstance(tool_calls_raw, list):
            raise ValueError(f"Kịch bản {where}.tool_calls phải là danh sách.")
        calls: list[ToolCallRequest] = []
        for call_index, call in enumerate(tool_calls_raw):
            if not isinstance(call, dict):
                raise ValueError(f"Kịch bản {where}.tool_calls[{call_index}] phải là mapping.")
            name = call.get("name")
            if not isinstance(name, str) or not name:
                raise ValueError(f"Kịch bản {where} thiếu `name` tool.")
            arguments = call.get("arguments", call.get("args", {}))
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=False)
            call_id = call.get("id", f"call_{name}_{call_index}")
            calls.append(
                ToolCallRequest(id=str(call_id), name=name, arguments=arguments)
            )
        content = raw.get("content")
        return _fake_response(content if isinstance(content, str) else None, calls)

    if "content" in raw:
        content = raw["content"]
        return _fake_response(content if isinstance(content, str) else None, [])

    # Mặc định: coi cả mapping là payload JSON.
    return _fake_response(json.dumps(raw, ensure_ascii=False), [])


def load_fake_llm(path: Path) -> FakeLLM:
    """Nạp kịch bản YAML thành `FakeLLM`.

    Cấu trúc: mapping `purpose -> [mục...]`; hoặc `{"purposes": {...}}`.
    Mỗi mục: `{json: ...}`, `{content: ...}`, `{tool_calls: [...]}`, `{tool, arguments}`,
    hoặc chuỗi; mapping trần coi là payload JSON.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Kịch bản FakeLLM phải là mapping: {path}")
    purposes = data.get("purposes", data)
    if not isinstance(purposes, dict):
        raise ValueError(f"Kịch bản FakeLLM thiếu `purposes`: {path}")

    script: dict[str, list[_ScriptValue]] = {}
    for purpose, responses in purposes.items():
        purpose_key = str(purpose)
        if isinstance(responses, list):
            entries: list[object] = list(responses)
        else:
            entries = [responses]
        script[purpose_key] = [
            _parse_script_response(entry, purpose_key, index)
            for index, entry in enumerate(entries)
        ]
    return FakeLLM(script)


# ---------------------------------------------------------------------------
# LLM thật
# ---------------------------------------------------------------------------


def _build_llm_client(config_path: Path, trace: TraceSink) -> LLMClient:
    """Dựng `LLMClient` từ `config/llm.yaml` + `OpenAICompatAdapter`. Không gọi mạng ở đây."""
    cfg = load_llm_config(config_path)
    adapters: dict[str, ChatAdapter] = {p.name: OpenAICompatAdapter() for p in cfg.providers}
    budget = Budget(BudgetConfig(), time.monotonic)
    return LLMClient(cfg=cfg, adapters=adapters, budget=budget, trace=trace)


def _build_postgres_law_store(
    database_url: str, config_path: Path, trace: TraceSink
) -> tuple[HybridLawStore, AsyncEngine]:
    """Kho luật Postgres như backend (plan kho luật Task 10): cùng engine cho repo và
    đếm quota embedding; thiếu khối `embeddings` hoặc biến `${...}` trong `base_url`
    (phát hiện eager lúc dựng client) thì embedder là `None` (chỉ BM25), không dừng
    CLI. Thiếu khóa API theo `api_key_env` là lỗi lazy lúc embed, không nằm ở đây.
    Chưa gọi mạng ở đây."""
    cfg = load_llm_config(config_path if config_path.exists() else Path(FALLBACK_LLM_CONFIG))
    engine = make_engine(database_url)
    embedder: EmbeddingClient | None = None
    if cfg.embeddings is not None:
        try:
            embedder = OpenAICompatEmbeddingClient(
                cfg.embeddings, PostgresUsageStore(engine), trace
            )
        except (KeyError, ValueError):
            embedder = None
    return HybridLawStore(PgLawRepo(engine), embedder, trace), engine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _langfuse_sample_rate() -> float:
    """`LANGFUSE_SAMPLE_RATE` từ môi trường; hỏng/không đặt thì 1.0."""
    try:
        return float(os.environ.get("LANGFUSE_SAMPLE_RATE", "") or 1.0)
    except ValueError:
        return 1.0


def _parse_upload_date(value: str | None) -> date:
    if value is None or not value.strip():
        return date.today()
    return date.fromisoformat(value.strip())


def _clear_file(path: Path) -> None:
    """Xóa file cũ để sink không nối thêm vào nội dung cũ; tạo thư mục cha."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# argparse + run
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.agent.cli",
        description="Agent rà soát hợp đồng tiếng Việt (chạy một lượt `initial`).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Rà soát một hợp đồng.")
    run.add_argument("path", help="Đường dẫn hợp đồng (.txt/.md/.docx/.pdf).")
    run.add_argument(
        "--text-file",
        action="store_true",
        help="Đọc `<path>` là văn bản UTF-8, truyền nội dung thay vì đường dẫn.",
    )
    run.add_argument("--role", default="auto", choices=list(ROLE_CODES), help="Vai trò người dùng.")
    run.add_argument(
        "--origin",
        default="upload",
        choices=["sample", "upload"],
        help="Nguồn nội dung (mặc định `upload`, an toàn hơn).",
    )
    run.add_argument(
        "--upload-date",
        default=None,
        help="Ngày tải lên YYYY-MM-DD (mặc định hôm nay).",
    )
    run.add_argument("--version", type=int, default=None, help="Số phiên bản báo cáo.")
    run.add_argument("--llm-config", default=DEFAULT_LLM_CONFIG, help="File cấu hình LLM YAML.")
    run.add_argument("--fake-llm", default=None, help="Kịch bản FakeLLM YAML.")
    run.add_argument("--laws", default=DEFAULT_LAWS, help="Kho luật YAML (InMemoryLawStore).")
    run.add_argument(
        "--law-store",
        default="fixture",
        choices=["fixture", "postgres"],
        help="Kho luật: `fixture` dùng `--laws`; `postgres` dùng DATABASE_URL như backend.",
    )
    run.add_argument(
        "--rules",
        default=DEFAULT_RULES,
        help="File quy tắc giả (StubRulesEngine) hoặc thư mục `rules/` (YamlRulesEngine).",
    )
    run.add_argument(
        "--checklists",
        default=DEFAULT_CHECKLISTS,
        help="File checklist giả (StubChecklists) hoặc thư mục `checklists/` (YamlChecklists).",
    )
    run.add_argument("--trace", default=None, help="Ghi trace JSONL vào PATH.")
    run.add_argument("--out", default=None, help="Ghi sự kiện JSONL vào PATH (vẫn in stdout).")
    run.add_argument(
        "--langfuse",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Gửi trace lên Langfuse (mặc định bật khi đủ biến môi trường LANGFUSE_*).",
    )
    return parser


def build_rules_engine(path: Path, codes: Codes) -> RulesEngine:
    """Thư mục thì `YamlRulesEngine`, file thì `StubRulesEngine`."""
    if path.is_dir():
        return YamlRulesEngine.load(path, codes)
    return StubRulesEngine.load(path)


def build_checklists(path: Path, codes: Codes) -> Checklists:
    """Thư mục thì `YamlChecklists`, file thì `StubChecklists`."""
    if path.is_dir():
        return YamlChecklists.load(path, codes)
    return StubChecklists.load(path)


async def _run(args: argparse.Namespace) -> int:
    # Kiểm kho luật trước khi đọc hợp đồng: thiếu `DATABASE_URL` thì dừng ngay, không
    # in sự kiện nào ra stdout (stdout là JSONL của lượt chạy).
    database_url = os.environ.get("DATABASE_URL", "")
    if args.law_store == "postgres" and not database_url:
        print("Thiếu DATABASE_URL (đặt trong .env)", file=sys.stderr)
        return 2

    contract_path = str(args.path)
    if bool(args.text_file):
        contract = ContractSource(text=nfc(_read_text_file(Path(contract_path))))
    else:
        contract = ContractSource(path=contract_path)

    origin = cast(ContentOrigin, str(args.origin))
    role = cast(RoleCode, str(args.role))

    inp = RunInput(
        run_id=f"cli-{uuid.uuid4().hex}",
        kind="initial",
        contract=contract,
        content_origin=origin,
        role=role,
        upload_date=_parse_upload_date(args.upload_date),
        report_version=args.version,
    )

    base_trace: TraceSink
    if args.trace:
        trace_path = Path(str(args.trace))
        _clear_file(trace_path)
        base_trace = JsonlTraceSink(trace_path)
    else:
        base_trace = MemoryTraceSink()

    # `--no-langfuse` tắt hẳn; mặc định (None) và `--langfuse` bật khi env đủ khóa.
    lf_client = None if args.langfuse is False else langfuse_from_env()
    lf_factory = (
        make_langfuse_factory(lf_client, sample_rate=_langfuse_sample_rate())
        if lf_client is not None
        else None
    )
    trace = build_trace_sinks(
        entry="cli",
        content_origin=origin,
        trace_content=False,
        run_id=inp.run_id,
        base=[base_trace],
        langfuse=lf_factory,
    )

    llm: LLMLike
    if args.fake_llm:
        llm = load_fake_llm(Path(str(args.fake_llm)))
    else:
        llm = _build_llm_client(Path(str(args.llm_config)), trace)

    law_store: LawStore
    engine: AsyncEngine | None = None
    if args.law_store == "postgres":
        law_store, engine = _build_postgres_law_store(
            database_url, Path(str(args.llm_config)), trace
        )
    else:
        law_store = InMemoryLawStore.load(Path(str(args.laws)))

    codes = load_codes()
    deps = AgentDeps(
        llm=llm,
        law_store=law_store,
        rules_engine=build_rules_engine(Path(str(args.rules)), codes),
        checklists=build_checklists(Path(str(args.checklists)), codes),
        trace=trace,
        clock=time.monotonic,
        cancel=CancelToken(),
        config=AgentConfig(),
        prompts=PromptSet.load(),
        codes=codes,
    )

    sinks: list[EventSink] = [_StdoutSink()]
    if args.out:
        out_path = Path(str(args.out))
        _clear_file(out_path)
        sinks.append(JsonlSink(out_path))

    try:
        try:
            start = getattr(law_store, "start", None)
            if start is not None:
                await start()
        except AgentError:
            # Chỉ lỗi nạp kho luật (`HybridLawStore.start()`, kho Postgres không đọc
            # được) mới bị bắt ở đây; thông báo chung, không kèm nội dung hợp đồng.
            # Lỗi `AgentError` từ `run_agent` bên dưới lan truyền nguyên trạng.
            print("Không truy cập được kho luật", file=sys.stderr)
            return 1
        result = await run_agent(inp, _MultiSink(sinks), deps)
        return 1 if result.status == "error" else 0
    finally:
        # Đóng sink Langfuse (nếu có) để hàng đợi gửi xong trước khi thoát.
        for sub in trace.sinks:
            if isinstance(sub, LangfuseTraceSink):
                try:
                    await asyncio.to_thread(sub.close)
                except Exception:
                    pass
        close_laws = getattr(law_store, "aclose", None)
        if callable(close_laws):
            await close_laws()
        if engine is not None:
            await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """Điểm vào CLI. Trả mã thoát."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return asyncio.run(_run(args))
    parser.error(f"Lệnh không hợp lệ: {args.command}")  # pragma: no cover
    return 2  # pragma: no cover


__all__ = ["build_arg_parser", "load_fake_llm", "main"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
