"""Kiểm tra `validate_corpus`: fixture sạch + mỗi mã lỗi có một fixture vi phạm."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.laws import validate as validate_script
from src.retrieval.validate import Issue, validate_corpus

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"
SLUG = "01-2026-test"


@pytest.fixture
def laws_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "laws"
    shutil.copytree(FIXTURE, dst)
    return dst


def _edit(path: Path, fn: Callable[[Any], None]) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _src(laws: Path, fn: Callable[[Any], None]) -> None:
    _edit(laws / "sources.yaml", lambda d: fn(d[0]))


def _parsed(laws: Path, fn: Callable[[Any], None]) -> None:
    _edit(laws / "parsed" / f"{SLUG}.yaml", fn)


def _eff(laws: Path, fn: Callable[[Any], None]) -> None:
    _edit(laws / "effective" / f"{SLUG}.yaml", fn)


def _codes(laws: Path) -> list[str]:
    return [i.code for i in validate_corpus(laws)]


def _art(n: str, text: str = "nội dung giả") -> dict[str, Any]:
    return {"article": n, "title": "t", "chapter": None, "text": text, "clauses": []}


def test_clean_fixture_has_no_issues(laws_dir: Path) -> None:
    assert validate_corpus(laws_dir) == []


def test_issue_fields(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"].pop(2))  # bỏ điều 3
    issues = [i for i in validate_corpus(laws_dir) if i.code == "numbering_gap"]
    assert issues == [Issue("numbering_gap", "01/2026/TEST", "3", issues[0].detail)]


def test_numbering_gap(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"].pop(2))
    assert "numbering_gap" in _codes(laws_dir)


def test_lettered_article_ignored_for_gap(laws_dir: Path) -> None:
    # fixture đã có "5a" nhưng liên tục 1..5 -> không lỗi gap
    assert "numbering_gap" not in _codes(laws_dir)


def test_numbering_duplicate(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"].append(_art("2")))
    assert "numbering_duplicate" in _codes(laws_dir)


def test_numbering_duplicate_lettered(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"].append(_art("5a")))
    assert "numbering_duplicate" in _codes(laws_dir)


def test_empty_text(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"][0].update(text="   "))
    assert "empty_text" in _codes(laws_dir)


def test_empty_clause_text(laws_dir: Path) -> None:
    # spec §7: "Có điều hoặc khoản rỗng" đều là lỗi, kể cả khi nguyên văn điều không rỗng
    _parsed(laws_dir, lambda d: d["articles"][1]["clauses"][0].update(text="   "))
    assert "empty_text" in _codes(laws_dir)


def test_replacement_char(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d["articles"][0].update(text="hỏng � chữ"))
    assert "replacement_char" in _codes(laws_dir)


def test_not_nfc(laws_dir: Path) -> None:
    nfd = "ế"  # ê + dấu sắc dạng tổ hợp
    _parsed(laws_dir, lambda d: d["articles"][0].update(text=f"chu{nfd}"))
    assert "not_nfc" in _codes(laws_dir)


def test_article_count(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(expected_articles=7))
    assert "article_count" in _codes(laws_dir)


def test_article_count_none_skips(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(expected_articles=None))
    assert "article_count" not in _codes(laws_dir)


def test_override_unknown_article(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][1].update(articles="99"))
    assert "override_unknown_article" in _codes(laws_dir)


def test_override_unknown_range_none_exists(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].update(articles="50-60"))
    assert "override_unknown_article" in _codes(laws_dir)


def test_override_partial_range_ok(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].update(articles="4-9"))
    assert "override_unknown_article" not in _codes(laws_dir)


def test_override_missing_reason(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].update(reason=" "))
    assert "override_missing_reason" in _codes(laws_dir)


def test_override_missing_source(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].update(source=""))
    assert "override_missing_source" in _codes(laws_dir)


def test_override_incomplete(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].pop("effective_to"))
    assert "override_incomplete" in _codes(laws_dir)


def test_amendment_unaccounted(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(known_amendments=["99/2026/QH15"]))
    assert "amendment_unaccounted" in _codes(laws_dir)


def test_amendment_accounted_by_source(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(known_amendments=["99/2026/QH15"]))
    _eff(laws_dir, lambda d: d["overrides"][0].update(source="Luật 99/2026/QH15, Điều 1"))
    assert "amendment_unaccounted" not in _codes(laws_dir)


def test_amendment_accounted_by_floor_override(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(known_amendments=["99/2026/QH15"]))
    _eff(
        laws_dir,
        lambda d: d["overrides"].append(
            {
                "articles": "*",
                "effective_from": "2024-01-01",
                "reason": "ngày sàn",
                "source": "x",
                "reviewed_by": "test",
            }
        ),
    )
    assert "amendment_unaccounted" not in _codes(laws_dir)


def test_slug_mismatch(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(slug="sai-slug"))
    assert "slug_mismatch" in _codes(laws_dir)


def test_duplicate_source(laws_dir: Path) -> None:
    _edit(laws_dir / "sources.yaml", lambda d: d.append(dict(d[0])))
    assert "duplicate_source" in _codes(laws_dir)


def test_unreviewed_override(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][0].update(reviewed_by=None))
    assert "unreviewed_override" in _codes(laws_dir)


def test_unreviewed_override_ignored_when_source_unreviewed(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(reviewed_by=None))
    _eff(laws_dir, lambda d: d["overrides"][0].update(reviewed_by=None))
    assert "unreviewed_override" not in _codes(laws_dir)


def test_version_overlap(laws_dir: Path) -> None:
    _eff(
        laws_dir,
        lambda d: d["versions"].append(
            {
                "article": "1",
                "effective_from": "2022-01-01",
                "effective_to": None,
                "text": "bản giả",
                "source": "x",
            }
        ),
    )
    assert "version_overlap" in _codes(laws_dir)


def test_empty_range(laws_dir: Path) -> None:
    # điều 5 bắt đầu 2024-07-01; cắt đuôi 2023-01-01 -> to < from
    _eff(laws_dir, lambda d: d["overrides"][1].update(effective_to="2023-01-01"))
    assert "empty_range" in _codes(laws_dir)


def test_law_mismatch_parsed(laws_dir: Path) -> None:
    _parsed(laws_dir, lambda d: d.update(law="09/2026/TEST"))
    assert "law_mismatch" in _codes(laws_dir)


def test_law_mismatch_effective(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d.update(law="09/2026/TEST"))
    assert "law_mismatch" in _codes(laws_dir)


def test_parsed_missing(laws_dir: Path) -> None:
    (laws_dir / "parsed" / f"{SLUG}.yaml").unlink()
    assert "parsed_missing" in _codes(laws_dir)


# --- script ---------------------------------------------------------------


def test_script_exit_codes(laws_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert validate_script.main(["--laws-dir", str(laws_dir)]) == 0
    _parsed(laws_dir, lambda d: d["articles"].pop(2))
    assert validate_script.main(["--laws-dir", str(laws_dir)]) == 1
    out = capsys.readouterr().out
    assert "numbering_gap" in out and "01/2026/TEST" in out


def test_amendment_near_match_still_reported(laws_dir: Path) -> None:
    _src(laws_dir, lambda s: s.update(known_amendments=["5/2019/QH14"]))
    _eff(laws_dir, lambda d: d["overrides"][0].update(source="Luật 45/2019/QH14, Điều 1"))
    assert "amendment_unaccounted" in _codes(laws_dir)


def test_override_unknown_lists_each_missing(laws_dir: Path) -> None:
    _eff(laws_dir, lambda d: d["overrides"][1].update(articles="1, 98, 99"))
    arts = sorted(
        i.article for i in validate_corpus(laws_dir) if i.code == "override_unknown_article"
    )
    assert arts == ["98", "99"]


def test_script_missing_sources(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert validate_script.main(["--laws-dir", str(tmp_path)]) == 1
    assert "sources.yaml" in capsys.readouterr().out


def test_script_subprocess_piped_stdout(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    root = Path(__file__).parent.parent.parent
    r = subprocess.run(
        [sys.executable, "-m", "scripts.laws.validate", "--laws-dir", str(FIXTURE)],
        cwd=root,
        env=env,
        capture_output=True,
    )
    assert r.returncode == 0, r.stderr
