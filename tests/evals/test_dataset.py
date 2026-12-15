"""Test schema manifest dataset eval và nạp hợp đồng mẫu."""

from __future__ import annotations

import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from src.evals.dataset import (
    Coverage,
    Frame,
    Label,
    Manifest,
    PartySpec,
    load_coverage,
    load_dataset,
    save_manifest,
)
from src.guardrails.text import nfc

FIXTURE = Path("tests/fixtures/evals/dataset")


def make_label(**overrides: Any) -> Label:
    values: dict[str, Any] = {
        "id": "label-1",
        "category": "unfavorable",
        "group": "B1",
        "anchor": "Bên mua chịu thiệt hại",
        "severity": "medium",
        "rationale": "Nhãn thử nghiệm.",
    }
    values.update(overrides)
    return Label.model_validate(values)


def make_manifest(labels: list[Label]) -> Manifest:
    return Manifest(
        id="tst-x",
        split="dev",
        kind="seeded",
        contract_type="mua_ban_hang_hoa",
        run_role="ben_mua",
        signed_date=date(2026, 9, 15),
        upload_date=date(2026, 10, 1),
        frame=Frame(kind="llm_frame", ref="Khung thử nghiệm"),
        parties=[
            PartySpec(key="A", role_code="ben_ban"),
            PartySpec(key="B", role_code="ben_mua"),
        ],
        labels=labels,
    )


def test_load_dataset_reads_two_sorted_nfc_cases_and_legal_basis() -> None:
    cases = load_dataset(FIXTURE)

    assert [case.manifest.id for case in cases] == ["tst-01", "tst-02"]
    first = cases[0]
    assert first.manifest.labels[0].legal_basis[0].article == "1"
    contract_path = FIXTURE / "contracts" / "tst-01" / "contract.txt"
    assert first.text == nfc(contract_path.read_text(encoding="utf-8"))
    assert unicodedata.is_normalized("NFC", first.text)
    assert "Hợp đồng" in first.text
    assert first.input_path == first.dir / "contract.txt"

    assert cases[1].manifest.kind == "clean"
    assert cases[1].manifest.split == "holdout"
    assert cases[1].manifest.labels == []


def test_load_dataset_normalizes_contract_text_to_nfc(tmp_path: Path) -> None:
    source_dir = FIXTURE / "contracts" / "tst-01"
    case_dir = tmp_path / "contracts" / "tst-01"
    case_dir.mkdir(parents=True)
    original_text = (source_dir / "contract.txt").read_text(encoding="utf-8")
    nfd_text = unicodedata.normalize("NFD", original_text)
    (case_dir / "contract.txt").write_text(nfd_text, encoding="utf-8")
    manifest_text = (source_dir / "manifest.yaml").read_text(encoding="utf-8")
    (case_dir / "manifest.yaml").write_text(manifest_text, encoding="utf-8")

    cases = load_dataset(tmp_path)

    assert cases[0].text == nfc(original_text)
    assert unicodedata.is_normalized("NFC", cases[0].text)


def test_label_requires_exactly_one_anchor_or_checklist_topic() -> None:
    with pytest.raises(ValidationError):
        make_label(anchor="Điều khoản có hiệu lực", checklist_topic="bao_hanh")

    with pytest.raises(ValidationError):
        make_label(anchor=None, checklist_topic=None)

    checklist_label = make_label(anchor=None, checklist_topic="bao_hanh", group="B2")
    assert checklist_label.anchor is None
    assert checklist_label.checklist_topic == "bao_hanh"


def test_label_group_must_match_category() -> None:
    with pytest.raises(ValidationError):
        make_label(category="illegal", group="B1", severity="critical")

    illegal_label = make_label(category="illegal", group="L1", severity="critical")
    assert illegal_label.category == "illegal"
    assert illegal_label.group == "L1"


def test_scorable_and_scored_labels_depend_on_review_status() -> None:
    draft = make_label(status="draft")
    manifest = make_manifest(labels=[draft])
    assert manifest.scorable is False
    assert manifest.scored_labels == []

    reviewed = draft.model_copy(update={"status": "reviewed"})
    reviewed_manifest = manifest.model_copy(update={"labels": [reviewed]})
    assert reviewed_manifest.scorable is True
    assert reviewed_manifest.scored_labels == [reviewed]

    rejected = draft.model_copy(update={"status": "rejected"})
    rejected_manifest = manifest.model_copy(update={"labels": [rejected]})
    assert rejected_manifest.scorable is True
    assert rejected_manifest.scored_labels == []

    mixed_manifest = manifest.model_copy(update={"labels": [reviewed, rejected]})
    assert mixed_manifest.scorable is True
    assert mixed_manifest.scored_labels == [reviewed]


def test_save_manifest_round_trip_preserves_order_and_vietnamese(tmp_path: Path) -> None:
    original_case = load_dataset(FIXTURE)[0]
    original_manifest = original_case.manifest
    rationale = "Lý do pháp lý có dấu: bên bị thiệt, mức phạt không hợp lý."
    frame_title = "Khung hợp đồng thử nghiệm có dấu"
    party_name = "Công ty TNHH Thử Nghiệm Đã Kiểm Chứng"

    first_label = original_manifest.labels[0].model_copy(update={"rationale": rationale})
    labels = [first_label, *original_manifest.labels[1:]]
    first_party = original_manifest.parties[0].model_copy(update={"name": party_name})
    parties = [first_party, original_manifest.parties[1]]
    frame = original_manifest.frame.model_copy(update={"ref": frame_title})
    updated_manifest = original_manifest.model_copy(
        update={"labels": labels, "parties": parties, "frame": frame}
    )

    root = tmp_path / "dataset"
    case_dir = root / "contracts" / original_manifest.id
    case_dir.mkdir(parents=True)
    (case_dir / "contract.txt").write_text(original_case.text, encoding="utf-8")
    saved_case = original_case.model_copy(update={"dir": case_dir, "manifest": updated_manifest})

    save_manifest(saved_case)
    reloaded = load_dataset(root)

    assert len(reloaded) == 1
    assert reloaded[0].manifest == updated_manifest
    assert reloaded[0].text == original_case.text

    written = (case_dir / "manifest.yaml").read_text(encoding="utf-8")
    document = yaml.safe_load(written)
    assert list(document.keys()) == list(Manifest.model_fields.keys())
    for accented_text in (rationale, frame_title, party_name):
        assert accented_text in written
        assert unicodedata.is_normalized("NFC", accented_text)


def test_load_coverage_reads_items_for_tst_01_only() -> None:
    coverage = load_coverage(FIXTURE)

    assert isinstance(coverage, Coverage)
    items = [item for item in coverage.items if item.contract_id == "tst-01"]
    assert len(items) >= 4
    assert {item.group for item in items} >= {"L1", "L2", "B1", "B2"}
    assert {item.contract_id for item in coverage.items} == {"tst-01"}

    by_group = {item.group: item for item in items}
    assert by_group["L1"].category == "illegal"
    assert by_group["L1"].rule_id == "TEST-PENALTY"
    assert by_group["L1"].law == "01/2026/TEST"
    assert by_group["L1"].article == "1"
    assert by_group["L2"].category == "illegal"
    assert by_group["L2"].law == "01/2026/TEST"
    assert by_group["L2"].article == "1"
    assert by_group["B1"].category == "unfavorable"
    assert by_group["B1"].group == "B1"
    assert by_group["B2"].category == "unfavorable"
    assert len({item.id for item in items}) == len(items)
