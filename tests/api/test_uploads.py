import io
import random
import struct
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


def _make_docx_zip(entries: dict[str, bytes], *, compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=compress) as z:
        for name, content in entries.items():
            z.writestr(name, content)
    return buf.getvalue()


def _spoof_zip_uncompressed_size(data: bytes, real_size: int, fake_size: int) -> bytes:
    """Thay trường uncompressed size trong cả local header và central directory."""
    raw = bytearray(data)
    real_le = struct.pack("<I", real_size)
    fake_le = struct.pack("<I", fake_size)
    local_pos = raw.find(b"PK\x03\x04")
    cd_pos = raw.find(b"PK\x01\x02")
    assert local_pos != -1 and cd_pos != -1
    assert raw[local_pos + 22 : local_pos + 26] == real_le
    assert raw[cd_pos + 24 : cd_pos + 28] == real_le
    raw[local_pos + 22 : local_pos + 26] = fake_le
    raw[cd_pos + 24 : cd_pos + 28] = fake_le
    return bytes(raw)


def test_sniff_docx_rejects_too_many_entries() -> None:
    entries = {"word/document.xml": b"<w:document/>"}
    for i in range(500):
        entries[f"word/extra_{i}.xml"] = b"x"
    with pytest.raises(ApiError) as e:
        sniff_upload(_make_docx_zip(entries), "bomb.docx")
    assert (e.value.status, e.value.code) == (413, "too_large")


def test_sniff_docx_rejects_uncompressed_over_20mb() -> None:
    # Kết hợp 300 KB ngẫu nhiên + 21 MB số 0: file nén ~320 KB (<2 MB), tỉ lệ ~66 (<100),
    # nhưng dung lượng giải nén > 20 MB.
    payload = random.Random(0).randbytes(300_000) + b"0" * (21 * 1024 * 1024)
    data = _make_docx_zip({"word/document.xml": payload})
    assert len(data) < 2 * 1024 * 1024
    with pytest.raises(ApiError) as e:
        sniff_upload(data, "bomb.docx")
    assert (e.value.status, e.value.code) == (413, "too_large")


def test_sniff_docx_rejects_high_compression_ratio_over_1mb() -> None:
    # 2 MB số 0 nén còn ~2 KB (tỉ lệ > 100) dù tổng giải nén < 20 MB.
    data = _make_docx_zip({"word/document.xml": b"0" * (2 * 1024 * 1024)})
    assert len(data) < 20_000
    with pytest.raises(ApiError) as e:
        sniff_upload(data, "ratio-bomb.docx")
    assert (e.value.status, e.value.code) == (413, "too_large")


def test_sniff_docx_allows_small_compressible_file_under_1mb() -> None:
    # File hợp lệ nhỏ (<= 1 MB giải nén) không bị báo nhầm dù tỉ lệ nén cao.
    data = _make_docx_zip({"word/document.xml": b"0" * (512 * 1024)})
    assert sniff_upload(data, "small.docx") == DOCX


def test_sniff_docx_rejects_spoofed_uncompressed_header() -> None:
    # Header khai báo 100 byte nhưng luồng DEFLATE thật 21 MB: đọc phát hiện CRC/header sai.
    real_size = 21 * 1024 * 1024
    honest = _make_docx_zip({"word/document.xml": b"0" * real_size})
    spoofed = _spoof_zip_uncompressed_size(honest, real_size, 100)
    assert len(spoofed) < 100_000
    with pytest.raises(ApiError) as e:
        sniff_upload(spoofed, "spoofed.docx")
    assert (e.value.status, e.value.code) == (415, "unsupported_type")


def test_sniff_docx_rejects_non_deflate_compression() -> None:
    # DOCX chuẩn chỉ dùng STORED/DEFLATED; LZMA/BZIP2 trong zipfile không giới hạn đọc từng khối.
    data = _make_docx_zip({"word/document.xml": b"<w:document/>"}, compress=zipfile.ZIP_LZMA)
    with pytest.raises(ApiError) as e:
        sniff_upload(data, "lzma.docx")
    assert (e.value.status, e.value.code) == (415, "unsupported_type")


