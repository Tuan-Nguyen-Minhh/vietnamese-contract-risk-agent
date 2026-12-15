"""`Checklists` Protocol + `StubChecklists` (spec agent §9.3; plan agent Task 8).

Checklist YAML thật (`checklists/<loại hợp đồng>.yaml`, plan quy tắc Task 11) cài cùng
Protocol; `StubChecklists` chỉ dùng cho test với fixture giả. `ChecklistItem` là kiểu
duy nhất; mã loại hợp đồng/mã vai trò trong `rules/codes.yaml` + `RoleCode`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal, Protocol, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from src.domain.codes import Codes
from src.domain.types import RoleCode
from src.guardrails.text import nfc
from src.rules_engine.loader import RuleLoadError, _format_validation_error, _nfc_deep
from src.rules_engine.models import LegalRefSpec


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
        return [item for ct, role, item in self._items if ct == contract_type and role == role_code]


# ---------------------------------------------------------------------------
# Checklist YAML thật (spec quy tắc §11; plan quy tắc Task 7)
# ---------------------------------------------------------------------------

_STRICT = ConfigDict(extra="forbid")


class ChecklistEntry(BaseModel):
    """Một mục trong `checklists/<loại hợp đồng>.yaml` (spec §11.1)."""

    model_config = _STRICT

    topic: str
    roles: list[RoleCode] = Field(min_length=1)
    title: str
    severity: Literal["medium", "low"]
    why: str
    suggestion: str
    legal_basis: list[LegalRefSpec] = Field(default_factory=list)
    effective_from: date
    effective_to: date | None = None

    @field_validator("roles")
    @classmethod
    def _no_auto(cls, v: list[RoleCode]) -> list[RoleCode]:
        if "auto" in v:
            raise ValueError("roles: không dùng mã auto (chỉ vai trò cụ thể)")
        return v

    @model_validator(mode="after")
    def _window(self) -> Self:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to: trước effective_from")
        return self


class ChecklistFile(BaseModel):
    model_config = _STRICT

    contract_type: str
    items: list[ChecklistEntry]


def collect_checklists(
    checklists_dir: Path, codes: Codes
) -> tuple[dict[str, ChecklistFile], list[str]]:
    """Đọc `*.yaml`; trả (loại hợp đồng -> file) hợp lệ và lỗi (mỗi lỗi bắt đầu bằng đường dẫn)."""
    files: dict[str, ChecklistFile] = {}
    errors: list[str] = []
    if not checklists_dir.is_dir():
        return files, errors
    for path in sorted(checklists_dir.glob("*.yaml")):
        try:
            with path.open(encoding="utf-8") as f:
                raw = yaml.safe_load(f)
        except yaml.YAMLError as exc:
            errors.append(f"{path}: YAML không đọc được: {exc}")
            continue
        if not isinstance(raw, dict):
            errors.append(f"{path}: file phải là một mapping")
            continue
        try:
            parsed = ChecklistFile.model_validate(_nfc_deep(raw))
        except ValidationError as exc:
            errors.extend(f"{path}: {m}" for m in _format_validation_error(exc))
            continue
        file_errors: list[str] = []
        if parsed.contract_type != path.stem:
            file_errors.append(
                f"contract_type: {parsed.contract_type!r} khác tên file {path.stem!r}"
            )
        if parsed.contract_type not in codes.contract_types:
            file_errors.append(
                f"contract_type: mã {parsed.contract_type!r} không có trong codes.yaml"
            )
        for i, entry in enumerate(parsed.items):
            if entry.topic not in codes.clause_topics:
                file_errors.append(f"items.{i}.topic: mã {entry.topic!r} không có trong codes.yaml")
        if file_errors:
            errors.extend(f"{path}: {m}" for m in file_errors)
            continue
        files[parsed.contract_type] = parsed
    return files, errors


class YamlChecklists:
    """Checklist đọc từ `checklists/*.yaml`; cài `Checklists` Protocol."""

    def __init__(self, files: dict[str, ChecklistFile]) -> None:
        self._files = files

    @classmethod
    def load(cls, checklists_dir: Path, codes: Codes) -> YamlChecklists:
        """Gom lỗi mọi file rồi ném một `RuleLoadError`. Thư mục không có thì rỗng."""
        files, errors = collect_checklists(checklists_dir, codes)
        if errors:
            raise RuleLoadError(checklists_dir, errors)
        return cls(files)

    def get(self, contract_type: str, role_code: str, on_date: date) -> list[ChecklistItem]:
        """Mục có `role_code` trong `roles` và còn hiệu lực tại `on_date` (gồm cả ngày kết thúc)."""
        file = self._files.get(contract_type)
        if file is None:
            return []
        return [
            ChecklistItem(
                topic=e.topic,
                title=e.title,
                severity=e.severity,
                why=e.why,
                suggestion=e.suggestion,
            )
            for e in file.items
            if role_code in e.roles
            and e.effective_from <= on_date
            and (e.effective_to is None or on_date <= e.effective_to)
        ]
