"""Tool `read_contract`: đọc nội dung hợp đồng từ file hoặc văn bản dán (plan agent Task 7).

Hỗ trợ `.docx` (doạn văn rồi bảng), `.pdf` có lớp chữ (pypdf) và văn bản thô qua `text=`.
Chuẩn hóa NFC ngay khi đọc. PDF scan (trung bình dưới 20 ký tự/trang) ném ``ToolError``
mã ``scanned_pdf`` vì OCR chưa được triển khai (spec agent §19). Đuôi khác ném
``ToolError`` mã ``unsupported_type``. ``llm_callable=False`` (chỉ code gọi, bước B1).

Mọi Chuỗi trả về chuẩn hóa NFC; `args_summary`/`summary` không bao giờ chứa nội dung
hợp đồng (chỉ số trang, số ký tự, đường dẫn file hoặc chữ "văn bản dán").
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from pydantic import BaseModel, model_validator
from pypdf import PdfReader

from src.guardrails.text import nfc
from src.tools.registry import ToolContext, ToolError, ToolSpec


class ReadContractInput(BaseModel):
    """Tham số của `read_contract`: chính xác một trong `path` và `text`."""

    path: str | None = None
    text: str | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> ReadContractInput:
        if (self.path is None) == (self.text is None):
            raise ValueError("Phải cung cấp đúng một trong `path` hoặc `text`.")
        return self


class ContractText(BaseModel):
    """Kết quả đọc hợp đồng: văn bản đã NFC, số trang, số ký tự, có dùng OCR không."""

    text: str
    pages: int | None
    chars: int
    ocr_used: bool


# ---------------------------------------------------------------------------
# Xử lý core (đồng bộ, test được không gọi LLM)
# ---------------------------------------------------------------------------


def read_contract(args: ReadContractInput) -> ContractText:
    """Đọc hợp đồng từ `args.path` hoặc `args.text`, trả về văn bản đã NFC."""
    if args.text is not None:
        normalized = nfc(args.text)
        return ContractText(
            text=normalized,
            pages=None,
            chars=len(normalized),
            ocr_used=False,
        )
    if args.path is None:
        # model_validator đã bắt trường hợp cả hai đều thiếu; nhánh này giữ type checker.
        raise ToolError("invalid_args", "Phải cung cấp `path` khi không truyền `text`.")
    return _read_file(Path(args.path))


def _read_file(path: Path) -> ContractText:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _read_docx(path)
    if suffix == ".pdf":
        return _read_pdf(path)
    raise ToolError(
        "unsupported_type",
        f"Không hỗ trợ loại file: {suffix or '(không có đuôi)'}",
    )


def _read_docx(path: Path) -> ContractText:
    """Đọc `.docx`: đoạn văn rồi bảng, theo thứ tự trong tài liệu."""
    document = Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.text:
            parts.append(paragraph.text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text for cell in row.cells]
            parts.append(" | ".join(cells))
    normalized = nfc("\n".join(parts))
    return ContractText(
        text=normalized,
        pages=None,
        chars=len(normalized),
        ocr_used=False,
    )


def _read_pdf(path: Path) -> ContractText:
    """Đọc `.pdf` có lớp chữ bằng pypdf. PDF scan ném ``ToolError("scanned_pdf", …)``."""
    reader = PdfReader(str(path))
    pages = len(reader.pages)
    page_texts: list[str] = []
    total_chars = 0
    for page in reader.pages:
        extracted = page.extract_text() or ""
        page_texts.append(extracted)
        total_chars += len(extracted)
    average_chars = total_chars / pages if pages else 0.0
    if average_chars < 20:
        raise ToolError("scanned_pdf", "Chưa hỗ trợ bản scan")
    normalized = nfc("\n".join(page_texts))
    return ContractText(
        text=normalized,
        pages=pages,
        chars=len(normalized),
        ocr_used=False,
    )


# ---------------------------------------------------------------------------
# ToolSpec (gói async cho ToolRunner)
# ---------------------------------------------------------------------------


async def _read_contract_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    if not isinstance(args, ReadContractInput):
        args = ReadContractInput.model_validate(args.model_dump(mode="python"))
    return read_contract(args)


def _summarize_read_args(args: BaseModel, ctx: ToolContext, by: str) -> str:
    if isinstance(args, ReadContractInput):
        if args.path is None:
            return "văn bản dán"
        # Chỉ đuôi file: tên file upload có thể chứa tên bên (CLAUDE.md mục 7).
        suffix = Path(args.path).suffix.lower().lstrip(".")
        return f"file {suffix}" if suffix else "file"
    return ""


def _summarize_read_result(output: BaseModel) -> str:
    if isinstance(output, ContractText):
        if output.pages is None:
            return f"{output.chars} ký tự"
        return f"{output.pages} trang, {output.chars} ký tự"
    return ""


READ_CONTRACT: ToolSpec = ToolSpec(
    name="read_contract",
    description="Đọc nội dung hợp đồng từ file (.docx, .pdf) hoặc văn bản dán.",
    input_model=ReadContractInput,
    llm_input_model=None,
    output_model=ContractText,
    fn=_read_contract_fn,
    llm_callable=False,
    summarize_args=_summarize_read_args,
    summarize_result=_summarize_read_result,
    timeout_s=20,
)


__all__ = ["ReadContractInput", "ContractText", "read_contract", "READ_CONTRACT"]
