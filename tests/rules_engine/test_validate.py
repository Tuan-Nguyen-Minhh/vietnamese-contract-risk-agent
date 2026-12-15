"""Test `validate_all` và `scripts/rules/validate.py` (plan quy tắc Task 7)."""

import copy
import importlib.util
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from src.domain.codes import Codes, load_codes
from src.rules_engine import validate as validate_mod
from src.rules_engine.validate import Issue, validate_all

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
VALID = FIXTURES / "rules_engine" / "valid"
CHECKLISTS = FIXTURES / "rules_engine" / "checklists"
LAWS_PIPELINE = FIXTURES / "laws_pipeline"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def codes() -> Codes:
    return load_codes()


def _rule(category: str) -> dict[str, Any]:
    name = "TM-301-PENALTY-CAP" if category == "illegal" else "GEN-VAGUE-TERMS"
    with (VALID / category / f"{name}.yaml").open(encoding="utf-8") as f:
        data: dict[str, Any] = yaml.safe_load(f)
    return data


def _write(root: Path, category: str, data: dict[str, Any], name: str | None = None) -> None:
    path = root / category / f"{name or data['id']}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def _run(
    codes: Codes,
    rules: Path,
    *,
    strict: bool = False,
    checklists: Path | None = None,
    laws: Path | None = None,
) -> list[Issue]:
    return validate_all(
        rules_dir=rules,
        checklists_dir=checklists or rules / "_no_checklists",
        codes=codes,
        laws_dir=laws or rules / "_no_laws",
        strict=strict,
    )


def _find(issues: list[Issue], code: str, level: str | None = None) -> list[Issue]:
    return [i for i in issues if i.code == code and (level is None or i.level == level)]


def _only_issue_codes(issues: list[Issue]) -> set[str]:
    return {i.code for i in issues if i.level == "error"}


def test_valid_fixtures_have_no_errors(codes: Codes, tmp_path: Path) -> None:
    shutil.copytree(VALID, tmp_path / "rules")
    issues = _run(codes, tmp_path / "rules", checklists=CHECKLISTS)
    assert _only_issue_codes(issues) == set(), issues


def _write_illegal(tmp_path: Path, **changes: Any) -> Path:
    data = copy.deepcopy(_rule("illegal"))
    data.update(changes)
    _write(tmp_path, "illegal", data)
    return tmp_path


