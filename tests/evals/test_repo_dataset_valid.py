"""Kiểm chứng dataset thật khi repo đã có hợp đồng eval."""

from pathlib import Path

import pytest

from src.domain.codes import load_codes
from src.evals.dataset import DATASET_ROOT
from src.evals.validate import validate_dataset

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_repo_dataset_has_no_validation_errors() -> None:
    root = REPO_ROOT / DATASET_ROOT
    contracts = root / "contracts"
    if not contracts.exists() or not any(contracts.glob("*/manifest.yaml")):
        pytest.skip("evals/datasets chưa có hợp đồng")

    issues = validate_dataset(
        root=root,
        laws_dir=REPO_ROOT / "laws",
        rules_dir=REPO_ROOT / "rules",
        codes=load_codes(),
    )
    errors = [issue for issue in issues if issue.level == "error"]
    assert errors == []
