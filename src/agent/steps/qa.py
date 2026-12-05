r"""Bước QA — Hỏi tiếp (spec agent §8; plan agent Task 18).

`run_qa`: một bước `QA`, `run_tool_loop(purpose="qa.loop",
allowed={"search_law","get_article"}, result_model=QAOut(answer: str))`.
Phát `answer` thành các `message_delta` theo câu (sau khi vòng lặp xong; chưa stream token).
Sau đó tìm trích dẫn `\[Điều (\d+[a-zđ]?) ([^\]]+)\]`, chuẩn hóa bằng
`normalize_article`/`normalize_law`, đối chiếu `provenance`. Trích dẫn chưa qua
`get_article` thì phát thêm `message_delta` `\n\nLưu ý: chưa kiểm chứng được trích dẫn {danh sách}.`
Luôn phát `message_delta` cuối là dòng miễn trừ. Không phát `report_ready`.

Nội dung hợp đồng là dữ liệu không tin cậy: bọc trong thẻ dữ liệu (`wrap_clauses`),
tách khỏi chỉ dẫn. Không đưa nội dung hợp đồng vào summary/log/trace.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from src.agent.context import PreviousRun, RunContext
from src.agent.loop import run_tool_loop
from src.guardrails.text import nfc
from src.guardrails.wrap import wrap_clauses
from src.report.schema import DISCLAIMER
from src.retrieval.store import Article, normalize_article, normalize_law

QA_PURPOSE = "qa.loop"
QA_PROMPT_ID = "qa"
QA_ALLOWED: frozenset[str] = frozenset({"search_law", "get_article"})

#: Pattern trích dẫn luật trong câu trả lời (plan Task 18): `[Điều N số-hiệu]`.
_CITATION_RE = re.compile(r"\[Điều (\d+[a-zđ]?) ([^\]]+)\]")

#: Tách câu: sau `.`, `!`, `?` có khoảng trắng (không tách trong trích dẫn không có dấu kết).
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

WARNING_UNVERIFIED_PREFIX = "Lưu ý: chưa kiểm chứng được trích dẫn"


class QAOut(BaseModel):
    """Đầu ra LLM của `qa.loop`."""

    answer: str


def _split_sentences(text: str) -> list[str]:
    """Tách văn bản thành các câu (theo `.` `!` `?`), bỏ câu rỗng."""
    return [s for s in _SENTENCE_RE.split(text.strip()) if s]


def _extract_citations(answer: str) -> list[tuple[str, str]]:
    """Trích xuất các cặp `(article, law)` từ trích dẫn `[Điều N số-hiệu]`, giữ nguyên văn."""
    return [(m.group(1).strip(), m.group(2).strip()) for m in _CITATION_RE.finditer(answer)]


def _build_user_message(previous: PreviousRun, question: str) -> str:
    """Metadata + báo cáo hiện có + điều khoản (thẻ dữ liệu) + câu hỏi; câu hỏi là dữ liệu."""
    sections = [
        "## Metadata\n" + previous.metadata.model_dump_json(),
    ]
    if previous.report is not None:
        sections.append("## Báo cáo hiện có\n" + previous.report.model_dump_json())
    sections.append("## Nội dung điều khoản\n" + wrap_clauses(previous.clauses))
    sections.append("## Câu hỏi\n" + nfc(question))
    return "\n\n".join(sections)


async def run_qa(ctx: RunContext, previous: PreviousRun, question: str) -> None:
    """Chạy bước QA: trả lời, kiểm chứng trích dẫn, phát `message_delta`; không `report_ready`."""
    ctx.deps.cancel.raise_if_cancelled()
    ctx.budget.check_time()

    async with ctx.step("QA"):
        system = ctx.deps.prompts.system_for(QA_PROMPT_ID, previous.metadata.contract_type)
        user_message = _build_user_message(previous, question)

        loop_result = await run_tool_loop(
            llm=ctx.deps.llm,
            purpose=QA_PURPOSE,
            system=system,
            user=user_message,
            runner=ctx.runner,
            step="QA",
            allowed=QA_ALLOWED,
            result_model=QAOut,
            cfg=ctx.budget.cfg,
            origin=ctx.inp.content_origin,
        )

        answer = loop_result.result.answer if loop_result.result is not None else ""

        # -- Phát câu trả lời theo từng câu (message_delta) --
        for sentence in _split_sentences(answer):
            ctx.emitter.emit("message_delta", {"text": sentence + " "})

        # -- Kiểm chứng trích dẫn đối chiếu `provenance` (đã qua `get_article`) --
        provenance = {
            key: value
            for key, value in ctx.tool_ctx.provenance.items()
            if isinstance(value, Article)
        }
        unverified: list[str] = []
        for article, law in _extract_citations(answer):
            norm_article = normalize_article(article)
            norm_law = normalize_law(law)
            if (norm_law, norm_article) not in provenance:
                unverified.append(f"[Điều {article} {law}]")

        if unverified:
            ctx.emitter.emit(
                "message_delta",
                {"text": "\n\n" + WARNING_UNVERIFIED_PREFIX + " " + ", ".join(unverified) + "."},
            )

        # -- Luôn phát dòng miễn trừ trách nhiệm cuối cùng --
        ctx.emitter.emit("message_delta", {"text": DISCLAIMER})

        ctx.step_summary = f"đã trả lời, {len(unverified)} trích dẫn chưa kiểm chứng"


__all__ = ["QA_ALLOWED", "QA_PURPOSE", "QAOut", "run_qa"]
