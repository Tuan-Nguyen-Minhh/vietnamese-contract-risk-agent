"""Test `validate_dataset` và CLI `validate`."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from src.domain.codes import load_codes
from src.evals.dataset import CoverageItem
from src.evals.validate import Issue, _coverage_issues, validate_dataset

REPO_ROOT = Path(__file__).resolve().parents[2]
VALID_ROOT = REPO_ROOT / "tests" / "fixtures" / "evals" / "dataset"
INVALID_ROOT = REPO_ROOT / "tests" / "fixtures" / "evals" / "invalid"
LAWS_DIR = REPO_ROOT / "tests" / "fixtures" / "laws_pipeline"
RULES_DIR = REPO_ROOT / "tests" / "fixtures" / "rules"
CODES = load_codes()

REQUIRED_INVALID_CODES = [
    "anchor_count",
    "illegal_shape",
    "basis_missing",
    "basis_window",
    "rule_missing",
    "party_key",
    "party_ambiguous",
    "fake_data",
    "split",
]

FIRST_LINE = "Hợp đồng mẫu tự soạn cho mục đích thử nghiệm. Các bên, số liệu là giả."


def run_validate(root: Path, laws_dir: Path = LAWS_DIR, rules_dir: Path = RULES_DIR) -> list[Issue]:
    return validate_dataset(root=root, laws_dir=laws_dir, rules_dir=rules_dir, codes=CODES)


def issues_with_code(issues: list[Issue], code: str) -> list[Issue]:
    return [issue for issue in issues if issue.code == code]


def test_valid_task_1_dataset_has_no_errors() -> None:
    issues = run_validate(VALID_ROOT)
    assert [issue for issue in issues if issue.level == "error"] == []


@pytest.mark.parametrize("code", REQUIRED_INVALID_CODES)
def test_invalid_fixture_reports_required_error(code: str) -> None:
    issues = run_validate(INVALID_ROOT / code)
    matching = [
        issue
        for issue in issues
        if issue.level == "error" and issue.code == code
    ]
    assert matching, issues


def test_laws_unavailable_is_one_warning_and_skips_basis_checks(tmp_path: Path) -> None:
    empty_laws = tmp_path / "laws"
    issues = run_validate(VALID_ROOT, laws_dir=empty_laws)

    laws_issues = issues_with_code(issues, "laws_unavailable")
    assert len(laws_issues) == 1
    assert laws_issues[0].level == "warning"
    assert laws_issues[0].contract_id is None
    assert not issues_with_code(issues, "basis_missing")
    assert not issues_with_code(issues, "basis_window")


def test_broken_manifest_is_schema_issue_without_stopping_other_contracts(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    contracts = root / "contracts"
    contracts.mkdir(parents=True)
    shutil.copytree(VALID_ROOT / "contracts" / "tst-01", contracts / "tst-01")
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")

    bad_dir = contracts / "bad-01"
    bad_dir.mkdir()
    (bad_dir / "contract.txt").write_text(FIRST_LINE + "\n", encoding="utf-8")
    (bad_dir / "manifest.yaml").write_text(
        """id: bad-01
split: dev
kind: seeded
contract_type: mua_ban_hang_hoa
run_role: ben_mua
signed_date: 2026-09-15
upload_date: 2026-10-01
frame: {kind: llm_frame, ref: Khung kiểm thử}
parties: []
labels:
  - id: broken
    category: illegal
    group: B1
    anchor: Điều khoản kiểm tra
    severity: critical
    rationale: Nhãn hỏng.
