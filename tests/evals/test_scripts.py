"""Test script soạn dataset eval (plan eval Task 10) — không gọi mạng."""

from __future__ import annotations

import shutil
from collections import Counter
from datetime import date
from pathlib import Path

import docx
import yaml

from scripts.eval import draft_contract, draft_coverage, promote_sample, review_sheet
from src.api.samples import SampleCatalog
from src.evals.dataset import Coverage, load_dataset, save_manifest
from src.llm.fake import FakeLLM
from src.rules_engine.engine import StubRulesEngine

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "evals" / "dataset"
LAWS_PIPELINE = REPO_ROOT / "tests" / "fixtures" / "laws_pipeline"
RULES_DIR = REPO_ROOT / "rules"
FIRST_LINE = "Hợp đồng mẫu tự soạn cho mục đích thử nghiệm. Các bên, số liệu là giả."
FAKE_LAW_TEXT = "Nội dung giả của điều một, chỉ dùng cho test."
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _copy_fixture_dataset(tmp_path: Path) -> Path:
    root = tmp_path / "dataset"
    shutil.copytree(FIXTURE, root)
    return root


def _get_case(root: Path, contract_id: str):
    cases = {case.manifest.id: case for case in load_dataset(root)}
    return cases[contract_id]


def test_draft_contract_writes_fake_first_line_draft_labels_and_law_text_in_prompt(
    tmp_path: Path, capsys
) -> None:
    root = tmp_path / "dataset"
    (root / "contracts").mkdir(parents=True)
    coverage = {
        "items": [
            {
                "id": "mb-01-cov01",
                "contract_id": "mb-01",
                "category": "illegal",
                "group": "L1",
                "rule_id": None,
                "law": "01/2026/TEST",
                "article": "1",
                "number_form": "comma_percent",
                "near_miss": False,
                "cross_doc": False,
                "status": "planned",
            }
        ]
    }
    (root / "coverage.yaml").write_text(
        yaml.safe_dump(coverage, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    frame = tmp_path / "frame.txt"
    frame.write_text(
        "HỢP ĐỒNG MUA BÁN HÀNG HÓA\n\nĐiều 1. Giao hàng\nBên bán giao hàng cho Bên mua.\n",
        encoding="utf-8",
    )
    anchor = "Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng nếu giao hàng chậm"
    contract_text = (
        "HỢP ĐỒNG MUA BÁN HÀNG HÓA\n\nĐiều 1. Giao hàng\n"
        "Bên bán giao hàng cho Bên mua. "
        f"{anchor}.\n"
    )
    fake = FakeLLM(
        script={
            "eval.draft": [
                FakeLLM.json(
                    {
                        "contract_text": contract_text,
                        "labels": [
                            {
                                "id": "mb-01-l1",
                                "category": "illegal",
                                "group": "L1",
                                "also_accept_groups": [],
                                "anchor": anchor,
                                "checklist_topic": None,
                                "legal_basis": [{"law": "01/2026/TEST", "article": "1"}],
                                "rule_id": None,
                                "disadvantaged": [],
                                "severity": "critical",
                                "rationale": "Mức phạt trong nhãn giả dùng cho test.",
                                "origin": "seeded",
                            }
                        ],
                    }
                )
            ]
        }
    )

    code = draft_contract.main(
        [
            "mb-01",
            "--frame",
            str(frame),
            "--root",
            str(root),
            "--laws",
            str(LAWS_PIPELINE),
            "--rules",
            str(RULES_DIR),
            "--signed-date",
            "2026-09-15",
            "--run-role",
            "ben_mua",
        ],
        llm=fake,
    )

    assert code == 0
    text = (root / "contracts" / "mb-01" / "contract.txt").read_text(encoding="utf-8")
    assert text.splitlines()[0] == FIRST_LINE

    case = _get_case(root, "mb-01")
    assert case.manifest.labels
    assert all(label.status == "draft" for label in case.manifest.labels)

    assert len(fake.calls) == 1
    purpose, messages = fake.calls[0]
    assert purpose == "eval.draft"
    prompt_text = "\n".join(m.content or "" for m in messages)
    assert FAKE_LAW_TEXT in prompt_text

    # Script in issue của validate cho riêng hợp đồng vừa soạn.
    assert "mb-01" in capsys.readouterr().out


def test_review_sheet_warns_when_engine_misses_l1_then_apply_marks_reviewed(
    tmp_path: Path,
) -> None:
    root = _copy_fixture_dataset(tmp_path)
    case = _get_case(root, "tst-01")
    draft_labels = [
        label.model_copy(update={"status": "draft", "reviewed_by": None, "reviewed_on": None})
        for label in case.manifest.labels
    ]
    draft_manifest = case.manifest.model_copy(update={"labels": draft_labels})
    save_manifest(case.model_copy(update={"manifest": draft_manifest}))

    out_dir = tmp_path / "review"
    empty_engine = StubRulesEngine(rules=[])
    code = review_sheet.main(
        ["tst-01", "--root", str(root), "--laws", str(LAWS_PIPELINE), "--out-dir", str(out_dir)],
        engine=empty_engine,
    )
    assert code == 0

    sheet_path = out_dir / "tst-01.md"
    sheet = sheet_path.read_text(encoding="utf-8")
    assert "tst-01-l1" in sheet
    assert "Engine không bắt lỗi này" in sheet
    # Đoạn quanh anchor ±200 ký tự có mặt trong phiếu.
    assert "phải chịu phạt vi phạm 15% giá trị hợp đồng" in sheet

    marked = sheet.replace(
        "Quyết định: [ ] reviewed", "Quyết định: [x] reviewed", 1
    )
    sheet_path.write_text(marked, encoding="utf-8")

    code = review_sheet.main(
        ["--apply", str(sheet_path), "--reviewer", "Tuấn", "--root", str(root)]
    )
    assert code == 0

    reviewed_case = _get_case(root, "tst-01")
    label = reviewed_case.manifest.labels[0]
    assert label.id == "tst-01-l1"
    assert label.status == "reviewed"
    assert label.reviewed_by == "Tuấn"
    assert label.reviewed_on == date.today()


def _write_samples_yaml(samples_dir: Path) -> Path:
    samples_dir.mkdir(parents=True, exist_ok=True)
    path = samples_dir / "samples.yaml"
    data = {
        "samples": [
            {
                "id": "sales",
                "label": "Hợp đồng mua bán",
                "file": "samples/mua-ban-mau.txt",
                "mime": "text/plain",
                "default_role": "auto",
            }
        ]
    }
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def test_promote_sample_rejects_holdout_and_promotes_dev(tmp_path: Path, capsys) -> None:
    root = _copy_fixture_dataset(tmp_path)
    samples_dir = tmp_path / "samples"
    samples_yaml = _write_samples_yaml(samples_dir)

    holdout_code = promote_sample.main(
        [
            "tst-02",
            "--label",
            "Mẫu holdout không được lên samples",
            "--root",
            str(root),
            "--samples-dir",
            str(samples_dir),
        ]
    )
    assert holdout_code == 1
    assert "dev" in capsys.readouterr().err
    assert not (samples_dir / "tst-02.docx").exists()

    dev_code = promote_sample.main(
        [
            "tst-01",
            "--label",
            "Mẫu mua bán dùng cho test",
            "--root",
            str(root),
            "--samples-dir",
            str(samples_dir),
        ]
    )
    assert dev_code == 0

    data = yaml.safe_load(samples_yaml.read_text(encoding="utf-8"))
    entries = {entry["id"]: entry for entry in data["samples"]}
    assert "sales" in entries
    entry = entries["tst-01"]
    assert entry["label"] == "Mẫu mua bán dùng cho test"
    assert entry["file"].endswith("tst-01.docx")
    assert entry["mime"] == DOCX_MIME
    assert entry["default_role"] == "ben_mua"
    assert entry["eval_id_ref"] == "tst-01"

    # Schema SampleCatalog ở backend đọc được mục mới (bỏ qua eval_id_ref).
    assert SampleCatalog.load(samples_yaml).get("tst-01") is not None

    docx_path = samples_dir / "tst-01.docx"
    assert docx_path.exists()
    document = docx.Document(str(docx_path))
    paragraphs = document.paragraphs
    assert paragraphs[0].text == FIRST_LINE
    dieu_paragraphs = [p for p in paragraphs if p.text.startswith("Điều")]
    assert dieu_paragraphs
    assert dieu_paragraphs[0].runs[0].bold is True


def test_draft_coverage_second_run_leaves_file_unchanged(tmp_path: Path, capsys) -> None:
    out = tmp_path / "coverage.yaml"

    first_code = draft_coverage.main(["--out", str(out), "--rules", str(RULES_DIR)])
    assert first_code == 0
    first_bytes = out.read_bytes()
    capsys.readouterr()

    second_code = draft_coverage.main(["--out", str(out), "--rules", str(RULES_DIR)])
    assert second_code == 0
    assert out.read_bytes() == first_bytes
    assert "Không có chênh lệch" in capsys.readouterr().out

    coverage = Coverage.model_validate(yaml.safe_load(out.read_text(encoding="utf-8")))
    contract_ids = {item.contract_id for item in coverage.items}
    expected_ids = {
        f"{prefix}-0{number}"
        for prefix in ("mb", "dv", "tm", "ld", "tt", "vay")
        for number in (1, 2, 3)
    }
    assert contract_ids == expected_ids

    positives = [item for item in coverage.items if not item.near_miss]
    by_group = Counter(item.group for item in positives)
    for group in ("L2", "L3", "L4", "L5"):
        assert by_group[group] >= 2
    for group in ("B1", "B2", "B3", "B4", "B5"):
        assert by_group[group] >= 3

    by_rule_status = {(item.rule_id, item.status) for item in positives if item.rule_id}
    assert ("TM-301-PENALTY-CAP", "planned") in by_rule_status
    assert ("BLDS-468-INTEREST-CAP", "pending") in by_rule_status

    rule_positive_counts = Counter(item.rule_id for item in positives if item.rule_id)
    for rule_id in ("TM-301-PENALTY-CAP", "GEN-AMOUNT-WORDS-MISMATCH", "GEN-VAGUE-TERMS"):
        assert rule_positive_counts[rule_id] >= 2
