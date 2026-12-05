"""Tool `write_report` (spec agent §9.1; plan agent Task 17).

Không cho LLM gọi (`llm_callable=False`; chỉ code gọi ở B5). `fn` gọi
`build_report(...)` trả `Report`. `args_summary`/`summary` không chứa nội dung
hợp đồng (chỉ số liệu).
"""

from __future__ import annotations

from pydantic import BaseModel

from src.domain.types import Assumption, Metadata
from src.report.build import build_report
from src.report.schema import Finding, Report
from src.tools.registry import CallerKind, ToolContext, ToolSpec

WRITE_REPORT_NAME = "write_report"
WRITE_REPORT_ALLOWED: frozenset[str] = frozenset({WRITE_REPORT_NAME})


class WriteReportInput(BaseModel):
    """Tham số `write_report`."""

    version: int
    metadata: Metadata
    assumptions: list[Assumption]
    findings: list[Finding]
    incomplete_reasons: list[str]


def _summarize_write_report_args(args: BaseModel, ctx: ToolContext, by: CallerKind) -> str:
    return "dựng báo cáo"


def _summarize_write_report_result(output: BaseModel) -> str:
    if isinstance(output, Report):
        return f"báo cáo v{output.version}, {len(output.findings)} phát hiện"
    return ""


async def _write_report_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    if not isinstance(args, WriteReportInput):
        args = WriteReportInput.model_validate(args.model_dump(mode="python"))
    return build_report(
        version=args.version,
        metadata=args.metadata,
        assumptions=args.assumptions,
        findings=args.findings,
        incomplete_reasons=args.incomplete_reasons,
    )


WRITE_REPORT: ToolSpec = ToolSpec(
    name=WRITE_REPORT_NAME,
    description="Dựng báo cáo đầy đủ từ metadata, giả định và finding đã kiểm chứng.",
    input_model=WriteReportInput,
    llm_input_model=None,
    output_model=Report,
    fn=_write_report_fn,
    llm_callable=False,
    summarize_args=_summarize_write_report_args,
    summarize_result=_summarize_write_report_result,
)


__all__ = [
    "WRITE_REPORT",
    "WRITE_REPORT_ALLOWED",
    "WRITE_REPORT_NAME",
    "WriteReportInput",
]
