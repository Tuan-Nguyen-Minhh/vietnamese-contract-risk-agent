"""`Checklists` Protocol + `StubChecklists` (spec agent §9.3; plan agent Task 8).

Checklist YAML thật (`checklists/<loại hợp đồng>.yaml`, plan quy tắc Task 11) cài cùng
Protocol; `StubChecklists` chỉ dùng cho test với fixture giả. `ChecklistItem` là kiểu
duy nhất; mã loại hợp đồng/mã vai trò trong `rules/codes.yaml` + `RoleCode`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal, Protocol

import yaml
from pydantic import BaseModel

from src.guardrails.text import nfc


class ChecklistItem(BaseModel):
    """Một mục checklist điều khoản cần có (spec agent §9.3)."""

    topic: str
    title: str
    severity: Literal["medium", "low"]
    why: str
    suggestion: str


class Checklists(Protocol):
    """Nguồn checklist điều khoản theo loại hợp đồng + vai trò (spec agent §9.3)."""

    def get(self, contract_type: str, role_code: str, on_date: date) -> list[ChecklistItem]:
        """Trả các mục checklist áp dụng; lọc hiệu lực tại `on_date` khi dữ liệu có khoảng."""
        ...


class StubChecklists:
    """Bản giả chỉ cho test: danh sách phẳng `contract_type` + `role_code`."""

    def __init__(self, items: list[tuple[str, str, ChecklistItem]]) -> None:
        # (contract_type, role_code, item)
        self._items: list[tuple[str, str, ChecklistItem]] = items

    @classmethod
    def load(cls, path: Path) -> StubChecklists:
        """Nạp checklist giả từ YAML, NFC mọi chuỗi."""
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or []
        items: list[tuple[str, str, ChecklistItem]] = []
        for raw in data:
            severity = str(raw.get("severity", "medium"))
            if severity not in ("medium", "low"):
                raise ValueError(f"severity checklist không hợp lệ: {severity!r}")
            item = ChecklistItem(
                topic=nfc(str(raw["topic"])),
                title=nfc(str(raw["title"])),
                severity=severity,  # type: ignore[arg-type]
                why=nfc(str(raw.get("why", ""))),
                suggestion=nfc(str(raw.get("suggestion", ""))),
            )
            contract_type = nfc(str(raw.get("contract_type", "khac")))
            role_code = nfc(str(raw.get("role_code", "")))
            items.append((contract_type, role_code, item))
        return cls(items=items)

    def get(self, contract_type: str, role_code: str, on_date: date) -> list[ChecklistItem]:
        """Lọc theo `contract_type` + `role_code` (mã snake_case); `on_date` không dùng."""
        return [
            item
            for ct, role, item in self._items
            if ct == contract_type and role == role_code
        ]
