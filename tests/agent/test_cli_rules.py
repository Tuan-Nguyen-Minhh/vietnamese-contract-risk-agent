"""CLI chọn engine theo đường dẫn: thư mục thì YAML, file thì bản giả (plan quy tắc Task 9)."""

from __future__ import annotations

from pathlib import Path

from src.agent.cli import DEFAULT_CHECKLISTS, DEFAULT_RULES, build_checklists, build_rules_engine
from src.domain.codes import load_codes
from src.rules_engine.checklists import StubChecklists, YamlChecklists
from src.rules_engine.engine import StubRulesEngine, YamlRulesEngine

ROOT = Path(__file__).resolve().parents[2]


def test_directory_selects_yaml_engine_and_checklists() -> None:
    codes = load_codes()
    engine = build_rules_engine(ROOT / "rules", codes)
    assert isinstance(engine, YamlRulesEngine)
    assert "TM-301-PENALTY-CAP" in {r.id for r in engine.rules}
    assert isinstance(build_checklists(ROOT / "checklists", codes), YamlChecklists)


def test_file_selects_stub_path() -> None:
    codes = load_codes()
    assert isinstance(build_rules_engine(ROOT / DEFAULT_RULES, codes), StubRulesEngine)
    assert isinstance(build_checklists(ROOT / DEFAULT_CHECKLISTS, codes), StubChecklists)
