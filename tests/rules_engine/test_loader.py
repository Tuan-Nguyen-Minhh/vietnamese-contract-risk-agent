"""Test nạp quy tắc YAML (plan quy tắc Task 1)."""

import copy
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.domain.codes import Codes, load_codes
from src.rules_engine.loader import RuleLoadError, load_rules
from src.rules_engine.models import Fact, FactPrep, FactSet

VALID = Path(__file__).resolve().parents[1] / "fixtures" / "rules_engine" / "valid"


@pytest.fixture(scope="module")
def codes() -> Codes:
    return load_codes()


def _base(category: str) -> dict[str, Any]:
    name = "TM-301-PENALTY-CAP" if category == "illegal" else "GEN-VAGUE-TERMS"
    with (VALID / category / f"{name}.yaml").open(encoding="utf-8") as f:
        data: dict[str, Any] = yaml.safe_load(f)
    return data


def _write(root: Path, folder: str, filename: str, data: dict[str, Any]) -> Path:
    path = root / folder / f"{filename}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    return root


def _messages(errors: list[str]) -> list[str]:
    """Bỏ phần đường dẫn file (tmp_path chứa tên test) để chỉ kiểm nội dung lỗi."""
    return [e.split(".yaml: ", 1)[1] for e in errors]


def _set(**changes: Any) -> Any:
    def mutate(d: dict[str, Any]) -> None:
        d.update(changes)

    return mutate


def _facts_phrase_missing(d: dict[str, Any]) -> None:
    d["facts"] = {"x": {"kind": "phrase"}}
    d["condition"] = "x.matched != None"


def _amount_pair_fallback(d: dict[str, Any]) -> None:
    d["facts"] = {"x": {"kind": "amount_pair", "llm_fallback": True}}
    d["condition"] = "x.digits != x.words"


def _tests_only_positive(d: dict[str, Any]) -> None:
    d["tests"] = [t for t in d["tests"] if t["expect"]["hit"]]


def _topic_unknown(d: dict[str, Any]) -> None:
    d["topics"] = ["chu_de_la"]


CASES: list[tuple[str, str, Any, str]] = [
    ("illegal", "group-B1", _set(group="B1"), "group"),
    ("unfavorable", "group-B2", _set(group="B2"), "group"),
    ("illegal", "basis-default", _set(basis_kind="default"), "basis_kind"),
    ("illegal", "basis-empty", _set(legal_basis=[]), "legal_basis"),
    ("unfavorable", "basis-mandatory", _set(basis_kind="mandatory"), "basis_kind"),
    ("illegal", "severity-medium", _set(severity="medium"), "severity"),
    ("illegal", "anchor", _set(anchor="khong_co"), "anchor"),
    ("illegal", "facts-empty", _set(facts={}), "facts"),
    ("illegal", "tests-positive-only", _tests_only_positive, "tests"),
    ("unfavorable", "phrase-no-phrases", _facts_phrase_missing, "phrases"),
    ("unfavorable", "pair-fallback", _amount_pair_fallback, "llm_fallback"),
    ("illegal", "contract-type", _set(contract_types=["xay_dung_xyz"]), "contract_types"),
    ("illegal", "topic", _topic_unknown, "topics"),
]


@pytest.mark.parametrize(("category", "name", "mutate", "field"), CASES, ids=[c[1] for c in CASES])
def test_invalid_rule_raises(
    tmp_path: Path, codes: Codes, category: str, name: str, mutate: Any, field: str
) -> None:
    data = copy.deepcopy(_base(category))
    mutate(data)
    root = _write(tmp_path, category, str(data["id"]), data)
    with pytest.raises(RuleLoadError) as exc:
        load_rules(root, codes)
    msgs = _messages(exc.value.errors)
    assert any(field in m for m in msgs), msgs


def test_id_must_match_filename(tmp_path: Path, codes: Codes) -> None:
    data = _base("illegal")
    data["id"] = "XYZ"
    root = _write(tmp_path, "illegal", "ABC", data)
    with pytest.raises(RuleLoadError) as exc:
        load_rules(root, codes)
    assert any(m.startswith("id:") and "ABC" in m for m in _messages(exc.value.errors))


def test_category_must_match_directory(tmp_path: Path, codes: Codes) -> None:
    data = _base("illegal")
    root = _write(tmp_path, "unfavorable", str(data["id"]), data)
    with pytest.raises(RuleLoadError) as exc:
        load_rules(root, codes)
    assert any(m.startswith("category:") for m in _messages(exc.value.errors))


def test_errors_gathered_across_files(tmp_path: Path, codes: Codes) -> None:
    a = _base("illegal")
    a["group"] = "B1"
    _write(tmp_path, "illegal", str(a["id"]), a)
    b = _base("unfavorable")
    b["group"] = "B2"
    _write(tmp_path, "unfavorable", str(b["id"]), b)
    with pytest.raises(RuleLoadError) as exc:
        load_rules(tmp_path, codes)
    assert len(exc.value.errors) >= 2


def test_loads_spec_example(codes: Codes) -> None:
    rules = {r.id: r for r in load_rules(VALID, codes)}
    rule = rules["TM-301-PENALTY-CAP"]
    assert rule.params["cap"] == Decimal("8")
    assert rule.legal_basis[0].law == "36/2005/QH11"
    assert rule.legal_basis[0].article == "301"
    assert rule.anchor_name == "penalty_rate"
    assert rules["GEN-VAGUE-TERMS"].facts["term"].phrases == ["trong thời gian hợp lý"]


def test_nfd_title_becomes_nfc(tmp_path: Path, codes: Codes) -> None:
    data = _base("illegal")
    data["title"] = unicodedata.normalize("NFD", "Mức phạt vượt trần luật định")
    root = _write(tmp_path, "illegal", str(data["id"]), data)
    (rule,) = load_rules(root, codes)
    assert rule.title == unicodedata.normalize("NFC", rule.title)
    assert rule.title == "Mức phạt vượt trần luật định"


def test_missing_dirs_and_empty_ok(tmp_path: Path, codes: Codes) -> None:
    assert load_rules(tmp_path, codes) == []


def test_repo_rules_dir_loads(codes: Codes) -> None:
    root = Path(__file__).resolve().parents[2] / "rules"
    load_rules(root, codes)


def test_fact_models_defaults() -> None:
    fact = Fact(
        rule_id="R", name="n", kind="percent", clause_id="c1", start=0, end=2, extracted_by="code"
    )
    fs = FactSet(items={"R:n": [fact]})
    assert fs.stats.code == 0
    assert fs.rejections == []
    assert FactPrep().pending == {}
