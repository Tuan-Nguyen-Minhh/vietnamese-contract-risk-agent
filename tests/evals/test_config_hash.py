"""Test `config_parts`/`make_eval_id` của bộ chạy eval (plan eval Task 7)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from src.evals.config_hash import config_parts, make_eval_id
from src.evals.dataset import ContractCase, Frame, Manifest, PartySpec
from src.prompts.loader import PromptSet

TODAY = date(2026, 12, 9)

_LLM_YAML = """\
providers:
  - name: fake1
    family: fam1
    base_url: "https://example.invalid/v1"
    model: "model-x"
    api_key_env: "FAKE1_API_KEY"
    supports_tools: true
    supports_json: true
    rpm: 60
    rpd: 1000
    trains_on_data: false
routes:
  b1.metadata: ["fake1"]
  b3.loop: ["fake1"]
"""


def _llm_cfg(tmp_path: Path) -> Path:
    path = tmp_path / "llm.yaml"
    path.write_text(_LLM_YAML, encoding="utf-8")
    return path


def _case(contract_id: str = "tst-01") -> ContractCase:
    manifest = Manifest(
        id=contract_id,
        split="dev",
        kind="seeded",
        contract_type="mua_ban_hang_hoa",
        run_role="ben_mua",
        signed_date=date(2026, 9, 15),
        upload_date=date(2026, 10, 1),
        frame=Frame(kind="llm_frame", ref="Khung thử nghiệm"),
        parties=[PartySpec(key="B", role_code="ben_mua")],
        labels=[],
    )
    return ContractCase(
        manifest=manifest, dir=Path("."), text="", input_path=Path("contract.txt")
    )


def _promptset(tmp_path: Path, version: int = 1) -> PromptSet:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    (prompts_dir / "base.md").write_text(
        f"---\nid: base\nversion: {version}\n---\nNội dung giả.\n", encoding="utf-8"
    )
    return PromptSet.load(prompts_dir)


def _parts(tmp_path: Path, *, version: int = 1) -> dict[str, object]:
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    laws_dir = tmp_path / "laws"
    laws_dir.mkdir(parents=True, exist_ok=True)
    return config_parts(
        cases=[_case()],
        repeats=2,
        llm_cfg_path=_llm_cfg(tmp_path),
        prompts=_promptset(tmp_path, version=version),
        rules_dir=rules_dir,
        laws_dir=laws_dir,
    )


def test_make_eval_id_stable_regardless_of_key_order() -> None:
    parts_a = {"repeats": 2, "prompt_versions": {"base": 1, "b1": 3}, "contracts": ["tst-01"]}
    parts_b = {"contracts": ["tst-01"], "prompt_versions": {"b1": 3, "base": 1}, "repeats": 2}

    assert make_eval_id(parts_a, TODAY) == make_eval_id(parts_b, TODAY)
    assert make_eval_id(parts_a, TODAY).startswith("2026-12-09-")


def test_make_eval_id_changes_when_prompt_version_changes() -> None:
    parts_a = {"prompt_versions": {"base": 1}}
    parts_b = {"prompt_versions": {"base": 2}}

    assert make_eval_id(parts_a, TODAY) != make_eval_id(parts_b, TODAY)


def test_config_parts_contains_versions_routes_contracts_and_hashes(tmp_path: Path) -> None:
    parts = _parts(tmp_path, version=3)

    assert parts["prompt_versions"] == {"base": 3}
    assert parts["routes"] == {
        "b1.metadata": ["fake1/model-x"],
        "b3.loop": ["fake1/model-x"],
    }
    assert parts["contracts"] == ["tst-01"]
    assert parts["repeats"] == 2
    git_sha = str(parts["git_sha"])
    assert git_sha == git_sha.strip() and git_sha
    assert len(str(parts["rules_hash"])) == 64
    assert len(str(parts["corpus_hash"])) == 64


def test_config_parts_prompt_version_changes_eval_id(tmp_path: Path) -> None:
    assert make_eval_id(_parts(tmp_path, version=1), TODAY) != make_eval_id(
        _parts(tmp_path, version=2), TODAY
    )


def test_rules_hash_ignores_crlf_but_changes_with_content(tmp_path: Path) -> None:
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    target = rules_dir / "a.yaml"

    def _hash() -> str:
        return str(_parts(tmp_path)["rules_hash"])

    target.write_bytes(b"key: value\r\n")
    first = _hash()
    target.write_bytes(b"key: value\n")
    assert _hash() == first
    target.write_bytes(b"key: value2\n")
    assert _hash() != first