def test_hardcoded_number_in_condition(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(
        tmp_path, condition="penalty_rate.per == 'total' and penalty_rate.value > 8"
    )
    issues = _find(_run(codes, root), "hardcoded_number", "error")
    assert len(issues) == 1
    assert issues[0].path.endswith("TM-301-PENALTY-CAP.yaml")


@pytest.mark.parametrize(
    "condition",
    [
        "penalty_rate.value > 0.5",
        "penalty_rate.value * 2 > params.cap",
        "penalty_rate.value in (8, 9)",
    ],
)
def test_hardcoded_number_variants(codes: Codes, tmp_path: Path, condition: str) -> None:
    root = _write_illegal(tmp_path, condition=condition)
    assert _find(_run(codes, root), "hardcoded_number", "error")


def test_zero_constant_allowed_in_condition(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, condition="penalty_rate.value > 0 and params.cap > 0")
    assert not _find(_run(codes, root), "hardcoded_number")


@pytest.mark.parametrize(
    "text",
    [
        "Vượt 8% luật định",
        "Vượt 8,5 % luật định",
        "Trong 30 ngày kể từ",
        "Tối đa 3 tháng",
        "Không quá 2 năm",
        "Phạt 5.000 đ mỗi lần",
        "Phạt 5.000 đồng mỗi lần",
    ],
)
@pytest.mark.parametrize("field", ["explanation", "suggestion"])
def test_hardcoded_number_in_templates(
    codes: Codes, tmp_path: Path, text: str, field: str
) -> None:
    root = _write_illegal(tmp_path, **{field: text})
    assert _find(_run(codes, root), "hardcoded_number", "error")


@pytest.mark.parametrize(
    "text",
    [
        "Theo Điều 301",
        "Theo Điều 301 Luật Thương mại 2005",
        "Mức {penalty_rate.value}% vượt trần {params.cap}%",
        "Trong {params.cap} ngày",
    ],
)
def test_template_numbers_allowed(codes: Codes, tmp_path: Path, text: str) -> None:
    root = _write_illegal(tmp_path, explanation=text)
    assert not _find(_run(codes, root), "hardcoded_number")


def test_names_condition_undeclared(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, condition="ghost.value > params.cap")
    assert _find(_run(codes, root), "names", "error")


def test_names_condition_undeclared_param(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, condition="penalty_rate.value > params.nope")
    assert _find(_run(codes, root), "names", "error")


@pytest.mark.parametrize(
    "text",
    ["Mức {ghost.value}", "Mức {penalty_rate.not_a_field}", "Trần {params.nope}"],
)
@pytest.mark.parametrize("field", ["explanation", "suggestion"])
def test_names_templates(codes: Codes, tmp_path: Path, text: str, field: str) -> None:
    root = _write_illegal(tmp_path, **{field: text})
    assert _find(_run(codes, root), "names", "error")


def test_tests_missing_negative(codes: Codes, tmp_path: Path) -> None:
    data = copy.deepcopy(_rule("illegal"))
    data["tests"] = [t for t in data["tests"] if t["expect"]["hit"]]
    _write(tmp_path, "illegal", data)
    assert _find(_run(codes, tmp_path), "tests", "error")


def test_tests_missing_positive(codes: Codes, tmp_path: Path) -> None:
    data = copy.deepcopy(_rule("illegal"))
    data["tests"] = [t for t in data["tests"] if not t["expect"]["hit"]]
    _write(tmp_path, "illegal", data)
    assert _find(_run(codes, tmp_path), "tests", "error")


def test_basis_kind_errors(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, basis_kind="default")
    assert _find(_run(codes, root), "basis_kind", "error")


def test_illegal_without_legal_basis(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, legal_basis=[])
    assert _find(_run(codes, root), "basis_kind", "error")


def test_codes_error(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, topics=["chu_de_la"])
    assert _find(_run(codes, root), "codes", "error")


def test_schema_error_does_not_stop_other_files(codes: Codes, tmp_path: Path) -> None:
    bad = copy.deepcopy(_rule("illegal"))
    bad["group"] = "B1"
    _write(tmp_path, "illegal", bad)
    worse = copy.deepcopy(_rule("unfavorable"))
    worse["condition"] = "term.matched != None"
    worse["explanation"] = "Vượt 8% mức"
    _write(tmp_path, "unfavorable", worse)
    issues = _run(codes, tmp_path)
    schema = _find(issues, "schema", "error")
    assert schema
    assert schema[0].path.endswith("TM-301-PENALTY-CAP.yaml")
    hard = _find(issues, "hardcoded_number", "error")
    assert hard
    assert hard[0].path.endswith("GEN-VAGUE-TERMS.yaml")


def test_laws_unavailable_warning_then_error_strict(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path)
    warn = _find(_run(codes, root), "laws_unavailable")
    assert [i.level for i in warn] == ["warning"]
    strict = _find(_run(codes, root, strict=True), "laws_unavailable")
    assert [i.level for i in strict] == ["error"]


def test_review_sources_only_in_strict(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path)  # có params, không có review
    assert not _find(_run(codes, root), "review_sources")
    assert _find(_run(codes, root, strict=True), "review_sources", "error")


def test_review_sources_present_ok(codes: Codes, tmp_path: Path) -> None:
    root = _write_illegal(tmp_path, review={"sources": ["https://vbpl.vn/x"]})
    assert not _find(_run(codes, root, strict=True), "review_sources")


# --- Kho luật (fake `_load_versions`) ---------------------------------------


@dataclass
class _Version:
    law: str
    article: str
    effective_from: date
    effective_to: date | None


def _patch_corpus(
    monkeypatch: pytest.MonkeyPatch,
    versions: list[_Version],
    *,
    known_laws: set[str] | None = None,
) -> None:
    corpus = validate_mod._Corpus(
        versions=tuple(versions),
        known_laws=frozenset(
            {v.law for v in versions} if known_laws is None else known_laws
        ),
        loaded_laws=frozenset({v.law for v in versions}),
    )
    monkeypatch.setattr(validate_mod, "_load_versions", lambda laws_dir: corpus)


def test_law_missing(codes: Codes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_corpus(monkeypatch, [_Version("36/2005/QH11", "300", date(2006, 1, 1), None)])
    issues = _run(codes, _write_illegal(tmp_path))
    assert _find(issues, "law_missing", "error")
    assert not _find(issues, "laws_unavailable")


def test_law_window_ok_with_gap_ignored(
    codes: Codes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_corpus(
        monkeypatch,
        [
            _Version("36/2005/QH11", "301", date(2006, 1, 1), date(2010, 12, 31)),
            _Version("36/2005/QH11", "301", date(2012, 1, 1), None),
        ],
    )
    issues = _run(codes, _write_illegal(tmp_path))
    assert not _find(issues, "law_window")
    assert not _find(issues, "law_missing")


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2007, 1, 1), None),  # luật bắt đầu muộn hơn quy tắc
        (date(2006, 1, 1), date(2026, 12, 31)),  # luật hết trước quy tắc (hết 2027-12-31)
    ],
)
def test_law_window_not_covering(
    codes: Codes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    start: date,
    end: date | None,
) -> None:
    _patch_corpus(monkeypatch, [_Version("36/2005/QH11", "301", start, end)])
    assert _find(_run(codes, _write_illegal(tmp_path)), "law_window", "error")


