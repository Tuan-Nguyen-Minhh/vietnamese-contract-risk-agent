"""scripts/laws/parse.py: ghi parsed/, giữ override manual và đã duyệt khi chạy lại."""

import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from scripts.laws.parse import run
from src.retrieval.corpus import load_effective, load_parsed
from src.retrieval.models import EffectiveFile, Override

FIXTURE = Path(__file__).parent.parent / "fixtures" / "laws_pipeline"


@pytest.fixture
def laws_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "laws"
    shutil.copytree(FIXTURE, dst)
    src = {
        "law": "03/2026/TEST",
        "slug": "03-2026-vbhn-test",
        "doc_type": "luat",
        "name": "Văn bản hợp nhất thử nghiệm (văn bản giả dùng cho test)",
        "short_label": "VBHN thử nghiệm",
        "source_url": "https://example.invalid/vbhn",
        "effective_from": date(2020, 1, 1),
    }
    p = dst / "sources.yaml"
    items = yaml.safe_load(p.read_text(encoding="utf-8"))
    items.append(src)
    p.write_text(yaml.safe_dump(items, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return dst


def test_run_writes_parsed_and_no_effective_without_notes(laws_dir: Path) -> None:
    (laws_dir / "parsed" / "01-2026-test.yaml").unlink()
    (laws_dir / "effective" / "01-2026-test.yaml").unlink()
    run("01-2026-test", laws_dir)
    parsed = load_parsed(laws_dir, "01-2026-test")
    assert [a.article for a in parsed.articles] == ["1", "2", "3", "4", "5", "5a"]
    assert not (laws_dir / "effective" / "01-2026-test.yaml").exists()


def test_run_rerun_preserves_manual_and_reviewed(laws_dir: Path) -> None:
    run("03-2026-vbhn-test", laws_dir)
    eff = load_effective(laws_dir, "03-2026-vbhn-test")
    assert {o.articles for o in eff.overrides} == {"2", "3", "4"}
    assert all(o.reviewed_by is None for o in eff.overrides)

    # người dùng duyệt nháp Điều 2 và thêm một override manual
    reviewed = next(o for o in eff.overrides if o.articles == "2").model_copy(
        update={"reviewed_by": "tuan"}
    )
    manual = Override(articles="*", effective_to=date(2030, 1, 1), reason="m", source="s")
    others = [o for o in eff.overrides if o.articles != "2"]
    edited = EffectiveFile(law=eff.law, overrides=[manual, reviewed, *others])
    path = laws_dir / "effective" / "03-2026-vbhn-test.yaml"
    path.write_text(
        yaml.safe_dump(edited.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    run("03-2026-vbhn-test", laws_dir)
    again = load_effective(laws_dir, "03-2026-vbhn-test")
    assert manual in again.overrides
    assert reviewed in again.overrides
    assert sum(1 for o in again.overrides if o.articles == "2") == 1
    assert {o.articles for o in again.overrides} == {"*", "2", "3", "4"}
    assert again.law == "03/2026/TEST"


def test_run_prefers_docx_when_present(laws_dir: Path) -> None:
    from docx import Document

    slug = "03-2026-vbhn-test"
    raw_docx = laws_dir / "raw" / f"{slug}.docx"
    doc = Document()
    doc.add_paragraph("Điều 1. Nguồn DOCX")
    doc.add_paragraph("1. Nội dung lấy từ DOCX.")
    doc.save(str(raw_docx))

    run(slug, laws_dir)

    parsed = load_parsed(laws_dir, slug)
    assert [a.article for a in parsed.articles] == ["1"]
    assert parsed.articles[0].title == "Nguồn DOCX"
    assert parsed.articles[0].text == "1. Nội dung lấy từ DOCX."


def test_run_unknown_slug(laws_dir: Path) -> None:
    with pytest.raises(SystemExit):
        run("khong-ton-tai", laws_dir)


def test_run_reports_unmatched_footnotes(
    laws_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run("03-2026-vbhn-test", laws_dir)
    out = capsys.readouterr().out
    assert "1 chú thích không nhận dạng được" in out
    assert "[4] Khoản 2 Điều 7" in out


def _set_source_law(laws_dir: Path, slug: str, law: str) -> None:
    p = laws_dir / "sources.yaml"
    items = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(i for i in items if i["slug"] == slug)["law"] = law
    p.write_text(yaml.safe_dump(items, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_run_warns_when_detected_law_differs(
    laws_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _set_source_law(laws_dir, "01-2026-test", "99/2026/TEST")
    run("01-2026-test", laws_dir)
    assert "CHÚ Ý: văn bản ghi 01/2026/TEST" in capsys.readouterr().out


def test_run_no_warning_when_detected_law_differs_only_by_case(
    laws_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _set_source_law(laws_dir, "01-2026-test", "01/2026/test")
    run("01-2026-test", laws_dir)
    assert "CHÚ Ý" not in capsys.readouterr().out
