"""Tool registry và `ToolRunner` (spec agent §9, plan agent Task 6).

Mỗi tool là một hàm async thuần + model Pydantic input/output. `ToolRunner` kiểm tra
tool được phép ở bước hiện tại (`allowed`), validate tham số, chạy với timeout, phát
`tool_call`/`tool_result`, trừ ngân sách và ghi trace. `args_summary` và `summary`
không bao giờ chứa nội dung hợp đồng; lỗi trả về LLM là chuỗi tiếng Việt ngắn, không
lộ giá trị đầu vào. Không ném lỗi ra ngoài trừ `BudgetExhausted`, `Cancelled`
và `asyncio.CancelledError`.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from src.agent.budget import Budget, BudgetExhausted
from src.agent.cancel import Cancelled
from src.agent.events import Emitter, ToolCallData, ToolResultData
from src.agent.trace import TraceSink
from src.domain.types import AgentStep, Clause, ContentOrigin, Metadata
from src.llm.types import ToolDef

CallerKind = Literal["code", "llm"]

DEFAULT_TOOL_TIMEOUT_S: float = 20

TOOL_NOT_ALLOWED_MESSAGE = "Tool không được phép ở bước này"
INVALID_ARGS_PREFIX = "Tham số không hợp lệ"
TIMEOUT_MESSAGE = "Quá thời gian"
UNKNOWN_TOOL_MESSAGE = "Không tìm thấy tool"
TOOL_ERROR_MESSAGE = "Lỗi không xác định của tool"
INVALID_OUTPUT_MESSAGE = "Tool trả về dữ liệu không hợp lệ"
ERROR_SUMMARY_PREFIX = "Lỗi"

CODE_TOOL_NOT_ALLOWED = "tool_not_allowed"
CODE_UNKNOWN_TOOL = "unknown_tool"
CODE_INVALID_ARGS = "invalid_args"
CODE_TIMEOUT = "timeout"
CODE_TOOL_ERROR = "tool_error"
CODE_INVALID_OUTPUT = "invalid_output"

UNKNOWN_TOOL_NAME = "unknown"
"""Tên tool đưa vào sự kiện `tool_call` và trace khi `name` không có trong registry."""


class ToolError(Exception):
    """Lỗi có kiểu do tool ném; `code` mã máy đọc, `message` tiếng Việt ngắn."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message


@dataclass
class ToolContext:
    """Ngữ cảnh lượt chạy truyền cho mọi tool; tool được sửa trong lượt chạy."""

    signed_date: date | None
    contract_text: str
    clauses: list[Clause]
    topics: dict[str, list[str]]
    metadata: Metadata | None
    provenance: dict[tuple[str, str], BaseModel]
    """Nhật ký truy xuất: khóa `(law, article)` đã chuẩn hóa -> `Article` đã lấy (Task 8)."""
    facts: Any = None
    """`FactSet` do `run_rules` ở B3 lưu, B4 dùng lại."""
    deps: Any = None
    content_origin: ContentOrigin = "upload"
    """`sample` hay `upload` (chọn provider LLM); mặc định `upload` an toàn."""


@dataclass
class ToolSpec:
    """Khai báo một tool: tên, model input/output, hàm, cho LLM gọi, tóm tắt, timeout."""

    name: str
    description: str
    input_model: type[BaseModel]
    llm_input_model: type[BaseModel] | None
    output_model: type[BaseModel]
    fn: Callable[[ToolContext, BaseModel], Awaitable[BaseModel]]
    llm_callable: bool
    summarize_args: Callable[[BaseModel, ToolContext, CallerKind], str]
    summarize_result: Callable[[BaseModel], str]
    timeout_s: float = DEFAULT_TOOL_TIMEOUT_S


@dataclass
class ToolOutcome:
    """Kết quả một lần `run`; `error` là chuỗi tiếng Việt ngắn, không lộ nội dung hợp đồng."""

    ok: bool
    output: BaseModel | None
    error: str | None


def _safe_validation_message(exc: ValidationError) -> str:
    """Rút gọn lỗi Pydantic, bỏ `input`/`ctx` để không lộ giá trị (có thể là hợp đồng)."""
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(piece) for piece in err.get("loc", ())) or "(gốc)"
        msg = str(err.get("msg", "không hợp lệ"))
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts)