def test_law_window_open_ended_rule(
    codes: Codes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = _Version("36/2005/QH11", "301", date(2006, 1, 1), date(2027, 12, 31))
    _patch_corpus(monkeypatch, [version])
    root = _write_illegal(tmp_path, effective_to=None)
    assert _find(_run(codes, root), "law_window", "error")


def test_checklist_legal_basis_checked(
    codes: Codes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_corpus(monkeypatch, [_Version("36/2005/QH11", "301", date(2006, 1, 1), None)])
    shutil.copytree(CHECKLISTS, tmp_path / "cl")
    path = tmp_path / "cl" / "mua_ban_hang_hoa.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["items"][0]["legal_basis"] = [{"law": "36/2005/QH11", "article": "999"}]
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.copytree(VALID, tmp_path / "rules")
    issues = _run(codes, tmp_path / "rules", checklists=tmp_path / "cl")
    missing = _find(issues, "law_missing", "error")
    assert any(i.path.endswith("mua_ban_hang_hoa.yaml") for i in missing)


def test_corpus_load_failure_is_error(
    codes: Codes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(laws_dir: Path) -> Any:
        raise validate_mod.LawsUnavailableError("hỏng", fatal=True)

    monkeypatch.setattr(validate_mod, "_load_versions", boom)
    issues = _find(_run(codes, _write_illegal(tmp_path)), "laws_unavailable")
    assert [i.level for i in issues] == ["error"]


def _real_corpus_available() -> bool:
    return (
        importlib.util.find_spec("src.retrieval.corpus") is not None and LAWS_PIPELINE.is_dir()
    )


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus hoặc fixture")
def test_law_window_with_real_pipeline_fixture(codes: Codes, tmp_path: Path) -> None:
    data = copy.deepcopy(_rule("illegal"))
    data["legal_basis"] = [{"law": "01/2026/TEST", "article": "3"}]
    data["effective_from"] = date(2020, 1, 1)
    data["effective_to"] = None
    _write(tmp_path, "illegal", data)
    issues = _run(codes, tmp_path, laws=LAWS_PIPELINE)
    assert _find(issues, "law_window", "error")


# --- Kho luật bán phần (chỉ một phần sources có parsed) ---------------------


def _partial_laws_dir(tmp_path: Path) -> Path:
    """Bản sao fixture 2 nguồn nhưng chỉ giữ parsed của `01/2026/TEST`."""
    root = tmp_path / "laws"
    shutil.copytree(LAWS_PIPELINE, root)
    (root / "parsed" / "02-2026-nd-test.yaml").unlink()
    return root


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus hoặc fixture")
def test_load_versions_reports_known_and_loaded_laws(tmp_path: Path) -> None:
    corpus = validate_mod._load_versions(_partial_laws_dir(tmp_path))
    assert {v.law for v in corpus.versions} == {"01/2026/TEST"}
    assert corpus.known_laws == {"01/2026/TEST", "02/2026/NĐ-TEST"}
    assert corpus.loaded_laws == {"01/2026/TEST"}


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus")
def test_partial_corpus_reports_law_outside_sources(codes: Codes, tmp_path: Path) -> None:
    laws = _partial_laws_dir(tmp_path)
    root = _write_illegal(
        tmp_path, legal_basis=[{"law": "99/9999/QH99", "article": "1"}]
    )
    issues = _run(codes, root, laws=laws)
    missing = _find(issues, "law_missing", "error")
    assert len(missing) == 1
    assert "99/9999/QH99" in missing[0].message
    assert not _find(issues, "laws_unavailable")


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus")
def test_loaded_law_with_zero_articles_still_checked(codes: Codes, tmp_path: Path) -> None:
    laws = _partial_laws_dir(tmp_path)
    (laws / "parsed" / "02-2026-nd-test.yaml").write_text(
        'law: "02/2026/NĐ-TEST"\narticles: []\n', encoding="utf-8"
    )
    root = _write_illegal(
        tmp_path, legal_basis=[{"law": "02/2026/NĐ-TEST", "article": "1"}]
    )
    issues = _run(codes, root, laws=laws)
    missing = _find(issues, "law_missing", "error")
    assert len(missing) == 1
    assert "02/2026/NĐ-TEST" in missing[0].message
    assert not _find(issues, "laws_unavailable")


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus")
def test_partial_corpus_checks_loaded_law_and_skips_unloaded(
    codes: Codes, tmp_path: Path
) -> None:
    laws = _partial_laws_dir(tmp_path)
    root = _write_illegal(
        tmp_path,
        legal_basis=[
            {"law": "02/2026/NĐ-TEST", "article": "1"},  # luật chưa nạp: bỏ qua
            {"law": "01/2026/TEST", "article": "999"},  # luật đã nạp: vẫn phải báo
        ],
    )
    issues = _run(codes, root, laws=laws)
    missing = _find(issues, "law_missing", "error")
    assert len(missing) == 1
    assert "999" in missing[0].message
    assert not _find(issues, "laws_unavailable")


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus")
def test_partial_corpus_with_only_unloaded_refs_has_no_errors(
    codes: Codes, tmp_path: Path
) -> None:
    laws = _partial_laws_dir(tmp_path)
    root = _write_illegal(
        tmp_path, legal_basis=[{"law": "02/2026/NĐ-TEST", "article": "1"}]
    )
    issues = _run(codes, root, laws=laws)
    assert issues == [], issues


@pytest.mark.skipif(not _real_corpus_available(), reason="chưa có corpus")
def test_broken_parsed_file_is_still_fatal(tmp_path: Path) -> None:
    laws = _partial_laws_dir(tmp_path)
    (laws / "parsed" / "01-2026-test.yaml").write_text("law: [hỏng", encoding="utf-8")
    with pytest.raises(validate_mod.LawsUnavailableError) as excinfo:
        validate_mod._load_versions(laws)
    assert excinfo.value.fatal is True


# --- Checklist qua validate_all ----------------------------------------------


def test_checklist_errors_become_issues(codes: Codes, tmp_path: Path) -> None:
    shutil.copytree(CHECKLISTS, tmp_path / "cl")
    path = tmp_path / "cl" / "mua_ban_hang_hoa.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["items"][0]["topic"] = "chu_de_la"
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.copytree(VALID, tmp_path / "rules")
    issues = _run(codes, tmp_path / "rules", checklists=tmp_path / "cl")
    found = _find(issues, "codes", "error")
    assert found
    assert found[0].path.endswith("mua_ban_hang_hoa.yaml")


# --- scripts/rules/validate.py -----------------------------------------------


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "rules_validate_script", REPO / "scripts" / "rules" / "validate.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_exit_codes_and_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main = _script().main
    shutil.copytree(VALID, tmp_path / "rules")
    args = [
        "--rules-dir", str(tmp_path / "rules"),
        "--checklists-dir", str(CHECKLISTS),
        "--laws-dir", str(tmp_path / "nolaws"),
    ]  # fmt: skip
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "laws_unavailable:" in out
    assert main([*args, "--strict"]) == 1
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert any(ln.startswith("ERROR ") and " review_sources: " in ln for ln in lines)


def test_cli_reports_error_lines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main = _script().main
    _write_illegal(tmp_path / "rules", condition="penalty_rate.value > 8")
    code = main(
        ["--rules-dir", str(tmp_path / "rules"), "--laws-dir", str(tmp_path / "nolaws"),
         "--checklists-dir", str(tmp_path / "cl")]
    )  # fmt: skip
    assert code == 1
    lines = capsys.readouterr().out.splitlines()
    assert any(
        line.startswith("ERROR ")
        and "TM-301-PENALTY-CAP.yaml" in line
        and " hardcoded_number: " in line
        for line in lines
    )
