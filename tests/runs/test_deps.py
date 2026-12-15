"""`load_assets`: thư mục YAML → engine thật, file giả → stub; giữ nguyên lỗi path thiếu."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.api.settings import Settings
from src.rules_engine.checklists import StubChecklists, YamlChecklists
from src.rules_engine.engine import StubRulesEngine, YamlRulesEngine
from src.runs import deps

FAKE_RULES = Path("tests/fixtures/rules/fake_rules.yaml")
FAKE_CHECKLISTS = Path("tests/fixtures/checklists/fake_checklists.yaml")
YAML_RULES = Path("tests/fixtures/rules_engine/sample_rules")
YAML_CHECKLISTS = Path("tests/fixtures/rules_engine/checklists")


@pytest.fixture(autouse=True)
def _clear_assets_cache() -> Iterator[None]:
    deps._load_assets.cache_clear()
    yield
    deps._load_assets.cache_clear()


def _settings(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        ip_hash_secret="test-secret",
        **overrides,
    )


def test_yaml_rules_dir_loads_yaml_engine() -> None:
    assets = deps.load_assets(
        _settings(rules_path=YAML_RULES, checklists_path=FAKE_CHECKLISTS)
    )
    assert isinstance(assets.rules, YamlRulesEngine)
    assert {rule.id for rule in assets.rules.rules} == {
        "TM-301-PENALTY-CAP",
        "TEST-PROBATION-WAGE-RATIO",
    }
    assert isinstance(assets.checklists, StubChecklists)


def test_stub_file_paths_load_stub_engines() -> None:
    assets = deps.load_assets(
        _settings(rules_path=FAKE_RULES, checklists_path=FAKE_CHECKLISTS)
    )
    assert isinstance(assets.rules, StubRulesEngine)
    assert isinstance(assets.checklists, StubChecklists)


def test_yaml_checklists_dir_loads_yaml_checklists() -> None:
    assets = deps.load_assets(
        _settings(rules_path=FAKE_RULES, checklists_path=YAML_CHECKLISTS)
    )
    assert isinstance(assets.rules, StubRulesEngine)
    assert isinstance(assets.checklists, YamlChecklists)


def test_missing_path_still_raises() -> None:
    missing = Path("tests/fixtures/rules/does_not_exist.yaml")
    with pytest.raises(FileNotFoundError):
        deps.load_assets(_settings(rules_path=missing, checklists_path=FAKE_CHECKLISTS))