def _validate_args(spec: ToolSpec, args: BaseModel | dict[str, Any]) -> BaseModel:
    if isinstance(args, BaseModel):
        if type(args) is spec.input_model:
            return args
        raw: Any = args.model_dump(mode="python")
    else:
        raw = args
    return spec.input_model.model_validate(raw)


def _validate_output(spec: ToolSpec, raw_output: BaseModel) -> BaseModel:
    if type(raw_output) is spec.output_model:
        return raw_output
    if isinstance(raw_output, BaseModel):
        return spec.output_model.model_validate(raw_output.model_dump(mode="python"))
    return spec.output_model.model_validate(raw_output)


def _n_results(output: BaseModel) -> int:
    """Số kết quả: tổng độ dài các trường danh sách, hoặc 1 nếu không có danh sách."""
    total = 0
    has_list = False
    for value in output.model_dump(mode="json").values():
        if isinstance(value, list):
            has_list = True
            total += len(value)
    return total if has_list else 1


class ToolRunner:
    """Chạy tool theo allowlist, phát sự kiện, trừ ngân sách, ghi trace; không ném lỗi tool."""

    def __init__(
        self,
        specs: list[ToolSpec],
        ctx: ToolContext,
        emitter: Emitter,
        budget: Budget,
        trace: TraceSink,
    ) -> None:
        self.specs: dict[str, ToolSpec] = {spec.name: spec for spec in specs}
        self.ctx: ToolContext = ctx
        self.emitter: Emitter = emitter
        self.budget: Budget = budget
        self.trace: TraceSink = trace
        self._call_seq: int = 0

    def llm_tool_defs(self, allowed: frozenset[str]) -> list[ToolDef]:
        """JSON schema từ `llm_input_model or input_model`, chỉ `llm_callable` trong `allowed`."""
        defs: list[ToolDef] = []
        for name, spec in self.specs.items():
            if not spec.llm_callable or name not in allowed:
                continue
            model = spec.llm_input_model if spec.llm_input_model is not None else spec.input_model
            defs.append(
                ToolDef(
                    name=spec.name,
                    description=spec.description,
                    parameters=model.model_json_schema(),
                )
            )
        return defs

    async def run(
        self,
        name: str,
        args: BaseModel | dict[str, Any],
        *,
        step: AgentStep,
        by: CallerKind,
        allowed: frozenset[str],
    ) -> ToolOutcome:
        """Gọi một tool; mọi lỗi tool thành `ok=False`, chỉ `BudgetExhausted`/`Cancelled` ném ra."""
        self.budget.charge_tool()
        self._call_seq += 1
        call_id = f"t{self._call_seq}"
        started = time.perf_counter()
        spec = self.specs.get(name)
        # Không lộ chuỗi `name` do LLM tự sinh (có thể chứa hợp đồng) vào sự kiện/trace.
        event_name = name if spec is not None else UNKNOWN_TOOL_NAME

        args_summary = self._safe_args_summary(spec, args, by)
        self.emitter.emit(
            "tool_call",
            ToolCallData(
                call_id=call_id, tool=event_name, step=step, by=by, args_summary=args_summary
            ),
        )

        try:
            if spec is None:
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=CODE_UNKNOWN_TOOL,
                    message=UNKNOWN_TOOL_MESSAGE,
                )
            if name not in allowed:
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=CODE_TOOL_NOT_ALLOWED,
                    message=TOOL_NOT_ALLOWED_MESSAGE,
                )
            try:
                validated = _validate_args(spec, args)
            except (ValidationError, TypeError, ValueError) as exc:
                message = (
                    f"{INVALID_ARGS_PREFIX}: {_safe_validation_message(exc)}"
                    if isinstance(exc, ValidationError)
                    else INVALID_ARGS_PREFIX
                )
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=CODE_INVALID_ARGS,
                    message=message,
                )

            try:
                raw_output = await asyncio.wait_for(
                    spec.fn(self.ctx, validated), timeout=spec.timeout_s
                )
            except TimeoutError:
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=CODE_TIMEOUT,
                    message=TIMEOUT_MESSAGE,
                )
            except ToolError as exc:
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=exc.code,
                    message=exc.message,
                )

            try:
                output = _validate_output(spec, raw_output)
            except (ValidationError, TypeError, ValueError):
                return self._fail(
                    call_id=call_id,
                    tool=name,
                    step=step,
                    by=by,
                    started=started,
                    code=CODE_INVALID_OUTPUT,
                    message=INVALID_OUTPUT_MESSAGE,
                )

            return self._ok(
                call_id=call_id,
                spec=spec,
                step=step,
                by=by,
                started=started,
                output=output,
                args=validated,
            )
        except (BudgetExhausted, Cancelled):
            self._emit_result(
                call_id=call_id,
                ok=False,
                summary=f"{ERROR_SUMMARY_PREFIX}: {CODE_TOOL_ERROR}",
                started=started,
            )
            self._record_trace(tool=name, by=by, step=step, started=started, ok=False, n_results=0)
            raise
        except asyncio.CancelledError:
            self._emit_result(
                call_id=call_id,
                ok=False,
                summary=f"{ERROR_SUMMARY_PREFIX}: {CODE_TOOL_ERROR}",
                started=started,
            )
            self._record_trace(tool=name, by=by, step=step, started=started, ok=False, n_results=0)
            raise
        except Exception:
            return self._fail(
                call_id=call_id,
                tool=name,
                step=step,
                by=by,
                started=started,
                code=CODE_TOOL_ERROR,
                message=TOOL_ERROR_MESSAGE,
            )

    # -- nội bộ -------------------------------------------------------------

    def _safe_args_summary(
        self, spec: ToolSpec | None, args: BaseModel | dict[str, Any], by: CallerKind
    ) -> str:
        """Tóm tắt tham số best-effort; không bao giờ ném lỗi, không lộ nội dung hợp đồng."""
        if spec is None:
            return ""
        try:
            validated = _validate_args(spec, args)
        except Exception:
            return ""
        try:
            return spec.summarize_args(validated, self.ctx, by)
        except Exception:
            return ""

    def _safe_summarize_result(self, spec: ToolSpec, output: BaseModel) -> str:
        try:
            return spec.summarize_result(output)
        except Exception:
            return ""

    def _emit_result(self, *, call_id: str, ok: bool, summary: str, started: float) -> None:
        duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        self.emitter.emit(
            "tool_result",
            ToolResultData(call_id=call_id, ok=ok, summary=summary, duration_ms=duration_ms),
        )

    def _record_trace(
        self,
        *,
        tool: str,
        by: CallerKind,
        step: AgentStep,
        started: float,
        ok: bool,
        n_results: int,
    ) -> None:
        duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        # Tên tool chỉ là `name` khi có trong registry; tên lạ do LLM sinh -> "unknown".
        safe_tool = tool if tool in self.specs else UNKNOWN_TOOL_NAME
        self.trace.record(
            "tool_call",
            tool=safe_tool,
            by=by,
            step=step,
            duration_ms=duration_ms,
            ok=ok,
            n_results=n_results,
        )

    def _fail(
        self,
        *,
        call_id: str,
        tool: str,
        step: AgentStep,
        by: CallerKind,
        started: float,
        code: str,
        message: str,
    ) -> ToolOutcome:
        self._emit_result(
            call_id=call_id, ok=False, summary=f"{ERROR_SUMMARY_PREFIX}: {code}", started=started
        )
        self._record_trace(tool=tool, by=by, step=step, started=started, ok=False, n_results=0)
        return ToolOutcome(ok=False, output=None, error=message)

    def _ok(
        self,
        *,
        call_id: str,
        spec: ToolSpec,
        step: AgentStep,
        by: CallerKind,
        started: float,
        output: BaseModel,
        args: BaseModel | None = None,
    ) -> ToolOutcome:
        summary = self._safe_summarize_result(spec, output)
        self._emit_result(call_id=call_id, ok=True, summary=summary, started=started)
        self._record_trace(
            tool=spec.name, by=by, step=step, started=started, ok=True, n_results=_n_results(output)
        )
        # Nội dung tool chỉ ghi khi sink thực sự muốn nhận (eval trên hợp đồng mẫu).
        if args is not None and getattr(self.trace, "wants_content", False):
            self.trace.record_content(
                "tool_io",
                call_id=call_id,
                tool=spec.name,
                args=args.model_dump(mode="json"),
                result=output.model_dump(mode="json"),
            )
        return ToolOutcome(ok=True, output=output, error=None)
