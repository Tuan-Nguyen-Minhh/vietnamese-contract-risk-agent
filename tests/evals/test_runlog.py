"""Test nạp events/trace eval run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.evals.runlog import load_run

FIXTURE_RUN = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "evals" / "runs" / "run-1"
)


def test_load_run_reads_findings_b5_retractions_metadata_stats_and_trace() -> None:
    log = load_run(FIXTURE_RUN, contract_id="tst-01", index=2)

    assert log.contract_id == "tst-01"
    assert log.index == 2
    assert log.status == "done"
    assert log.error_code is None

    all_ids = [finding.id for finding in log.findings_all]
    assert all_ids == ["f-keep", "f-retract", "f-downgrade-old", "f-downgrade-new"]
    assert [finding.id for finding in log.findings_pre_b5] == [
        "f-keep",
        "f-retract",
        "f-downgrade-old",
    ]
    assert [finding.id for finding in log.findings_final] == ["f-keep", "f-downgrade-new"]

    removed_old_ids = {"f-retract", "f-downgrade-old"}
    assert removed_old_ids.isdisjoint(finding.id for finding in log.findings_final)
    assert "f-downgrade-new" in all_ids
    assert "f-downgrade-new" not in [finding.id for finding in log.findings_pre_b5]

    assert log.retracted == {"f-retract": None, "f-downgrade-old": "f-downgrade-new"}

    assert len(log.parties) == 2
    assert log.parties[0].id == "party-a"
    assert log.parties[0].name == "Công ty Thử Nghiệm A"
    assert log.parties[1].role_code == "ben_mua"

    assert len(log.assumptions) == 1
    assert log.assumptions[0].field == "signed_date"
    assert log.assumptions[0].value == "2026-09-15"

    assert log.stats is not None
    assert log.stats.steps == 5
    assert log.stats.tool_calls == 4
    assert log.stats.llm_calls == 3
    assert log.stats.tokens_in == 100
    assert log.stats.tokens_out == 50
    assert log.stats.duration_ms == 1234
    assert log.stats.models == ["fake"]
    assert log.stats.incomplete is False

    assert len(log.guardrail) == 4
    checks = {(row.get("check"), row.get("action")) for row in log.guardrail}
    assert ("llm_l1", "retract") in checks
    assert ("quote", "retract") in checks
    assert ("legal_basis", "downgrade") in checks
    assert log.llm_l1_drops == ["c1"]
    assert log.bm25_only == 2  # retrieval_search + retrieval.search; không đếm hybrid.


def test_events_are_sorted_by_seq_and_b5_absent_uses_all_findings(tmp_path: Path) -> None:
    finding = _finding("f1")
    events = [
        _event("finding", 3, finding),
        _event("run_started", 1, {}),
        _event("finding", 2, _finding("f0")),
    ]
    _write_events(tmp_path, list(reversed(events)))

    log = load_run(tmp_path, contract_id="x", index=0)

    assert [finding.id for finding in log.findings_all] == ["f0", "f1"]
    assert [finding.id for finding in log.findings_pre_b5] == ["f0", "f1"]


def test_step_started_b5_in_middle_splits_pre_b5(tmp_path: Path) -> None:
    events = [
        _event("run_started", 1, {}),
        _event("finding", 2, _finding("old")),
        _event("step_started", 3, {"step": "B5", "title": "B5"}),
        _event("finding", 4, _finding("new")),
    ]
    _write_events(tmp_path, events)

    log = load_run(tmp_path, contract_id="x", index=0)

    assert [finding.id for finding in log.findings_pre_b5] == ["old"]


def test_last_metadata_wins_and_assumptions_keep_seq_order(tmp_path: Path) -> None:
    party1 = {"id": "a", "name": "A", "role_code": "ben_thue", "is_user": True}
    party2 = {"id": "b", "name": "B", "role_code": "ben_thue", "is_user": False}
    events = [
        _event("run_started", 1, {}),
        _event("metadata", 2, {"parties": [party1]}),
        _event("assumption", 3, _assumption("a1", "contract_type")),
        _event("metadata", 4, {"parties": [party2]}),
        _event("assumption", 5, _assumption("a2", "user_party")),
    ]
    _write_events(tmp_path, events)

    log = load_run(tmp_path, contract_id="x", index=0)

    assert [party.id for party in log.parties] == ["b"]
    assert [assumption.id for assumption in log.assumptions] == ["a1", "a2"]


def test_run_finished_incomplete(tmp_path: Path) -> None:
    stats = {
        "steps": 1,
        "tool_calls": 0,
        "llm_calls": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "duration_ms": 1,
        "models": [],
        "incomplete": True,
    }
    _write_events(
        tmp_path, [_event("run_started", 1, {}), _event("run_finished", 2, {"stats": stats})]
    )

    log = load_run(tmp_path, contract_id="x", index=0)

    assert log.status == "incomplete"
    assert log.stats is not None and log.stats.incomplete is True


def test_multiple_terminal_events_use_last_by_seq(tmp_path: Path) -> None:
    stats = {
        "steps": 1,
        "tool_calls": 0,
        "llm_calls": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "duration_ms": 1,
        "models": [],
        "incomplete": False,
    }
    events = [
        _event("run_started", 1, {}),
        _event("run_finished", 3, {"stats": stats}),
        _event("error", 4, {"code": "llm_unavailable", "message": "x", "retryable": True}),
        _event("run_started", 2, {}),
    ]
    _write_events(tmp_path, events)
    log = load_run(tmp_path, contract_id="x", index=0)
    assert log.status == "error"
    assert log.error_code == "llm_unavailable"

    events[-1] = _event("run_finished", 5, {"stats": {**stats, "incomplete": True}})
    # Đổi run_started seq2 thành run_finished cuối cùng, error seq4 không còn là terminal cuối.
    _write_events(tmp_path, events)
    log = load_run(tmp_path, contract_id="x", index=0)
    assert log.status == "incomplete"


def test_malformed_json_in_events_or_trace_is_clear_error(tmp_path: Path) -> None:
    (tmp_path / "events.jsonl").write_text('{"event":\n', encoding="utf-8")
    with pytest.raises(ValueError, match="JSON hỏng"):
        load_run(tmp_path, contract_id="x", index=0)

    _write_events(tmp_path, [_event("run_started", 1, {})])
    (tmp_path / "trace.jsonl").write_text('{"kind":\n', encoding="utf-8")
    with pytest.raises(ValueError, match="JSON hỏng"):
        load_run(tmp_path, contract_id="x", index=0)


def _event(name: str, seq: int, data: dict[str, Any]) -> dict[str, Any]:
    return {"event": name, "run_id": "test", "seq": seq, "data": data}


def _finding(finding_id: str) -> dict[str, Any]:
    return {
        "id": finding_id,
        "category": "illegal",
        "group": "L1",
        "severity": "critical",
        "title": finding_id,
        "clause_id": None,
        "location": "x",
        "quote": "x",
        "legal_basis": [{"law": "01/2026/TEST", "article": "1", "label": ""}],
        "disadvantaged_parties": [],
        "explanation": "x",
        "suggestion": "x",
        "confidence": "high",
        "source": "llm",
        "rule_id": None,
    }


def _assumption(assumption_id: str, field: str) -> dict[str, Any]:
    return {"id": assumption_id, "field": field, "value": "x", "text": "x"}


def _write_events(dir: Path, events: list[dict[str, Any]]) -> None:
    dir.mkdir(parents=True, exist_ok=True)
    with (dir / "events.jsonl").open("w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