""",
        encoding="utf-8",
    )

    issues = run_validate(root)
    schema_issues = issues_with_code(issues, "schema")
    assert any(issue.contract_id == "bad-01" and issue.level == "error" for issue in schema_issues)
    assert not any(issue.contract_id == "tst-01" and issue.code == "schema" for issue in issues)
    assert not any(
        issue.contract_id == "tst-01" and issue.code == "anchor_count" for issue in issues
    )
    # Hợp đồng hỏng không được làm sập hoặc loại kiểm tra của hợp đồng hợp lệ.


def test_broken_yaml_manifest_uses_directory_contract_id(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    case_dir = root / "contracts" / "directory-id"
    case_dir.mkdir(parents=True)
    (case_dir / "contract.txt").write_text(FIRST_LINE + "\n", encoding="utf-8")
    (case_dir / "manifest.yaml").write_text("id: [unterminated\n", encoding="utf-8")
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")

    issues = run_validate(root)
    schema_issues = issues_with_code(issues, "schema")
    assert any(issue.contract_id == "directory-id" for issue in schema_issues)


def test_codes_contract_type_and_role_code(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    case_dir = root / "contracts" / "bad-01"
    shutil.copytree(VALID_ROOT / "contracts" / "tst-01", case_dir)
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")
    manifest_path = case_dir / "manifest.yaml"
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    data["id"] = "bad-01"
    data["contract_type"] = "no_such_contract_type"
    data["parties"][0]["role_code"] = "ben_ban"
    data["parties"][1]["role_code"] = "ben_mua"
    # Xóa các nhãn hợp lệ để test chỉ soi `codes`, không tạo nhiễu anchor/basis.
    data["labels"] = []
    data["negatives"] = []
    data["acceptable"] = []
    manifest_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    issues = run_validate(root)
    assert issues_with_code(issues, "codes")
    assert any(issue.code == "codes" and issue.contract_id == "bad-01" for issue in issues)


def test_unfavorable_shape_rejects_unknown_checklist_topic(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    case_dir = root / "contracts" / "bad-01"
    shutil.copytree(VALID_ROOT / "contracts" / "tst-01", case_dir)
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")
    manifest_path = case_dir / "manifest.yaml"
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    data["id"] = "bad-01"
    data["labels"] = [
        {
            "id": "bad-b2",
            "category": "unfavorable",
            "group": "B2",
            "anchor": None,
            "checklist_topic": "no_such_topic",
            "severity": "low",
            "rationale": "Chủ đề không có trong codes.",
            "status": "reviewed",
        }
    ]
    data["negatives"] = []
    data["acceptable"] = []
    manifest_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    issues = run_validate(root)
    assert any(
        issue.code == "unfavorable_shape" and issue.contract_id == "bad-01" for issue in issues
    )


def test_anchor_matching_uses_normalize_for_match(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    case_dir = root / "contracts" / "spacing"
    case_dir.mkdir(parents=True)
    (case_dir / "contract.txt").write_text(
        FIRST_LINE + "\n\nBên   mua\nphải   trả.\n", encoding="utf-8"
    )
    data = {
        "id": "spacing",
        "split": "holdout",
        "kind": "clean",
        "contract_type": "mua_ban_hang_hoa",
        "run_role": "ben_mua",
        "signed_date": "2026-09-15",
        "upload_date": "2026-10-01",
        "frame": {"kind": "llm_frame", "ref": "Khung kiểm thử"},
        "parties": [{"key": "A", "role_code": "ben_ban"}, {"key": "B", "role_code": "ben_mua"}],
        "labels": [],
        "acceptable": [{"anchor": "Bên mua phải trả", "category": "unfavorable", "group": "B1"}],
    }
    (case_dir / "manifest.yaml").write_text(
        yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
    )
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")

    issues = run_validate(root)
    assert not any(
        issue.code == "anchor_count" and issue.contract_id == "spacing" for issue in issues
    )


@pytest.mark.parametrize(
    ("text", "expect_fake_data"),
    [
        ("Mã số thuế 0312345678.", True),
        ("Mã số thuế 0312345678901.", True),
        ("Mã số thuế 0000123456.", False),
        ("Mã số thuế 0000123456789.", False),
        ("CCCD 012345678901.", True),
        ("CCCD 000000123456.", False),
        ("Điện thoại 0912345678.", True),
        ("Điện thoại 0000912345.", False),
        ("Ngày 2026-12-09 và số 123.", False),
        ("Chuỗi dài 90312345678 không tách.", False),
    ],
)
def test_fake_data_digit_runs(text: str, expect_fake_data: bool) -> None:
    from src.evals.validate import _has_invalid_fake_data_digits

    assert _has_invalid_fake_data_digits(text) is expect_fake_data


def test_expect_basis_out_of_window_inverts_basis_window(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    contracts = root / "contracts"
    contracts.mkdir(parents=True)
    shutil.copytree(VALID_ROOT / "contracts" / "tst-01", contracts / "tst-01")
    (root / "coverage.yaml").write_text("items: []\n", encoding="utf-8")
    manifest_path = contracts / "tst-01" / "manifest.yaml"
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    data["expect_basis_out_of_window"] = True
    manifest_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    issues = run_validate(root)
    assert issues_with_code(issues, "basis_window")


def test_pending_planned_coverage_levels_and_planned_threshold() -> None:
    def item(status: str) -> CoverageItem:
        return CoverageItem(
            id="cov-x",
            contract_id="x",
            category="illegal",
            group="L1",
            status=status,  # type: ignore[arg-type]
        )

    pending = _coverage_issues([], [item("pending")], rule_ids=set(), seeded_scorable_count=0)
    pending_item = next(issue for issue in pending if issue.contract_id == "x")
    assert pending_item.level == "warning"

    planned_under = _coverage_issues(
        [], [item("planned")], rule_ids=set(), seeded_scorable_count=17
    )
    planned_under_item = next(issue for issue in planned_under if issue.contract_id == "x")
    assert planned_under_item.level == "warning"

    planned_at = _coverage_issues([], [item("planned")], rule_ids=set(), seeded_scorable_count=18)
    planned_at_item = next(issue for issue in planned_at if issue.contract_id == "x")
    assert planned_at_item.level == "error"


def test_coverage_optional_fields_must_match() -> None:
    from datetime import date

    from src.evals.dataset import ContractCase, Frame, Label, LegalRefLabel, Manifest, PartySpec
    from src.evals.validate import _item_covered

    checked_label = Label(
        id="l1",
        category="illegal",
        group="L1",
        anchor="Điều khoản kiểm tra",
        legal_basis=[LegalRefLabel(law="01/2026/TEST", article="1")],
        rule_id="R1",
        severity="critical",
        rationale="Kiểm tra coverage.",
        status="reviewed",
    )
    manifest = Manifest(
        id="x",
        split="dev",
        kind="seeded",
        contract_type="mua_ban_hang_hoa",
        run_role="ben_mua",
        signed_date=None,
        upload_date=date(2026, 10, 1),
        frame=Frame(kind="llm_frame", ref="Khung kiểm thử"),
        parties=[PartySpec(key="A", role_code="ben_ban"), PartySpec(key="B", role_code="ben_mua")],
        labels=[checked_label],
    )
    case = ContractCase(
        manifest=manifest,
        dir=Path("."),
        text="Điều khoản kiểm tra",
        input_path=Path("contract.txt"),
    )
    item = CoverageItem(
        id="cov-l1",
        contract_id="x",
        category="illegal",
        group="L1",
        rule_id="R1",
        law="01/2026/TEST",
        article="1",
    )

    assert _item_covered(case, item)
    assert not _item_covered(case, item.model_copy(update={"rule_id": "R2"}))
    assert not _item_covered(case, item.model_copy(update={"law": "99/2026/TEST"}))
    assert not _item_covered(case, item.model_copy(update={"article": "2"}))
    assert not _item_covered(case, item.model_copy(update={"group": "L2"}))
    assert not _item_covered(case, item.model_copy(update={"contract_id": "other"}))


def test_cli_validate_invalid_returns_1_and_prints_issue(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from src.evals.cli import main

    code = main(
        [
            "validate",
            "--root",
            str(INVALID_ROOT / "anchor_count"),
            "--laws",
            str(LAWS_DIR),
            "--rules",
            str(RULES_DIR),
        ]
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "anchor_count" in out
    lines_with_code = [line for line in out.splitlines() if " anchor_count:" in line]
    assert lines_with_code
    for line in lines_with_code:
        level, rest = line.split(" ", 1)
        contract_id, message = rest.split(" ", 1)
        _code, rendered_message = message.split(": ", 1)
        assert level in {"ERROR", "WARNING"}
        assert contract_id == "bad-01"
        assert rendered_message


def test_cli_validate_strict_treats_warnings_as_errors(capsys: pytest.CaptureFixture[str]) -> None:
    from src.evals.cli import main

    root = VALID_ROOT
    args = [
        "validate",
        "--root",
        str(root),
        "--laws",
        str(LAWS_DIR),
        "--rules",
        str(RULES_DIR),
    ]
    assert main(args) == 0
    capsys.readouterr()
    assert main([*args, "--strict"]) == 1
    out = capsys.readouterr().out
    assert "WARNING" in out
