"""Test `read_contract` (plan agent Task 7, Step 2)."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pypdf
import pytest
from docx import Document
from pydantic import ValidationError

from src.guardrails.text import nfc
from src.tools.read_contract import (
    READ_CONTRACT,
    ContractText,
    ReadContractInput,
    read_contract,
)
from src.tools.registry import ToolError

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "contracts"


def _write_minimal_pdf(path: Path, line: str) -> None:
    """Viết một PDF tối thiểu (1 trang, font Courier) chứa ``line`` (ASCII)."""
    escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content_stream = f"BT /F1 12 Tf 72 700 Td ({escaped}) Tj ET".encode("ascii")

    obj1 = b"<< /Type /Catalog /Pages 2 0 R >>"
    obj2 = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    obj3 = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
    )
    obj4 = b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"
    obj5 = b"<< /Length %d >>\nstream\n%s\nendstream" % (
        len(content_stream),
        content_stream,
    )

    objects = [obj1, obj2, obj3, obj4, obj5]
    data = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}

    def add_obj(num: int, content: bytes) -> None:
        nonlocal data
        offsets[num] = len(data)
        data += f"{num} 0 obj\n".encode("ascii")
        data += content
        data += b"\nendobj\n"

    for num, content in enumerate(objects, start=1):
        add_obj(num, content)

    xref_pos = len(data)
    data += b"xref\n"
    data += f"0 {len(objects) + 1}\n".encode("ascii")
    data += b"0000000000 65535 f \n"
    for num in range(1, len(objects) + 1):
        data += f"{offsets[num]:010d} 00000 n \n".encode("ascii")
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    data += b"startxref\n"
    data += f"{xref_pos}\n".encode("ascii")
    data += b"%%EOF\n"
    path.write_bytes(bytes(data))


# --- Văn bản dán -----------------------------------------------------------


def test_text_input_pages_none_and_chars() -> None:
    text = "Xin chào\nHai dòng."
    result = read_contract(ReadContractInput(text=text))

    assert result.text == text
    assert result.pages is None
    assert result.chars == len(text)
    assert result.ocr_used is False


def test_text_input_normalized_to_nfc() -> None:
    nfd = unicodedata.normalize("NFD", "Phạt vi phạm hợp đồng")
    assert nfd != "Phạt vi phạm hợp đồng"

    result = read_contract(ReadContractInput(text=nfd))

    assert result.text == "Phạt vi phạm hợp đồng"
    assert result.text == nfc(result.text)


# --- Validation: chính xác một trong path/text -----------------------------


def test_validation_requires_exactly_one_source() -> None:
    with pytest.raises(ValidationError):
        ReadContractInput()
    with pytest.raises(ValidationError):
        ReadContractInput(path="x.txt", text="y")


# --- .docx -----------------------------------------------------------------


def test_docx_contains_paragraph_and_table_in_order(tmp_path: Path) -> None:
    path = tmp_path / "hopdong.docx"
    document = Document()
    document.add_paragraph("Mở đầu của hợp đồng.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Bên bán"
    table.rows[0].cells[1].text = "Bên mua"
    document.save(str(path))

    result = read_contract(ReadContractInput(path=str(path)))

    assert "Mở đầu của hợp đồng." in result.text
    assert "Bên bán | Bên mua" in result.text
    # Đoạn văn đứng trước bảng trong văn bản kết quả.
    assert result.text.index("Mở đầu") < result.text.index("Bên bán")
    assert result.pages is None
    assert result.ocr_used is False
    assert result.text == nfc(result.text)


# --- .pdf ------------------------------------------------------------------


def test_pdf_with_text_returns_pages_and_chars(tmp_path: Path) -> None:
    path = tmp_path / "hopdong.pdf"
    _write_minimal_pdf(path, "Hop dong hoa don mac dinh.")

    result = read_contract(ReadContractInput(path=str(path)))

    assert result.pages == 1
    assert "Hop dong" in result.text
    assert result.chars == len(result.text)
    assert result.ocr_used is False


def test_pdf_without_text_raises_scanned_pdf(tmp_path: Path) -> None:
    path = tmp_path / "scan.pdf"
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with path.open("wb") as file:
        writer.write(file)

    with pytest.raises(ToolError) as exc_info:
        read_contract(ReadContractInput(path=str(path)))

    assert exc_info.value.code == "scanned_pdf"
    assert exc_info.value.message == "Chưa hỗ trợ bản scan"


# --- Đuôi khác -------------------------------------------------------------


def test_unsupported_type_raises() -> None:
    path = FIXTURES_DIR / "mua_ban_hang_hoa.txt"
    with pytest.raises(ToolError) as exc_info:
        read_contract(ReadContractInput(path=str(path)))

    assert exc_info.value.code == "unsupported_type"


# --- Hợp đồng mẫu qua text= ------------------------------------------------


def test_fixture_contract_via_text_input() -> None:
    path = FIXTURES_DIR / "dich_vu.txt"
    content = path.read_text(encoding="utf-8")
    result = read_contract(ReadContractInput(text=content))

    assert result.pages is None
    assert "HỢP ĐỒNG DỊCH VỤ" in result.text
    assert result.text == nfc(result.text)


# --- ToolSpec --------------------------------------------------------------


def test_summarize_result_format() -> None:
    out = ContractText(text="abc", pages=3, chars=3, ocr_used=False)
    assert READ_CONTRACT.summarize_result(out) == "3 trang, 3 ký tự"
    out_no_pages = ContractText(text="abc", pages=None, chars=3, ocr_used=False)
    assert READ_CONTRACT.summarize_result(out_no_pages) == "3 ký tự"


def test_summarize_args_hides_file_name() -> None:
    from src.tools.read_contract import ReadContractInput

    args = ReadContractInput(path="uploads/HopDong_Cong_ty_Huong_Giang.PDF")
    summary = READ_CONTRACT.summarize_args(args, None, "code")  # type: ignore[arg-type]
    assert summary == "file pdf"
    assert READ_CONTRACT.summarize_args(ReadContractInput(text="x"), None, "code") == "văn bản dán"  # type: ignore[arg-type]


def test_read_contract_is_code_only_tool() -> None:
    assert READ_CONTRACT.name == "read_contract"
    assert READ_CONTRACT.llm_callable is False
    assert READ_CONTRACT.input_model is ReadContractInput
    assert READ_CONTRACT.output_model is ContractText
