"""Kiểm tra file upload theo magic bytes (không tin đuôi file hay Content-Type)."""

import io
import zipfile
import zlib
from typing import Literal

from pypdf import PdfReader

from src.api.errors import ApiError

UploadMime = Literal[
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
]
PDF_MIME: UploadMime = "application/pdf"
DOCX_MIME: UploadMime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

MAX_DOCX_ENTRIES = 500
MAX_DOCX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 100
_RATIO_CHECK_MIN_BYTES = 1 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024


def _unsupported() -> ApiError:
    return ApiError(415, "unsupported_type", "Chỉ nhận file .pdf hoặc .docx")


def _zip_too_large() -> ApiError:
    return ApiError(413, "too_large", "File giải nén quá lớn hoặc không hợp lệ")


def _exceeds_docx_limits(uncompressed_bytes: int, compressed_bytes: int) -> bool:
    if uncompressed_bytes > MAX_DOCX_UNCOMPRESSED_BYTES:
        return True
    return (
        uncompressed_bytes > _RATIO_CHECK_MIN_BYTES
        and uncompressed_bytes / max(compressed_bytes, 1) > MAX_DOCX_COMPRESSION_RATIO
    )


def _validate_docx_zip(z: zipfile.ZipFile, compressed_size: int) -> None:
    infos = z.infolist()
    if len(infos) > MAX_DOCX_ENTRIES:
        raise _zip_too_large()
    if not any(info.filename == "word/document.xml" for info in infos):
        raise _unsupported()
    declared_total = sum(info.file_size for info in infos)
    if _exceeds_docx_limits(declared_total, compressed_size):
        raise _zip_too_large()
    # Kiểm tra cả dung lượng giải nén thực tế để chặn ZIP giả mạo header file_size.
    actual_total = 0
    for info in infos:
        if info.is_dir():
            continue
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise _unsupported()
        with z.open(info) as member:
            while chunk := member.read(_READ_CHUNK_BYTES):
                actual_total += len(chunk)
                if _exceeds_docx_limits(actual_total, compressed_size):
                    raise _zip_too_large()


def sniff_upload(data: bytes, filename: str) -> UploadMime:
    # `filename` không dùng để quyết định loại; giữ trong chữ ký theo hợp đồng của plan.
    del filename
    if data.startswith(b"%PDF-"):
        return PDF_MIME
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                _validate_docx_zip(z, len(data))
                return DOCX_MIME
        except (zipfile.BadZipFile, zlib.error, RuntimeError):
            pass
    raise _unsupported()


def count_pdf_pages(data: bytes) -> int:
    try:
        return len(PdfReader(io.BytesIO(data)).pages)
    except Exception:  # pypdf ném nhiều kiểu lỗi; không log nội dung
        raise _unsupported() from None
