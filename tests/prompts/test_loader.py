"""Test cho src.prompts.loader: nạp prompt, render Jinja2 StrictUndefined, khóa version."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from jinja2.exceptions import UndefinedError

from src.domain.codes import load_codes
from src.prompts.loader import PROMPTS_DIR, PromptSet, check_lock


def _codes_vars() -> dict[str, Any]:
    codes = load_codes()
    return {
        "contract_types": codes.contract_types,
        "clause_topics": codes.clause_topics,
        "role_codes": [
            "auto",
            "ben_ban",
            "ben_mua",
            "ben_cung_cap_dich_vu",
            "ben_su_dung_dich_vu",
            "nguoi_lao_dong",
            "nguoi_su_dung_lao_dong",
            "ben_cho_thue",
            "ben_thue",
        ],
    }


def test_render_base_and_step_versions() -> None:
    ps = PromptSet.load()
    rendered = ps.render(["base", "b3_loop"])
    assert rendered.versions == {"base": 1, "b3_loop": 1}
    assert rendered.text.strip() != ""


def test_render_joins_parts_with_blank_line() -> None:
    ps = PromptSet.load()
    rendered = ps.render(["base", "b3_loop"])
    base_text = ps.render(["base"]).text
    step_text = ps.render(["b3_loop"]).text
    assert rendered.text == base_text + "\n\n" + step_text


def test_render_strict_undefined_raises() -> None:
    ps = PromptSet.load()
    with pytest.raises(UndefinedError):
        ps.render(["b2_plan"])  # thiếu {{ plan_max_items }}
    rendered = ps.render(["b2_plan"], plan_max_items=15)
    assert "15" in rendered.text


def test_render_missing_id_raises() -> None:
    ps = PromptSet.load()
    with pytest.raises(KeyError):
        ps.render(["khong_ton_tai"])


def test_system_for_composes_base_step_and_contract_type() -> None:
    ps = PromptSet.load()
    rendered = ps.system_for("b1_metadata", "mua_ban_hang_hoa", **_codes_vars())
    assert rendered.versions["base"] == 1
    assert rendered.versions["b1_metadata"] == 1
    # Không có file types/mua_ban_hang_hoa.md thì không ghép thêm.
    assert "types/mua_ban_hang_hoa" not in rendered.versions


def test_b1_metadata_lists_codes_from_codes() -> None:
    ps = PromptSet.load()
    rendered = ps.render(["b1_metadata"], **_codes_vars())
    assert "mua_ban_hang_hoa" in rendered.text
    assert "Mua bán hàng hóa" in rendered.text
    assert "phat_vi_pham" in rendered.text
    assert "nguoi_lao_dong" in rendered.text
    assert "uncertain" in rendered.text
    assert "YYYY-MM-DD" in rendered.text


def test_check_lock_on_real_prompts_is_empty() -> None:
    ps = PromptSet.load()
    assert check_lock(ps, PROMPTS_DIR / "versions.lock") == []


def test_check_lock_detects_body_change_without_version_bump(tmp_path: Path) -> None:
    copy = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
    lock_path = copy / "versions.lock"
    assert check_lock(PromptSet.load(copy), lock_path) == []
    target = copy / "base.md"
    with target.open(encoding="utf-8", mode="a") as f:
        f.write("\nThêm một dòng nhưng không tăng version.\n")
    assert check_lock(PromptSet.load(copy), lock_path) == ["base"]


def test_check_lock_detects_id_missing_from_lock(tmp_path: Path) -> None:
    copy = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
    (copy / "extra_prompt.md").write_text(
        "---\nid: extra_prompt\nversion: 1\n---\nNội dung thêm.\n", encoding="utf-8"
    )
    assert check_lock(PromptSet.load(copy), copy / "versions.lock") == ["extra_prompt"]
