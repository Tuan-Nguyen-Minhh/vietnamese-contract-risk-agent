import io
import zipfile
from datetime import UTC, datetime

import httpx
import pytest
from docx import Document
from pypdf import PdfWriter

from src.api.errors import ApiError
from src.api.uploads import count_pdf_pages, sniff_upload

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_docx() -> bytes:
    d = Document()
    d.add_paragraph("Điều 1. Đối tượng")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_pdf(pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_sniff() -> None:
    assert sniff_upload(make_pdf(1), "x.bin") == PDF
    assert sniff_upload(make_docx(), "x.txt") == DOCX
    assert count_pdf_pages(make_pdf(3)) == 3
    for bad in (b"MZ\x90\x00" + b"0" * 50, b"", b"PK\x03\x04garbage"):
        with pytest.raises(ApiError) as e:
            sniff_upload(bad, "hop-dong.pdf")
        assert (e.value.status, e.value.code) == (415, "unsupported_type")


def test_sniff_zip_without_document_xml() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.txt", "x")
    with pytest.raises(ApiError) as e:
        sniff_upload(buf.getvalue(), "a.docx")
    assert e.value.status == 415


async def _up(c: httpx.AsyncClient, headers, name: str, data: bytes, ctype: str, **form: str):  # type: ignore[no-untyped-def]
    return await c.post(
        "/api/sessions", data=form, files={"file": (name, data, ctype)}, headers=headers
    )


async def test_upload_disabled(client: httpx.AsyncClient, headers) -> None:  # type: ignore[no-untyped-def]
    r = await _up(client, headers, "a.docx", make_docx(), DOCX)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "upload_disabled")


async def test_upload_ok_docx_wrong_content_type(make_client, headers) -> None:  # type: ignore[no-untyped-def]
    async with make_client(upload_enabled=True, upload_allow_training_providers=True) as c:
        r = await _up(c, headers, "hop dong.docx", make_docx(), "text/plain")
        assert r.status_code == 201
        s = (await c.get("/api/sessions", headers=headers)).json()[0]
        assert s["title"] == "hop dong.docx"
        assert (await c.get("/api/config", headers=headers)).json()["quota"][
            "uploads_left_today"
        ] == 2


async def test_upload_rejects(make_client, headers) -> None:  # type: ignore[no-untyped-def]
    async with make_client(upload_enabled=True) as c:
        r = await _up(c, headers, "hop-dong.pdf", b"MZ" + b"0" * 100, PDF)
        assert (r.status_code, r.json()["error"]["code"]) == (415, "unsupported_type")
        r = await _up(c, headers, "a.pdf", make_pdf(31), PDF)
        assert (r.status_code, r.json()["error"]["code"]) == (413, "too_large")
        r = await _up(c, headers, "a.pdf", make_pdf(30), PDF)
        assert r.status_code == 201
        r = await _up(c, headers, "a.docx", make_docx(), DOCX, role="admin")
        assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_role")
        # Hỏng quy tắc thì không bị trừ lượt: vẫn còn 2 lượt.
        left = (await c.get("/api/config", headers=headers)).json()["quota"]["uploads_left_today"]
        assert left == 2


async def test_upload_bytes_over_limit(make_client, headers) -> None:  # type: ignore[no-untyped-def]
    # Content-Length hợp lệ nhưng byte thật vượt trần: kiểm lại trên dữ liệu đọc được.
    async with make_client(upload_enabled=True, upload_max_bytes=1000) as c:
        r = await _up(c, headers, "a.pdf", make_pdf(1) + b"0" * 2000, PDF)
        assert (r.status_code, r.json()["error"]["code"]) == (413, "too_large")


async def test_upload_quota_4th(make_client, headers) -> None:  # type: ignore[no-untyped-def]
    now = datetime(2026, 12, 4, 5, 0, tzinfo=UTC)
    async with make_client(clock=lambda: now, upload_enabled=True) as c:
        for _ in range(3):
            assert (await _up(c, headers, "a.docx", make_docx(), DOCX)).status_code == 201
        r = await _up(c, headers, "a.docx", make_docx(), DOCX)
        assert r.status_code == 429
        err = r.json()["error"]
        assert err["code"] == "quota_exhausted"
        assert err["resets_at"] == "2026-12-05T00:00:00+07:00"
