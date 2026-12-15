"""Kiểm tra file upload theo magic bytes (không tin đuôi file hay Content-Type)."""

import io
import zipfile
from typing import Literal

from pypdf import PdfReader

from src.api.errors import ApiError

UploadMime = Literal[
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
]
PDF_MIME: UploadMime = "application/pdf"
DOCX_MIME: UploadMime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _unsupported() -> ApiError:
    return ApiError(415, "unsupported_type", "Chỉ nhận file .pdf hoặc .docx")


def sniff_upload(data: bytes, filename: str) -> UploadMime:
    # `filename` không dùng để quyết định loại; giữ trong chữ ký theo hợp đồng của plan.
    del filename
    if data.startswith(b"%PDF-"):
        return PDF_MIME
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return DOCX_MIME
        except zipfile.BadZipFile:
            pass
    raise _unsupported()


def count_pdf_pages(data: bytes) -> int:
    try:
        return len(PdfReader(io.BytesIO(data)).pages)
    except Exception:  # pypdf ném nhiều kiểu lỗi; không log nội dung
        raise _unsupported() from None