async def test_upload_docx_zip_bomb_rejected_without_consuming_quota(
    make_client, headers  # type: ignore[no-untyped-def]
) -> None:
    bomb = _make_docx_zip({"word/document.xml": b"0" * (21 * 1024 * 1024)})
    assert len(bomb) < 100_000
    async with make_client(upload_enabled=True) as c:
        r = await _up(c, headers, "bomb.docx", bomb, DOCX)
        assert (r.status_code, r.json()["error"]["code"]) == (413, "too_large")
        left = (await c.get("/api/config", headers=headers)).json()["quota"]["uploads_left_today"]
        assert left == 3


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


async def test_upload_quota_per_ip_blocks_new_client_ids(make_client) -> None:  # type: ignore[no-untyped-def]
    now = datetime(2026, 12, 4, 5, 0, tzinfo=UTC)
    cid1 = "11111111-1111-4111-8111-111111111111"
    cid2 = "22222222-2222-4222-8222-222222222222"
    cid3 = "33333333-3333-4333-8333-333333333333"
    cid4 = "44444444-4444-4444-8444-444444444444"
    async with make_client(
        clock=lambda: now,
        upload_enabled=True,
        trust_proxy=True,
        uploads_per_client_per_day=5,
        uploads_per_ip_per_day=2,
        uploads_global_per_day=50,
    ) as c:
        h1 = {"X-Client-Id": cid1, "X-Forwarded-For": "203.0.113.10"}
        h2 = {"X-Client-Id": cid2, "X-Forwarded-For": "203.0.113.10"}
        h3 = {"X-Client-Id": cid3, "X-Forwarded-For": "203.0.113.10"}
        h_other_ip = {"X-Client-Id": cid4, "X-Forwarded-For": "203.0.113.20"}
        assert (await _up(c, h1, "a.docx", make_docx(), DOCX)).status_code == 201
        assert (await _up(c, h2, "a.docx", make_docx(), DOCX)).status_code == 201
        r = await _up(c, h3, "a.docx", make_docx(), DOCX)
        assert (r.status_code, r.json()["error"]["code"]) == (429, "quota_exhausted")
        assert r.json()["error"]["resets_at"] == "2026-12-05T00:00:00+07:00"
        # IP khác vẫn upload được bình thường.
        assert (await _up(c, h_other_ip, "a.docx", make_docx(), DOCX)).status_code == 201


async def test_upload_quota_global_blocks_across_ips(make_client) -> None:  # type: ignore[no-untyped-def]
    now = datetime(2026, 12, 4, 5, 0, tzinfo=UTC)
    cid1 = "11111111-1111-4111-8111-111111111111"
    cid2 = "22222222-2222-4222-8222-222222222222"
    cid3 = "33333333-3333-4333-8333-333333333333"
    async with make_client(
        clock=lambda: now,
        upload_enabled=True,
        trust_proxy=True,
        uploads_per_client_per_day=5,
        uploads_per_ip_per_day=5,
        uploads_global_per_day=2,
    ) as c:
        h1 = {"X-Client-Id": cid1, "X-Forwarded-For": "203.0.113.1"}
        h2 = {"X-Client-Id": cid2, "X-Forwarded-For": "203.0.113.2"}
        h3 = {"X-Client-Id": cid3, "X-Forwarded-For": "203.0.113.3"}
        assert (await _up(c, h1, "a.docx", make_docx(), DOCX)).status_code == 201
        assert (await _up(c, h2, "a.docx", make_docx(), DOCX)).status_code == 201
        r = await _up(c, h3, "a.docx", make_docx(), DOCX)
        assert (r.status_code, r.json()["error"]["code"]) == (429, "quota_exhausted")
        assert r.json()["error"]["resets_at"] == "2026-12-05T00:00:00+07:00"
