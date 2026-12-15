"""Schema manifest và nạp dataset eval (spec eval mục 4)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, Field, model_validator

from src.domain.types import IllegalGroup, RoleCode, UnfavorableGroup
from src.guardrails.text import nfc

Split = Literal["dev", "holdout"]
ContractKind = Literal["seeded", "clean", "robustness"]
LabelStatus = Literal["draft", "reviewed", "rejected"]
Category = Literal["illegal", "unfavorable"]
Severity = Literal["critical", "medium", "low"]
Origin = Literal["seeded", "frame"]

DATASET_ROOT = Path("evals/datasets")

_ILLEGAL_GROUPS = frozenset({"L1", "L2", "L3", "L4", "L5"})
_UNFAVORABLE_GROUPS = frozenset({"B1", "B2", "B3", "B4", "B5"})
_REVIEWED_OR_REJECTED = frozenset({"reviewed", "rejected"})


class Frame(BaseModel):
    kind: Literal["official_form", "llm_frame"]
    ref: str
    url: str | None = None


class PartySpec(BaseModel):
    key: str
    role_code: RoleCode
    name: str | None = None


class LegalRefLabel(BaseModel):
    law: str
    article: str


class Label(BaseModel):
    id: str
    category: Category
    group: IllegalGroup | UnfavorableGroup
    also_accept_groups: list[str] = Field(default_factory=list)
    anchor: str | None = None
    checklist_topic: str | None = None
    legal_basis: list[LegalRefLabel] = Field(default_factory=list)
    rule_id: str | None = None
    disadvantaged: list[str] = Field(default_factory=list)
    severity: Severity
    rationale: str
    origin: Origin = "seeded"
    status: LabelStatus = "draft"
    reviewed_by: str | None = None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def check_cross_field_constraints(self) -> Self:
        has_anchor = self.anchor is not None
        has_checklist_topic = self.checklist_topic is not None
        if has_anchor == has_checklist_topic:
            raise ValueError("Label phải có đúng một trong `anchor`, `checklist_topic`.")

        valid_groups = _ILLEGAL_GROUPS if self.category == "illegal" else _UNFAVORABLE_GROUPS
        if self.group not in valid_groups:
            raise ValueError("`group` không khớp `category`.")
        return self


class Acceptable(BaseModel):
    anchor: str
    category: Category
    group: str


class Negative(BaseModel):
    anchor: str
    rule_id: str


class ExpectedAssumption(BaseModel):
    field: Literal["signed_date", "contract_type", "user_party"]


class Manifest(BaseModel):
    id: str
    split: Split
    kind: ContractKind
    contract_type: str
    run_role: RoleCode
    signed_date: date | None
    upload_date: date
    frame: Frame
    parties: list[PartySpec]
    expected_assumptions: list[ExpectedAssumption] = Field(default_factory=list)
    labels: list[Label] = Field(default_factory=list)
    acceptable: list[Acceptable] = Field(default_factory=list)
    negatives: list[Negative] = Field(default_factory=list)
    expect_basis_out_of_window: bool = False

    @property
    def scorable(self) -> bool:
        return all(label.status in _REVIEWED_OR_REJECTED for label in self.labels)

    @property
    def scored_labels(self) -> list[Label]:
        return [label for label in self.labels if label.status == "reviewed"]


class ContractCase(BaseModel):
    manifest: Manifest
    dir: Path
    text: str
    input_path: Path


class CoverageItem(BaseModel):
    id: str
    contract_id: str
    category: Category
    group: str
    rule_id: str | None = None
    law: str | None = None
    article: str | None = None
    number_form: str | None = None
    near_miss: bool = False
    cross_doc: bool = False
    status: Literal["planned", "pending"] = "planned"


class Coverage(BaseModel):
    items: list[CoverageItem] = Field(default_factory=list)


def load_dataset(root: Path = DATASET_ROOT) -> list[ContractCase]:
    """Nạp các hợp đồng trong ``root/contracts``, sắp theo `id`, chuẩn hóa NFC."""
    contracts_root = root / "contracts"
    cases: list[ContractCase] = []
    for manifest_path in contracts_root.glob("*/manifest.yaml"):
        with manifest_path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        manifest = Manifest.model_validate(data)

        case_dir = manifest_path.parent
        contract_txt = case_dir / "contract.txt"
        contract_docx = case_dir / "contract.docx"
        input_path = contract_docx if contract_docx.exists() else contract_txt
        text = nfc(contract_txt.read_text(encoding="utf-8")) if contract_txt.exists() else ""
        cases.append(
            ContractCase(manifest=manifest, dir=case_dir, text=text, input_path=input_path)
        )

    cases.sort(key=lambda case: case.manifest.id)
    return cases


def load_coverage(root: Path = DATASET_ROOT) -> Coverage:
    with (root / "coverage.yaml").open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {"items": []}
    return Coverage.model_validate(data)


def save_manifest(case: ContractCase) -> None:
    """Ghi `manifest.yaml`, giữ thứ tự khóa theo model và chữ Unicode không escape."""
    case.dir.mkdir(parents=True, exist_ok=True)
    data = case.manifest.model_dump(mode="json")
    with (case.dir / "manifest.yaml").open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
