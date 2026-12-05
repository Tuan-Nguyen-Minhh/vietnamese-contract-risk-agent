"""Tool `segment_clauses`: tách văn bản hợp đồng thành các điều khoản (khoản) (plan agent Task 7).

Đơn vị là **khoản**; Điều không có khoản thì cả Điều là một :class:`Clause`. Điểm
``a)``, ``b)`` nằm trong văn bản của khoản chứa nó, không thành clause riêng. Phần
trước Điều đầu tiên là clause nhãn ``"Phần mở đầu"`` nếu không rỗng. Văn bản không có
Điều nào: mỗi đoạn (tách bằng dòng trống) là clause nhãn ``"Đoạn N"``. ``id`` là
``c1``, ``c2``… theo thứ tự; ``start``/``end`` là vị trí trong ``text`` sao cho
luôn có ``text[c.start:c.end] == c.text``.

Các kiểu đánh số được nhận (xem CLAUDE.md mục 8):

* Điều: ``Điều 8.``, ``ĐIỀU 8:``, ``ĐIỀU 1 -``, ``ĐIỀU 2 –``, ``Điều 3`` (không dấu
  câu, heading = None), ``Điều 8a`` (hậu tố chữ).
* Khoản: ``1.``, ``8.2.`` (điều.khoản), ``Khoản 1:``, ``Khoản 2.``, ``Khoản 3 -``.

Nội dung giữa dòng tiêu đề Điều và khoản đầu tiên không bị mất: nếu có chữ, tạo thêm
clause nhãn ``"Điều N"`` (không khoản) cho đoạn đó, đứng trước các khoản.

Chuẩn hóa NFC chỉ dùng để **so khớp** đánh số; ranh giới và văn bản clause vẫn lấy
trực tiếp từ ``text`` gốc, nên bất biến trên luôn đúng cho cả văn bản nhập dưới dạng
NFD.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from src.domain.types import Clause
from src.guardrails.text import nfc
from src.tools.registry import ToolContext, ToolSpec

# ---------------------------------------------------------------------------
# Biểu thức chính quy cho đánh số Điều / Khoản (xem CLAUDE.md mục 8)
# ---------------------------------------------------------------------------

_DIEU_RE = re.compile(
    r"^\s*điều\s+([0-9]+[a-z]?)\s*(?:[-–—]|\.|:)?\s*(.*)$",
    re.IGNORECASE,
)
"""Dòng mở đầu một Điều, ví dụ "Điều 8.", "ĐIỀU 8:", "ĐIỀU 1 -", "Điều 8a"."""

_KHOAN_WORD_RE = re.compile(
    r"^\s*khoản\s+([0-9]+)\s*(?:[-–—]|\.|:)?\s*(.*)$",
    re.IGNORECASE,
)
"""Khoản dạng "Khoản 1:", "Khoản 2.", "Khoản 3 -" (không phân biệt hoa thường)."""

_KHOAN_DOTTED_RE = re.compile(r"^\s*([0-9]+)\.([0-9]+)\.\s+(.*)$")
"""Khoản dạng "8.2." (điều.khoản) — nhóm thứ hai là số thứ tự khoản."""

_KHOAN_SIMPLE_RE = re.compile(r"^\s*([0-9]+)\.\s+(.*)$")
"""Khoản dạng "1." (số thứ tự khoản trong Điều hiện tại)."""

_BLANK_RE = re.compile(r"^\s*$")


class SegmentInput(BaseModel):
    """Không có tham số: đọc ``ctx.contract_text``."""


class SegmentOutput(BaseModel):
    clauses: list[Clause]


# ---------------------------------------------------------------------------
# Xử lý core (đồng bộ, test được không gọi LLM)
# ---------------------------------------------------------------------------


def _lines_with_offsets(text: str) -> list[tuple[int, str]]:
    """Tách thành danh sách ``(vị trí bắt đầu, nội dung dòng không bao gồm xuống dòng)``.

    Xử lý đồng bộ ``\\n``, ``\\r\\n`` và ``\\r``. Vị trí được tính trên văn bản gốc
    (không chuẩn hóa), nên kết quả dùng làm ranh giới clause luôn đúng với ``text``.
    """
    lines: list[tuple[int, str]] = []
    index = 0
    length = len(text)
    while index < length:
        start = index
        while index < length and text[index] not in "\r\n":
            index += 1
        lines.append((start, text[start:index]))
        # Bỏ qua ký tự xuống dòng (\n, \r\n, \r).
        if index < length and text[index] == "\r":
            index += 1
        if index < length and text[index] == "\n":
            index += 1
    return lines


def _parse_khoan_ordinal(content: str) -> str | None:
    """Trả số thứ tự khoản từ một dòng khoản, hoặc ``None`` nếu dòng không phải khoản."""
    match = _KHOAN_WORD_RE.match(content)
    if match:
        return match.group(1)
    match = _KHOAN_DOTTED_RE.match(content)
    if match:
        return match.group(2)
    match = _KHOAN_SIMPLE_RE.match(content)
    if match:
        return match.group(1)
    return None


def segment(text: str) -> list[Clause]:
    """Tách ``text`` thành danh sách :class:`Clause` (mỗi clause là một khoản)."""
    if not text.strip():
        return []

    lines = _lines_with_offsets(text)
    # Chuẩn hóa NFC mỗi dòng chỉ để so khớp biểu thức đánh số; ranh giới và văn bản
    # clause vẫn lấy từ `text` gốc, bất biến `text[c.start:c.end] == c.text` giữ đúng.
    norm_contents = [nfc(content) for _offset, content in lines]

    clauses: list[Clause] = []
    counter = 0

    def add_clause(start: int, end: int, label: str, heading: str | None) -> None:
        nonlocal counter
        counter += 1
        clauses.append(
            Clause(
                id=f"c{counter}",
                label=label,
                heading=heading,
                text=text[start:end],
                start=start,
                end=end,
            )
        )

    def is_dieu_line(index: int) -> re.Match[str] | None:
        return _DIEU_RE.match(norm_contents[index])

    def emit_paragraphs(from_index: int) -> None:
        """Văn bản không có Điều: mỗi đoạn (tách bằng dòng trống) là clause ``Đoạn N``."""
        nonlocal counter
        total = len(lines)
        index = from_index
        while index < total:
            # Bỏ qua dòng trống.
            while index < total and _BLANK_RE.match(lines[index][1]):
                index += 1
            if index >= total:
                break
            para_start = lines[index][0]
            end_index = index
            while end_index < total and not _BLANK_RE.match(lines[end_index][1]):
                end_index += 1
            para_end = lines[end_index][0] if end_index < total else len(text)
            para_text = text[para_start:para_end]
            if para_text.strip():
                # add_clause tự tăng counter; nhãn là số thứ tự clause tiếp theo.
                add_clause(para_start, para_end, f"Đoạn {counter + 1}", None)
            index = end_index

    # Tìm vị trí của Điều đầu tiên.
    first_dieu_index: int | None = None
    for index in range(len(lines)):
        if is_dieu_line(index) is not None:
            first_dieu_index = index
            break

    if first_dieu_index is None:
        emit_paragraphs(0)
        return clauses

    # Phần mở đầu (trước Điều đầu tiên).
    intro_lines = lines[:first_dieu_index]
    if any(content.strip() for _offset, content in intro_lines):
        intro_start = lines[0][0]
        intro_end = lines[first_dieu_index][0]
        intro_text = text[intro_start:intro_end]
        if intro_text.strip():
            add_clause(intro_start, intro_end, "Phần mở đầu", None)

    # Xử lý từng khối Điều.
    total = len(lines)
    index = first_dieu_index
    while index < total:
        match = is_dieu_line(index)
        if match is None:
            # Không xảy ra trong luồng chuẩn, nhưng giữ an toàn.
            index += 1
            continue
        dieu_number = match.group(1)
        heading = match.group(2).strip() or None
        dieu_start = lines[index][0]

        # Quét các dòng sau tiêu đề Điều cho đến Điều tiếp theo. Ghi nhận các dòng
        # khoản và các dòng văn bản nằm giữa tiêu đề và khoản đầu tiên.
        khoans: list[tuple[int, int, str]] = []  # (line_index, start_offset, ordinal)
        content_lines: list[int] = []  # chỉ số dòng văn bản giữa tiêu đề và khoản đầu
        first_khoan_index: int | None = None
        next_index = index + 1
        while next_index < total:
            if is_dieu_line(next_index) is not None:
                break
            ordinal = _parse_khoan_ordinal(norm_contents[next_index])
            if ordinal is not None:
                if first_khoan_index is None:
                    first_khoan_index = next_index
                khoans.append((next_index, lines[next_index][0], ordinal))
            elif first_khoan_index is None:
                # Chưa đến khoản đầu tiên: đây là đoạn văn giữa tiêu đề và khoản.
                content_lines.append(next_index)
            next_index += 1

        dieu_end = lines[next_index][0] if next_index < total else len(text)

        if not khoans:
            # Không có khoản: toàn bộ từ dieu_start đến dieu_end là một clause "Điều N".
            add_clause(dieu_start, dieu_end, f"Điều {dieu_number}", heading)
        else:
            # Có khoản. Đoạn văn giữa tiêu đề và khoản đầu tiên (nếu có chữ) tạo
            # thêm clause "Điều N" đứng trước các khoản.
            if content_lines:
                content_start = lines[content_lines[0]][0]
                content_end = khoans[0][1]  # start của khoản đầu tiên
                content_text = text[content_start:content_end]
                if content_text.strip():
                    add_clause(content_start, content_end, f"Điều {dieu_number}", heading)

            for k, (_k_index, k_start, ordinal) in enumerate(khoans):
                k_end = khoans[k + 1][1] if k + 1 < len(khoans) else dieu_end
                add_clause(k_start, k_end, f"Điều {dieu_number}, khoản {ordinal}", heading)

        index = next_index

    return clauses


# ---------------------------------------------------------------------------
# ToolSpec (gói async cho ToolRunner)
# ---------------------------------------------------------------------------


async def _segment_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    if not isinstance(args, SegmentInput):
        args = SegmentInput.model_validate(args.model_dump(mode="python"))
    clauses = segment(ctx.contract_text)
    return SegmentOutput(clauses=clauses)


def _summarize_segment_args(args: BaseModel, ctx: ToolContext, by: str) -> str:
    return ""


def _summarize_segment_result(output: BaseModel) -> str:
    if isinstance(output, SegmentOutput):
        return f"{len(output.clauses)} điều khoản"
    return ""


SEGMENT_CLAUSES: ToolSpec = ToolSpec(
    name="segment_clauses",
    description="Tách văn bản hợp đồng thành các điều khoản (khoản).",
    input_model=SegmentInput,
    llm_input_model=None,
    output_model=SegmentOutput,
    fn=_segment_fn,
    llm_callable=False,
    summarize_args=_summarize_segment_args,
    summarize_result=_summarize_segment_result,
    timeout_s=20,
)


__all__ = ["SegmentInput", "SegmentOutput", "segment", "SEGMENT_CLAUSES"]
