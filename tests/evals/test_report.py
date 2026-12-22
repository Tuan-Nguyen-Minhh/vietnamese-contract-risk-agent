"""Test báo cáo/baseline eval (plan eval Task 9 Step 1)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.evals.dataset import (
    ContractCase,
    Frame,
    Label,
    LegalRefLabel,
    Manifest,
    PartySpec,
    load_dataset,
)
from src.evals.judge import JudgeItem
from src.evals.metrics import Agg, GroupAgg, Summary, SummaryEntry
from src.evals.report import (
    build_summary,
    load_demo_ids,
    promote_baseline,
    render_summary_md,
    score_eval,
    write_report,
)

FIXTURE_DATASET = Path("tests/fixtures/evals/dataset")
QUOTE_SECRET = "Bên mua phải chịu phạt vi phạm 15% giá trị hợp đồng nếu giao hàng chậm"
FP_QUOTE = "Đoạn bị báo nhầm không có trong nhãn 98765"

HEADINGS = [
    "## 1. Cấu hình",
    "## 2. Chỉ số chính",
    "## 3. Bảng theo nhóm L1–L5, B1–B5",
    "## 4. Trước/sau B5",
    "## 5. Trích dẫn và guardrail",
    "## 6. Giám khảo",
    "## 7. Nhóm mẫu demo",
    "## 8. Vận hành",
    "## 9. Retrieval",
    "## 10. Nhãn không lần nào bắt được và finding báo nhầm",
]


def _agg(mean: float) -> Agg:
    return Agg(mean=mean, min=0.50, max=1.00)


def _hand_summary(**overrides: Any) -> Summary:
    data: dict[str, Any] = {
        "eval_id": "2026-12-09-abc123",
        "config": {
            "parts": {
                "git_sha": "abc1234",
                "prompt_versions": {"eval_judge": 1},
                "rules_hash": "ruleshash",
                "corpus_hash": "corpushash",
                "routes": {"eval.judge": ["paid/model_b"]},
                "contracts": ["tst-01"],
                "repeats": 3,
            },
            "quick": False,
            "note": QUOTE_SECRET,
        },
        "contracts": ["tst-01"],
        "per_group": {
            "L1": GroupAgg(n_labels=4, recall=_agg(0.75), precision=_agg(0.80)),
            "B1": GroupAgg(n_labels=2, recall=_agg(0.50), precision=_agg(1.00)),
        },
        "illegal_precision": _agg(0.75),
        "recall_by_category": {"illegal": _agg(0.75), "unfavorable": _agg(0.50)},
        "precision_by_category": {"illegal": _agg(0.75), "unfavorable": _agg(1.00)},
        "macro_recall": _agg(0.62),
        "clean_fp_per_contract": {"tst-02": _agg(0.0)},
        "negatives_hit_rate": _agg(0.0),
        "group_mismatch_rate": _agg(0.0),
        "recall_by_source": {"rule": _agg(0.75), "checklist": _agg(0.0), "llm": _agg(0.0)},
        "recall_by_contract_type": {"mua_ban_hang_hoa": _agg(0.62)},
        "stability": {"all": 3, "some": 1, "none": 1},
        "pre_b5": {"recall": _agg(0.75)},
        "post_b5": {"recall": _agg(0.75)},
        "retract": {"correct": 1, "wrong": 0, "downgrade_correct": 0, "downgrade_total": 0},
        "citations": {"quote_retract_rate": _agg(0.0), "basis_fail_rate": _agg(0.0)},
        "assumptions": {"expected_hit": 1, "unexpected": 0},
        "ops": {
            "duration_ms": _agg(100.0),
            "llm_calls": _agg(3.0),
            "tokens_in": _agg(100.0),
            "tokens_out": _agg(50.0),
            "incomplete_rate": _agg(0.0),
            "error_rate": _agg(0.0),
            "bm25_only": _agg(0.0),
        },
        "demo_samples": {"tst-01": _agg(0.75)},
        "judge": {
            "explanation_mean": 2.0,
            "suggestion_mean": 3.0,
            "distribution_by_category": {},
            "distribution_by_source": {},
            "score_one_pairs": [],
            "cost_usd": 0.5,
            "calibration": "chưa hiệu chỉnh",
        },
        "retrieval": None,
        "unmatched_labels": [SummaryEntry(id="tst-01-l9", contract_id="tst-01", location="Điều 2")],
        "false_positives": [
            {"id": "fp-1", "contract_id": "tst-01", "location": "Điều 3", "quote": FP_QUOTE}
        ],
    }
    data.update(overrides)
    return Summary.model_validate(data)


def test_render_summary_md_ten_headings_order_format_n_and_no_quote() -> None:
    md = render_summary_md(_hand_summary(), None)

    positions = [md.index(heading) for heading in HEADINGS]
    assert positions == sorted(positions)
    assert "0.75 (0.50–1.00)" in md
    assert "n=4" in md
    assert QUOTE_SECRET not in md
    assert FP_QUOTE not in md
    section10 = md[md.index(HEADINGS[9]) :]
    assert "tst-01-l9" in section10
    assert "fp-1" in section10
    assert "Điều 2" in section10


def test_render_summary_md_baseline_delta() -> None:
    baseline = _hand_summary(illegal_precision=_agg(0.70), eval_id="2026-12-01-base00")
    md = render_summary_md(_hand_summary(), baseline)
    assert "+0.05" in md


def test_render_judge_chua_hieu_chinh_when_no_calibration() -> None:
    md_none = render_summary_md(_hand_summary(judge=None), None)
    assert "chưa hiệu chỉnh" in md_none

    judge_no_cal = {"explanation_mean": 2.0, "suggestion_mean": 2.0, "cost_usd": 0.0}
    md = render_summary_md(_hand_summary(judge=judge_no_cal), None)
    assert "chưa hiệu chỉnh" in md


def _write_run(results: Path, eval_id: str, config: dict[str, Any]) -> Path:
    run_root = results / "runs" / eval_id
    run_root.mkdir(parents=True, exist_ok=True)
    (run_root / "config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return run_root


def test_promote_baseline_quick_raises(tmp_path: Path) -> None:
    results = tmp_path / "results"
    cases = load_dataset(FIXTURE_DATASET)
    _write_run(
        results,
        "eval-quick",
        {
            "parts": {
                "contracts": [case.manifest.id for case in cases],
                "repeats": 3,
            },
            "quick": True,
        },
    )
    (results / "eval-quick.json").write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="quick"):
        promote_baseline("eval-quick", results, cases)


def test_promote_baseline_all_nonquick_copies_and_subset_raises(tmp_path: Path) -> None:
    results = tmp_path / "results"
    cases = load_dataset(FIXTURE_DATASET)
    all_ids = [case.manifest.id for case in cases]
    _write_run(results, "eval-all", {"parts": {"contracts": all_ids, "repeats": 3}, "quick": False})
    (results / "eval-all.json").write_text('{"eval_id": "eval-all"}\n', encoding="utf-8")

    promote_baseline("eval-all", results, cases)
    assert json.loads((results / "baseline.json").read_text(encoding="utf-8")) == {
        "eval_id": "eval-all"
    }

    _write_run(
        results, "eval-sub", {"parts": {"contracts": all_ids[:1], "repeats": 3}, "quick": False}
    )
    (results / "eval-sub.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        promote_baseline("eval-sub", results, cases)


def _case() -> ContractCase:
    label = Label.model_validate(
        {
            "id": "tst-x-l1",
            "category": "illegal",
            "group": "L1",
            "anchor": "Điều khoản kiểm tra",
            "legal_basis": [LegalRefLabel(law="01/2026/TEST", article="1").model_dump()],
            "severity": "critical",
            "rationale": "Kiểm thử.",
            "status": "reviewed",
        }
    )
    return ContractCase(
        manifest=Manifest(
            id="tst-x",
            split="dev",
            kind="seeded",
            contract_type="mua_ban_hang_hoa",
            run_role="ben_mua",
            signed_date=None,
            upload_date=date(2026, 10, 1),
            frame=Frame(kind="llm_frame", ref="Khung kiểm thử"),
            parties=[
                PartySpec(key="A", role_code="ben_ban"),
                PartySpec(key="B", role_code="ben_mua"),
            ],
            labels=[label],
        ),
        dir=Path("."),
        text="Điều khoản kiểm tra.",
        input_path=Path("contract.txt"),
    )


def _finding(finding_id: str, *, quote: str, clause_id: str | None) -> dict[str, Any]:
    return {
        "id": finding_id,
        "category": "illegal",
        "group": "L1",
        "severity": "critical",
        "title": finding_id,
        "clause_id": clause_id,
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
    return {"event": name, "run_id": "eval-test-tst-x-0", "seq": seq, "data": data}


def test_score_build_write_report_with_judge_retrieval_and_section10(tmp_path: Path) -> None:
    results = tmp_path / "results"
    eval_id = "eval-test"
    run_root = _write_run(
        results,
        eval_id,
        {
            "parts": {
                "git_sha": "abc1234",
                "prompt_versions": {"eval_judge": 1},
                "rules_hash": "ruleshash",
                "corpus_hash": "corpushash",
                "routes": {"eval.judge": ["paid/model_b"]},
                "contracts": ["tst-x"],
                "repeats": 1,
            },
            "quick": True,
        },
    )
    run_dir = run_root / "tst-x" / "0"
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
                    {"id": "party-a", "name": "A", "role_code": "ben_ban", "is_user": False},
                    {"id": "party-b", "name": "B", "role_code": "ben_mua", "is_user": True},
                ],
                "user_party": "ben_mua",
                "user_party_guessed": False,
            },
        ),
        _event("finding", 3, _finding("f-ok", quote="Điều khoản kiểm tra", clause_id="c1")),
        _event("finding", 4, _finding("f-fp", quote=FP_QUOTE, clause_id="c99")),
        _event(
            "run_finished",
            5,
            {
                "stats": {
                    "steps": 5,
                    "tool_calls": 1,
                    "llm_calls": 1,
                    "tokens_in": 10,
                    "tokens_out": 5,
                    "duration_ms": 100,
                    "models": ["fake/model"],
                    "incomplete": False,
                }
            },
        ),
    ]
    (run_dir / "events.jsonl").write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )
    judge_items = [
        JudgeItem(
            eval_id=eval_id,
            contract_id="tst-x",
            run_index=0,
            label_id="tst-x-l1",
            finding_id="f-ok",
            status="ok",
            explanation_score=1,
            suggestion_score=3,
            reason="Lý do kiểm thử.",
            provider="paid",
            model="model_b",
            cost_usd=0.5,
        )
    ]
    (run_root / "judge.json").write_text(
        json.dumps([item.model_dump(mode="json") for item in judge_items], ensure_ascii=False),
        encoding="utf-8",
    )
    (results / "retrieval-2026-12-09.json").write_text(
        json.dumps(
            {
                "date": "2026-12-09",
                "results": {
                    "hybrid|syllable_bigram": {
                        "recall@5": 0.9,
                        "recall@10": 1.0,
                        "mrr": 0.8,
                        "n": 10,
                    },
                    "bm25|syllable_bigram": "unavailable",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    case = _case()
    scores = score_eval(eval_id, results_root=results, cases=[case])
    assert len(scores) == 1
    assert scores[0].match.pairs[0].label_id == "tst-x-l1"
    assert scores[0].match.false_positives == ["f-fp"]
    assert (run_dir / "score.json").exists()

    summary = build_summary(eval_id, results_root=results, cases=[case], demo_ids={"tst-x"})
    assert summary.judge is not None
    assert summary.judge["explanation_mean"] == 1.0
    assert summary.judge["suggestion_mean"] == 3.0
    assert summary.judge["calibration"] == "chưa hiệu chỉnh"
    assert summary.judge["distribution_by_category"]["illegal"]["explanation"]["1"] == 1
    assert summary.judge["distribution_by_source"]["llm"]["suggestion"]["3"] == 1
    assert summary.retrieval is not None
    assert summary.retrieval["modes"]["hybrid"]["syllable_bigram"]["recall@5"] == 0.9
    assert [entry.id for entry in summary.false_positives] == ["f-fp"]
    assert summary.unmatched_labels == []

    json_path, md_path = write_report(
        eval_id, results_root=results, cases=[case], demo_ids={"tst-x"}
    )
    assert json_path == results / f"{eval_id}.json"
    assert md_path == results / f"{eval_id}.md"
    loaded = Summary.model_validate(json.loads(json_path.read_text(encoding="utf-8")))
    assert loaded.eval_id == eval_id
    md = md_path.read_text(encoding="utf-8")
    assert "chưa hiệu chỉnh" in md
    assert "0.90" in md
    assert FP_QUOTE not in md
    assert "f-fp" in md

    # File hiệu chỉnh khớp model + version prompt của giám khảo thì được gắn thay chuỗi.
    (results / "calibration-model-b-v1.json").write_text(
        json.dumps(
            {
                "model": "model_b",
                "prompt_version": 1,
                "n": 30,
                "exact_explanation": 0.75,
                "exact_suggestion": 0.8,
                "kappa_explanation": 0.5,
                "kappa_suggestion": 0.6,
                "run_on": "2026-12-09",
            }
        ),
        encoding="utf-8",
    )
    summary2 = build_summary(eval_id, results_root=results, cases=[case], demo_ids=set())
    assert summary2.judge is not None
    assert summary2.judge["calibration"]["exact_explanation"] == 0.75


def test_load_demo_ids_samples_without_eval_id_ref_is_empty(tmp_path: Path) -> None:
    samples = tmp_path / "samples.yaml"
    samples.write_text(
        yaml.safe_dump(
            {
                "samples": [
                    {"id": "sales", "file": "sales.txt"},
                    {"id": "demo", "eval_id_ref": "tst-01"},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert load_demo_ids(samples) == {"tst-01"}
    assert load_demo_ids(tmp_path / "missing.yaml") == set()


def test_cli_score_and_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil as _shutil

    import src.evals.cli as cli_module
    from src.evals.cli import main

    # Hermetic: không nạp .env cục bộ vào tiến trình test (giữ DATABASE_URL ngoài môi trường).
    monkeypatch.setattr(cli_module, "load_dotenv", lambda: None)

    dataset_root = tmp_path / "dataset"
    _shutil.copytree(FIXTURE_DATASET, dataset_root)
    results = tmp_path / "results"
    run_dir = results / "runs" / "eval-cli" / "tst-01" / "0"
    run_dir.mkdir(parents=True)
    events = [_event("run_started", 1, {}), _event("run_finished", 2, {})]
    (run_dir / "events.jsonl").write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )

    assert (
        main(
            [
                "score",
                "eval-cli",
                "--root",
                str(dataset_root),
                "--results-root",
                str(results),
            ]
        )
        == 0
    )
    assert (run_dir / "score.json").exists()
    capsys.readouterr()

    assert (
        main(
            [
                "report",
                "eval-cli",
                "--root",
                str(dataset_root),
                "--results-root",
                str(results),
                "--no-langfuse",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert str(results / "eval-cli.json") in out
    assert str(results / "eval-cli.md") in out
    assert (results / "eval-cli.json").exists()
    assert (results / "eval-cli.md").exists()


def test_judge_skip_reason_without_judge_provider_or_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import argparse

    from src.evals.cli import _judge_skip_reason
    from src.llm.config import load_llm_config

    fake_path = tmp_path / "fake.yaml"
    fake_path.write_text(yaml.safe_dump({"b1.metadata": [{"json": {"x": 1}}]}), encoding="utf-8")
    reason = _judge_skip_reason(
        argparse.Namespace(fake_llm=str(fake_path)), Path("config/llm.example.yaml")
    )
    assert reason is not None and "eval.judge" in reason

    fake_path.write_text(
        yaml.safe_dump(
            {
                "eval.judge": [
                    {
                        "json": {
                            "explanation_score": 3,
                            "suggestion_score": 3,
                            "reason": "Đạt.",
                        }
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert (
        _judge_skip_reason(
            argparse.Namespace(fake_llm=str(fake_path)), Path("config/llm.example.yaml")
        )
        is None
    )

    cfg = load_llm_config(Path("config/llm.example.yaml"))
    for provider in cfg.providers:
        monkeypatch.delenv(provider.api_key_env, raising=False)
    reason_real = _judge_skip_reason(
        argparse.Namespace(fake_llm=None), Path("config/llm.example.yaml")
    )
    assert reason_real is not None and "khóa" in reason_real


def test_cli_run_chains_score_report_and_skips_judge_with_fake_llm(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil as _shutil

    import src.evals.cli as cli_module
    from src.evals.cli import main

    monkeypatch.setattr(cli_module, "load_dotenv", lambda: None)

    dataset_root = tmp_path / "dataset"
    _shutil.copytree(FIXTURE_DATASET, dataset_root)
    results = tmp_path / "results"
    fake_path = tmp_path / "fake.yaml"
    fake_path.write_text(
        yaml.safe_dump(
            {
                "b1.metadata": [
                    {
                        "json": {
                            "contract_type": "mua_ban_hang_hoa",
                            "title": "Hợp đồng mua bán",
                            "parties": [
                                {"id": "p1", "name": "Công ty A", "role_code": "ben_ban"},
                                {"id": "p2", "name": "Công ty B", "role_code": "ben_mua"},
                            ],
                            "signed_date": "2026-03-15",
                            "value": "1 tỷ VND",
                            "uncertain": [],
                            "clause_topics": {"c1": ["phat_vi_pham"]},
                        }
                    }
                ],
                "b2.plan": [
                    {
                        "json": {
                            "items": [
                                {
                                    "clause_ids": ["c1"],
                                    "checks": ["illegal", "unfavorable"],
                                    "reason": "điều khoản cần kiểm",
                                }
                            ]
                        }
                    }
                ],
                "b3.loop": [{"json": {"findings": []}}],
                "b4.loop": [{"json": {"findings": []}}],
            }
        ),
        encoding="utf-8",
    )

    code = main(
        [
            "run",
            "--root",
            str(dataset_root),
            "--results-root",
            str(results),
            "--split",
            "all",
            "--contracts",
            "tst-01",
            "--repeats",
            "1",
            "--fake-llm",
            str(fake_path),
            "--llm-config",
            "config/llm.example.yaml",
            "--rules",
            "tests/fixtures/rules/fake_rules.yaml",
            "--checklists",
            "tests/fixtures/checklists/fake_checklists.yaml",
            "--no-langfuse",
        ]
    )

    captured = capsys.readouterr()
    assert code == 0
    eval_id = captured.out.splitlines()[0].strip()
    assert (results / "runs" / eval_id / "tst-01" / "0" / "score.json").exists()
    assert (results / f"{eval_id}.json").exists()
    assert (results / f"{eval_id}.md").exists()
    assert "Bỏ qua judge" in captured.err
    assert "eval.judge" in captured.err


def test_build_summary_filters_cases_to_configured_contracts(tmp_path: Path) -> None:
    """Đợt chạy `--split dev` không được bị pha loãng bởi hợp đồng holdout không chạy."""
    results = tmp_path / "results"
    base = _case()
    dev_case = base.model_copy(
        update={"manifest": base.manifest.model_copy(update={"id": "tst-dev"})}
    )
    holdout_case = base.model_copy(
        update={
            "manifest": base.manifest.model_copy(
                update={"id": "tst-holdout", "split": "holdout"}
            )
        }
    )
    eval_id = "eval-dev-only"
    run_root = _write_run(
        results,
        eval_id,
        {
            "parts": {
                "git_sha": "abc1234",
                "prompt_versions": {"eval_judge": 1},
                "rules_hash": "ruleshash",
                "corpus_hash": "corpushash",
                "routes": {},
                "contracts": ["tst-dev"],
                "repeats": 1,
            },
            "quick": True,
        },
    )
    run_dir = run_root / "tst-dev" / "0"
    run_dir.mkdir(parents=True)
    events = [
        _event("run_started", 1, {}),
        _event("finding", 2, _finding("f-ok", quote="Điều khoản kiểm tra", clause_id="c1")),
        _event(
            "run_finished",
            3,
            {
                "stats": {
                    "steps": 5,
                    "tool_calls": 1,
                    "llm_calls": 1,
                    "tokens_in": 10,
                    "tokens_out": 5,
                    "duration_ms": 100,
                    "models": ["fake/model"],
                    "incomplete": False,
                }
            },
        ),
    ]
    (run_dir / "events.jsonl").write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )
    (run_dir / "trace.jsonl").write_text("", encoding="utf-8")

    summary = build_summary(
        eval_id, results_root=results, cases=[dev_case, holdout_case], demo_ids=set()
    )
    assert summary.contracts == ["tst-dev"]
    assert all(entry.contract_id == "tst-dev" for entry in summary.unmatched_labels)
