"""Phân tích giá trị sửa giả định (plan agent Task 18; spec agent §8).

`parse_edit` chuyển chuỗi do người dùng nhập thành giá trị chuẩn cho ba trường:
- `signed_date` -> ISO `YYYY-MM-DD`
- `contract_type` -> mã loại hợp đồng
- `user_party` -> mã vai trò `RoleCode`

Ngày ký tìm trong `value` các dạng `d/m/yyyy`, `d-m-yyyy`, `d.m.yyyy`, `yyyy-mm-dd`,
`ngày d tháng m năm yyyy` (tiếng Việt có dấu; chuẩn hóa NFC trước khi so regex; chấp nhận
cả dạng không dấu). Không hiểu thì ném `AgentError("invalid_edit", ..., False)`; message
chứa tên trường, KHÔNG chứa giá trị người nhập.
"""

from __future__ import annotations

import re
from datetime import date
from typing import cast, get_args

from src.agent.context import AgentError
from src.domain.codes import Codes
from src.domain.types import RoleCode
from src.guardrails.text import nfc

# `RoleCode` là nguồn duy nhất của mã vai trò (CLAUDE.md mục 6).
ROLE_CODES: frozenset[str] = frozenset(get_args(RoleCode))

# Dạng ISO `yyyy-mm-dd`.
_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")

# Dạng `d/m/yyyy`, `d-m-yyyy`, `d.m.yyyy` (ngày trước, năm sau; không đòi đủ 2 chữ số).
_DMY_DATE_RE = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")

# Dạng `ngày d tháng m năm yyyy` tiếng Việt (có dấu hoặc không dấu; không phân biệt hoa thường).
_VI_DATE_RE = re.compile(
    r"ng[àa]y\s+(\d{1,2})\s+th[aá]ng\s+(\d{1,2})\s+n[aă]m\s+(\d{4})",
    re.IGNORECASE,
)


def _try_make_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_signed_date(value: str) -> date | None:
    """Tìm trong `value` một ngày thực tế; trả `date`, không nhận ra -> `None`."""
    s = nfc(value).strip()
    if not s:
        return None

    # Dạng `ngày d tháng m năm yyyy` (không chứa dấu `/-.` bên trong) kiểm tra trước.
    match = _VI_DATE_RE.search(s)
    if match:
        parsed = _try_make_date(int(match[3]), int(match[2]), int(match[1]))
        if parsed is not None:
            return parsed

    # Dạng ISO `yyyy-mm-dd`.
    match = _ISO_DATE_RE.search(s)
    if match:
        parsed = _try_make_date(int(match[1]), int(match[2]), int(match[3]))
        if parsed is not None:
            return parsed

    # Dạng `d/m/yyyy`, `d-m-yyyy`, `d.m.yyyy`.
    match = _DMY_DATE_RE.search(s)
    if match:
        parsed = _try_make_date(int(match[3]), int(match[2]), int(match[1]))
        if parsed is not None:
            return parsed

    return None


def _parse_contract_type(value: str, codes: Codes) -> str | None:
    """Mã hoặc nhãn trong `codes.contract_types`; không phân biệt hoa thường."""
    s = nfc(value).strip().lower()
    if not s:
        return None
    for code, label in codes.contract_types.items():
        if code.lower() == s or label.lower() == s:
            return code
    return None


def _parse_user_party(value: str) -> RoleCode | None:
    """Mã vai trò `RoleCode`; không phân biệt hoa thường."""
    s = nfc(value).strip().lower()
    if s in ROLE_CODES:
        return cast(RoleCode, s)
    return None


def parse_edit(field: str, value: str, codes: Codes) -> str:
    """Phân tích giá trị sửa cho một trường giả định (plan Task 18).

    Args:
        field: Tên trường (`signed_date`, `contract_type`, `user_party`).
        value: Giá trị người dùng nhập (chuỗi tự do).
        codes: Danh sách mã loại hợp đồng.

    Returns:
        Giá trị chuẩn hóa: ISO `YYYY-MM-DD` cho `signed_date`, mã cho các trường còn lại.

    Raises:
        AgentError: `code="invalid_edit"`, message chứa tên trường, KHÔNG chứa giá trị nhập.
    """
    if field == "signed_date":
        parsed = _parse_signed_date(value)
        if parsed is None:
            raise AgentError("invalid_edit", f"Không hiểu giá trị sửa: {field}", False)
        return parsed.isoformat()

    if field == "contract_type":
        parsed_type = _parse_contract_type(value, codes)
        if parsed_type is None:
            raise AgentError("invalid_edit", f"Không hiểu giá trị sửa: {field}", False)
        return parsed_type

    if field == "user_party":
        parsed_role = _parse_user_party(value)
        if parsed_role is None:
            raise AgentError("invalid_edit", f"Không hiểu giá trị sửa: {field}", False)
        return parsed_role

    raise AgentError("invalid_edit", f"Không hiểu giá trị sửa: {field}", False)
