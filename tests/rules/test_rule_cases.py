"""Chạy mọi `tests:` trong YAML của quy tắc (plan quy tắc Task 6): repo `rules/` và fixture."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.codes import load_codes
from src.rules_engine.engine import YamlRulesEngine, run_case
from src.rules_engine.models import Rule, RuleCase

ROOT = Path(__file__).resolve().parents[2]
RULES_DIRS = {
    "repo": ROOT / "rules",
    "sample": ROOT / "tests" / "fixtures" / "rules_engine" / "sample_rules",
}
CODES = load_codes()


def _engine(dirname: str) -> YamlRulesEngine:
    return YamlRulesEngine.load(RULES_DIRS[dirname], CODES)


def _params() -> list[object]:
    out: list[object] = []
    for name in RULES_DIRS:
        for rule in _engine(name).rules:
            for i in range(len(rule.tests)):
                out.append(pytest.param(name, rule.id, i, id=f"{rule.id}[{i}]"))
    return out


_PARAMS = _params()
_ENGINES: dict[str, YamlRulesEngine] = {}


def _cached(name: str) -> YamlRulesEngine:
    if name not in _ENGINES:
        _ENGINES[name] = _engine(name)
    return _ENGINES[name]


@pytest.mark.skipif(not _PARAMS, reason="chưa có quy tắc nào để chạy")
@pytest.mark.parametrize(("dirname", "rule_id", "index"), _PARAMS)
def test_rule_case(dirname: str, rule_id: str, index: int) -> None:
    engine = _cached(dirname)
    rule: Rule = next(r for r in engine.rules if r.id == rule_id)
    case: RuleCase = rule.tests[index]
    hits = run_case(engine, rule, case)
    assert bool(hits) == case.expect.hit, f"{rule_id} case {index}: hits={len(hits)}"
    if case.expect.hit:
        hit = hits[0]
        if case.expect.measured is not None:
            for key, expected in case.expect.measured.items():
                assert hit.measured.get(key) == expected
        if case.expect.confidence is not None:
            assert hit.confidence == case.expect.confidence
