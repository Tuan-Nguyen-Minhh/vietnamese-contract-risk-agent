"""Test phân loại báo nhầm (plan eval Task 9 Step 1; fixture dataset bản sao tmp)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.evals.dataset import Label, LegalRefLabel, load_dataset, save_manifest
from src.evals.triage import apply_triage, write_triage

FIXTURE_DATASET = Path("tests/fixtures/evals/dataset")
FP_QUOTE = "Đoạn bị báo nhầm cần phân loại 12345"
FRAME_QUOTE = "Đoạn khung đã có nhãn frame 67890"


def _finding(finding_id: str, *, quote: str, group: str = "L1") -> dict[str, Any]:
    return {
        "id": finding_id,
        "category": "illegal",
        "group": group,
        "severity": "critical",
        "title": f"Tiêu đề {finding_id}",
        "clause_id": "c99",
        "location": "Điều 9",
        "quote": quote,
        "legal_basis": [{"law": "01/2026/TEST", "article": "1", "label": ""}],
        "disadvantaged_parties": [],
        "explanation": "Kiểm thử.",
        "suggestion": "Kiểm thử.",
        "confidence": "high",
        "source": "llm",
        "rule_id": None,
    }


def _event(name: str, seq: int, data: dict[str, Any]) -> dict[str, Any]:
    return {"event": name, "run_id": "eval-triage-tst-01-0", "seq": seq, "data": data}


def _setup(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """Trả `(dataset_root, results_root, out_dir, triage_path sau write_triage)`."""
    dataset_root = tmp_path / "dataset"
    shutil.copytree(FIXTURE_DATASET, dataset_root)
    results_root = tmp_path / "results"
    out_dir = tmp_path / "triage"

    cases = load_dataset(dataset_root)
    case = next(item for item in cases if item.manifest.id == "tst-01")
    frame_label = Label.model_validate(
        {
            "id": "tst-01-frame-1",
            "category": "illegal",
            "group": "L2",
            "anchor": FRAME_QUOTE,
            "legal_basis": [LegalRefLabel(law="01/2026/TEST", article="1").model_dump()],
            "severity": "critical",
            "rationale": "Nhãn khung đã phân loại.",
            "origin": "frame",
            "status": "draft",
        }
    )
    case.manifest.labels.append(frame_label)
    save_manifest(case)

    for index, findings in enumerate(
        [
            [
                _finding("fp-a-0", quote=FP_QUOTE),
                _finding("fp-frame-0", quote=FRAME_QUOTE, group="L2"),
            ],
            [_finding("fp-a-1", quote=FP_QUOTE)],
        ]
    ):
        run_dir = results_root / "runs" / "eval-triage" / "tst-01" / str(index)
        run_dir.mkdir(parents=True)
        events = [
            _event("run_started", 1, {}),
            _event(
                "metadata",
                2,
                {
                    "contract_type": "mua_ban_hang_hoa",
                    "contract_type_label": "Mua bán hàng hóa",
                    "title": "Kiểm thử",
                    "signed_date": "2026-09-15",
                    "value": None,
                    "parties": [
                        {
                            "id": "party-a",
                            "name": "Công ty TNHH Thử Nghiệm A",
                            "role_code": "ben_ban",
                            "is_user": False,
                        },
                        {
                            "id": "party-b",
                            "name": "Công ty TNHH Thử Nghiệm B",
                            "role_code": "ben_mua",
                            "is_user": True,
                        },
                    ],
                    "user_party": "ben_mua",
                    "user_party_guessed": False,
                },
            ),
        ]
        events.extend(
            _event("finding", 3 + offset, finding) for offset, finding in enumerate(findings)
        )
        events.append(_event("run_finished", 3 + len(findings), {}))
        (run_dir / "events.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )

    path = write_triage("eval-triage", results_root=results_root, cases=[case], out_dir=out_dir)
    return dataset_root, results_root, out_dir, path


def _mark(path: Path, decision: str) -> None:
    text = path.read_text(encoding="utf-8")
    old = f"[ ] {decision}"
    assert old in text
    path.write_text(text.replace(old, f"[x] {decision}", 1), encoding="utf-8")


def test_write_triage_groups_runs_and_excludes_frame(tmp_path: Path) -> None:
    _dataset, _results, _out, path = _setup(tmp_path)

    text = path.read_text(encoding="utf-8")
    assert path.name == "eval-triage.md"
    assert FP_QUOTE in text
    assert FRAME_QUOTE not in text
    assert "contract_id: tst-01" in text
    assert "location: Điều 9" in text
    assert "category: illegal" in text
    assert "group: L1" in text
    assert "2/2 lượt" in text
    assert "Quyết định: [ ] label  [ ] acceptable  [ ] false_positive" in text


def test_apply_acceptable_then_write_triage_again_excludes(tmp_path: Path) -> None:
    dataset_root, results_root, out_dir, path = _setup(tmp_path)
    _mark(path, "acceptable")

    apply_triage(path, load_dataset(dataset_root))

    reloaded = load_dataset(dataset_root)
    case = next(item for item in reloaded if item.manifest.id == "tst-01")
    assert [(item.anchor, item.category, item.group) for item in case.manifest.acceptable] == [
        (FP_QUOTE, "illegal", "L1")
    ]

    again = write_triage(
        "eval-triage", results_root=results_root, cases=reloaded[:1], out_dir=out_dir
    )
    assert FP_QUOTE not in again.read_text(encoding="utf-8")


def test_apply_label_adds_frame_draft_label(tmp_path: Path) -> None:
    dataset_root, _results, _out, path = _setup(tmp_path)
    _mark(path, "label")

    apply_triage(path, load_dataset(dataset_root))

    case = next(item for item in load_dataset(dataset_root) if item.manifest.id == "tst-01")
    frame_labels = [label for label in case.manifest.labels if label.origin == "frame"]
    assert any(label.anchor == FP_QUOTE and label.status == "draft" for label in frame_labels)


def test_apply_false_positive_writes_triaged_fp_and_excludes_next_time(tmp_path: Path) -> None:
    dataset_root, results_root, out_dir, path = _setup(tmp_path)
    _mark(path, "false_positive")

    apply_triage(path, load_dataset(dataset_root))

    fp_file = dataset_root / "contracts" / "tst-01" / "triaged_fp.yaml"
    assert fp_file.exists()
    data = yaml.safe_load(fp_file.read_text(encoding="utf-8"))
    assert data and any(FP_QUOTE in str(item.get("quote", "")) for item in data)

    again = write_triage(
        "eval-triage",
        results_root=results_root,
        cases=load_dataset(dataset_root)[:1],
        out_dir=out_dir,
    )
    assert FP_QUOTE not in again.read_text(encoding="utf-8")


def test_apply_without_decision_changes_nothing(tmp_path: Path) -> None:
    dataset_root, _results, _out, path = _setup(tmp_path)
    before = (dataset_root / "contracts" / "tst-01" / "manifest.yaml").read_text(encoding="utf-8")

    apply_triage(path, load_dataset(dataset_root))

    after = (dataset_root / "contracts" / "tst-01" / "manifest.yaml").read_text(encoding="utf-8")
    assert after == before

    _mark(path, "acceptable")
    with pytest.raises(ValueError):
        apply_triage(path, [])


def test_cli_triage_generate_and_apply(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from src.evals.cli import main

    dataset_root, results_root, out_dir, path = _setup(tmp_path)
    capsys.readouterr()

    assert (
        main(
            [
                "triage",
                "eval-triage",
                "--root",
                str(dataset_root),
                "--results-root",
                str(results_root),
                "--out-dir",
                str(out_dir),
            ]
        )
        == 0
    )
    assert str(path) in capsys.readouterr().out

    _mark(path, "acceptable")
    assert main(["triage", "--apply", str(path), "--root", str(dataset_root)]) == 0
    case = next(item for item in load_dataset(dataset_root) if item.manifest.id == "tst-01")
    assert case.manifest.acceptable and case.manifest.acceptable[0].anchor == FP_QUOTE
