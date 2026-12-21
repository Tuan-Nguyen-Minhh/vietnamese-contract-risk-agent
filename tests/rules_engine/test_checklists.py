"""Test checklist YAML (plan quy tắc Task 7)."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.domain.codes import Codes, load_codes
from src.rules_engine.checklists import YamlChecklists
from src.rules_engine.loader import RuleLoadError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rules_engine" / "checklists"
ON = date(2026, 3, 15)


@pytest.fixture(scope="module")
def codes() -> Codes:
    return load_codes()


@pytest.fixture(scope="module")
def checklists(codes: Codes) -> YamlChecklists:
    return YamlChecklists.load(FIXTURES, codes)


def _topics(items: list[Any]) -> list[str]:
    return [i.topic for i in items]


def test_get_by_role(checklists: YamlChecklists) -> None:
    items = checklists.get("mua_ban_hang_hoa", "ben_mua", ON)
    assert _topics(items) == ["bao_hanh"]
    assert items[0].title == "Bảo hành"
    assert items[0].severity == "low"
    assert items[0].why
    assert items[0].suggestion


def test_other_role_excluded(checklists: YamlChecklists) -> None:
    assert "bao_hanh" not in _topics(checklists.get("mua_ban_hang_hoa", "ben_ban", ON))


def test_unknown_contract_type_empty(checklists: YamlChecklists) -> None:
    assert checklists.get("vay", "ben_mua", ON) == []


def test_effective_window(checklists: YamlChecklists) -> None:
    assert "nghiem_thu" not in _topics(checklists.get("mua_ban_hang_hoa", "ben_mua", ON))
    old = checklists.get("mua_ban_hang_hoa", "ben_mua", date(2025, 12, 31))
    assert "nghiem_thu" in _topics(old)  # effective_to tính cả ngày đó
    assert "nghiem_thu" not in _topics(
        checklists.get("mua_ban_hang_hoa", "ben_mua", date(2026, 1, 1))
    )
    assert checklists.get("mua_ban_hang_hoa", "ben_mua", date(2005, 1, 1)) == []


def test_missing_dir_is_empty(codes: Codes, tmp_path: Path) -> None:
    empty = YamlChecklists.load(tmp_path / "none", codes)
    assert empty.get("mua_ban_hang_hoa", "ben_mua", ON) == []


def _base() -> dict[str, Any]:
    with (FIXTURES / "mua_ban_hang_hoa.yaml").open(encoding="utf-8") as f:
        data: dict[str, Any] = yaml.safe_load(f)
    return data


def _write(root: Path, name: str, data: dict[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with (root / f"{name}.yaml").open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def _item(data: dict[str, Any], **changes: Any) -> None:
    data["items"][0].update(changes)


def _stem_mismatch(data: dict[str, Any]) -> None:
    data["contract_type"] = "dich_vu"


def _unknown_type(data: dict[str, Any]) -> None:
    data["contract_type"] = "xay_dung_xyz"


BAD: list[tuple[str, Any, str]] = [
    ("stem", _stem_mismatch, "contract_type"),
    ("type", _unknown_type, "contract_type"),
    ("topic", lambda d: _item(d, topic="chu_de_la"), "topic"),
    ("role", lambda d: _item(d, roles=["ke_la_mat"]), "roles"),
    ("role-auto", lambda d: _item(d, roles=["auto"]), "roles"),
    ("severity", lambda d: _item(d, severity="critical"), "severity"),
    ("dates", lambda d: _item(d, effective_to=date(2000, 1, 1)), "effective_to"),
    ("no-from", lambda d: d["items"][0].pop("effective_from"), "effective_from"),
]


@pytest.mark.parametrize(("name", "mutate", "field"), BAD, ids=[b[0] for b in BAD])
def test_invalid_checklist(
    codes: Codes, tmp_path: Path, name: str, mutate: Any, field: str
) -> None:
    data = _base()
    mutate(data)
    _write(tmp_path, "mua_ban_hang_hoa", data)
    with pytest.raises(RuleLoadError) as exc:
        YamlChecklists.load(tmp_path, codes)
    assert any(field in e for e in exc.value.errors), exc.value.errors
    assert all("mua_ban_hang_hoa.yaml" in e for e in exc.value.errors)


def test_errors_gathered_across_files(codes: Codes, tmp_path: Path) -> None:
    a = _base()
    _item(a, topic="chu_de_la")
    _write(tmp_path, "mua_ban_hang_hoa", a)
    b = _base()
    b["contract_type"] = "dich_vu"
    _write(tmp_path, "lao_dong", b)
    with pytest.raises(RuleLoadError) as exc:
        YamlChecklists.load(tmp_path, codes)
    text = "\n".join(exc.value.errors)
    assert "mua_ban_hang_hoa.yaml" in text
    assert "lao_dong.yaml" in text


def test_nfc_applied(codes: Codes, tmp_path: Path) -> None:
    import unicodedata

    data = _base()
    _item(data, title=unicodedata.normalize("NFD", "Bảo hành"))
    _write(tmp_path, "mua_ban_hang_hoa", data)
    items = YamlChecklists.load(tmp_path, codes).get("mua_ban_hang_hoa", "ben_mua", ON)
    assert items[0].title == unicodedata.normalize("NFC", "Bảo hành")


def test_repo_checklists_loaded_for_all_three_types(codes: Codes) -> None:
    repo_checklists = Path(__file__).resolve().parents[2] / "checklists"
    loaded = YamlChecklists.load(repo_checklists, codes)
    for role in ("ben_ban", "ben_mua"):
        topics = _topics(loaded.get("mua_ban_hang_hoa", role, ON))
        assert "bat_kha_khang" in topics
        assert "luat_ap_dung" in topics
    assert "luat_ap_dung" in _topics(loaded.get("dich_vu", "ben_su_dung_dich_vu", ON))
    assert "bao_mat" in _topics(loaded.get("lao_dong", "nguoi_su_dung_lao_dong", ON))
    assert "bao_mat" not in _topics(loaded.get("lao_dong", "nguoi_lao_dong", ON))
    # khieu_nai hết hiệu lực sau 2027-06-30 theo mốc cắt Luật Thương mại trong kho.
    assert "khieu_nai" in _topics(loaded.get("mua_ban_hang_hoa", "ben_mua", date(2027, 6, 30)))
    assert "khieu_nai" not in _topics(loaded.get("mua_ban_hang_hoa", "ben_mua", date(2027, 7, 1)))
