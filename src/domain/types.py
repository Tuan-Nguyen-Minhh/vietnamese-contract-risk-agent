"""Kiểu miền dùng chung: vai trò, bước agent, điều khoản, bên, metadata, giả định."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

RoleCode = Literal[
    "auto",
    "ben_ban",
    "ben_mua",
    "ben_cung_cap_dich_vu",
    "ben_su_dung_dich_vu",
    "nguoi_lao_dong",
    "nguoi_su_dung_lao_dong",
    "ben_cho_thue",
    "ben_thue",
]

# Bẫy tên gọi: `AgentStep` (bước agent) và `UnfavorableGroup` (nhóm bất lợi) là hai kiểu riêng,
# dù cả hai đều có mã B1–B5. Không dùng chung.
AgentStep = Literal["B1", "B2", "B3", "B4", "B5", "QA"]
IllegalGroup = Literal["L1", "L2", "L3", "L4", "L5"]
UnfavorableGroup = Literal["B1", "B2", "B3", "B4", "B5"]

RunKind = Literal["initial", "followup", "rerun"]
ContentOrigin = Literal["sample", "upload"]

AssumptionField = Literal["signed_date", "contract_type", "user_party"]


class Clause(BaseModel):
    """Một đơn vị điều khoản (khoản); `text[start:end] == text` trong văn bản gốc."""

    id: str
    label: str
    heading: str | None
    text: str
    start: int
    end: int


class Party(BaseModel):
    id: str
    name: str
    role_code: RoleCode
    is_user: bool


class Metadata(BaseModel):
    contract_type: str
    contract_type_label: str
    title: str
    signed_date: date
    value: str | None
    parties: list[Party]
    user_party: RoleCode
    user_party_guessed: bool = False


class Assumption(BaseModel):
    """Thông tin agent tự điền khi hợp đồng thiếu; luôn hiện trong báo cáo, người dùng sửa được."""

    id: str
    field: AssumptionField
    value: str
    text: str
    editable: bool = True


class LegalRef(BaseModel):
    """Căn cứ pháp lý: số hiệu văn bản + số điều + nhãn, không phải tên văn bản."""

    law: str
    article: str
    label: str
