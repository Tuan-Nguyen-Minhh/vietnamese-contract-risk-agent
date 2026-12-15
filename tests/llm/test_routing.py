"""Tests for LLM routing logic."""

from pathlib import Path

import pytest

from src.llm.config import LLMConfig, ProviderConfig, load_llm_config
from src.llm.routing import candidates


def make_config() -> LLMConfig:
    """Create a test LLMConfig with multiple providers."""
    return LLMConfig(
        providers=[
            ProviderConfig(
                name="provider_a",
                base_url="https://api.a.com/v1",
                model="model-a",
                api_key_env="PROVIDER_A_KEY",
                supports_tools=True,
                supports_json=True,
                rpm=30,
                rpd=1000,
                trains_on_data=True,
                price_in_per_mtok=0.0,
                price_out_per_mtok=0.0,
                family="fam_a",
            ),
            ProviderConfig(
                name="provider_b",
                base_url="https://api.b.com/v1",
                model="model-b",
                api_key_env="PROVIDER_B_KEY",
                supports_tools=True,
                supports_json=True,
                rpm=20,
                rpd=500,
                trains_on_data=False,
                price_in_per_mtok=0.0,
                price_out_per_mtok=0.0,
                family="fam_b",
            ),
            ProviderConfig(
                name="provider_c",
                base_url="https://api.c.com/v1",
                model="model-c",
                api_key_env="PROVIDER_C_KEY",
                supports_tools=False,
                supports_json=True,
                rpm=10,
                rpd=100,
                trains_on_data=False,
                price_in_per_mtok=0.0,
                price_out_per_mtok=0.0,
                family="fam_c",
            ),
        ],
        routes={
            "b1.metadata": ["provider_a", "provider_b"],
            "b2.plan": ["provider_b", "provider_a"],
            "b3.loop": ["provider_b", "provider_a"],
            "b4.loop": ["provider_a", "provider_b"],
            "b5.critique": ["provider_a"],
            "qa.loop": ["provider_b"],
        },
        allow_training_providers_for_upload=False,
    )


def test_candidates_excludes_trains_on_data_for_upload():
    """Provider with trains_on_data=True should be excluded for upload origin."""
    cfg = make_config()
    result = candidates(cfg, "b1.metadata", need_tools=False, need_json=False, origin="upload")
    names = [p.name for p in result]
    assert "provider_a" not in names  # trains_on_data=True
    assert "provider_b" in names


def test_candidates_includes_trains_on_data_for_sample():
    """Provider with trains_on_data=True should be included for sample origin."""
    cfg = make_config()
    result = candidates(cfg, "b1.metadata", need_tools=False, need_json=False, origin="sample")
    names = [p.name for p in result]
    assert "provider_a" in names
    assert "provider_b" in names


def test_candidates_excludes_no_tools_provider_when_needed():
    """Provider with supports_tools=False should be excluded when need_tools=True."""
    cfg = make_config()
    result = candidates(cfg, "b1.metadata", need_tools=True, need_json=False, origin="sample")
    names = [p.name for p in result]
    assert "provider_c" not in names  # supports_tools=False
    assert "provider_a" in names
    assert "provider_b" in names


def test_candidates_preserves_route_order():
    """Order of providers should match routes[purpose] order."""
    cfg = make_config()
    result = candidates(cfg, "b2.plan", need_tools=False, need_json=False, origin="sample")
    names = [p.name for p in result]
    # b2.plan route is ["provider_b", "provider_a"]
    assert names == ["provider_b", "provider_a"]


def test_load_llm_config_rejects_unknown_provider_in_route():
    """load_llm_config should raise when route references unknown provider."""
    import tempfile
    from pathlib import Path

    import yaml

    config_data = {
        "providers": [
            {
                "name": "provider_a",
                "base_url": "https://api.a.com/v1",
                "model": "model-a",
                "api_key_env": "PROVIDER_A_KEY",
                "supports_tools": True,
                "supports_json": True,
                "rpm": 30,
                "rpd": 1000,
                "trains_on_data": True,
                "family": "fam_a",
            }
        ],
        "routes": {
            "b1.metadata": ["provider_a", "unknown_provider"],
        },
        "allow_training_providers_for_upload": False,
    }

    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False, encoding="utf-8") as f:
        yaml.safe_dump(config_data, f)
        path = Path(f.name)

    try:
        with pytest.raises(ValueError, match="unknown_provider"):
            load_llm_config(path)
    finally:
        path.unlink()


def test_candidates_allow_training_providers_for_upload_flag():
    """When allow_training_providers_for_upload=True, trains_on_data
    providers allowed for upload."""
    cfg = make_config()
    cfg.allow_training_providers_for_upload = True
    result = candidates(cfg, "b1.metadata", need_tools=False, need_json=False, origin="upload")
    names = [p.name for p in result]
    assert "provider_a" in names  # now allowed
    assert "provider_b" in names


def test_candidates_need_json_excludes_no_json_provider():
    """Provider with supports_json=False should be excluded when need_json=True."""
    cfg = make_config()
    # Modify provider_c to not support json
    cfg.providers[2].supports_json = False
    result = candidates(cfg, "b1.metadata", need_tools=False, need_json=True, origin="sample")
    names = [p.name for p in result]
    assert "provider_c" not in names


def test_candidates_empty_when_all_filtered():
    """Should return empty list when all providers filtered out."""
    cfg = LLMConfig(
        providers=[
            ProviderConfig(
                name="provider_a",
                base_url="https://api.a.com/v1",
                model="model-a",
                api_key_env="PROVIDER_A_KEY",
                supports_tools=False,
                supports_json=False,
                rpm=30,
                rpd=1000,
                trains_on_data=True,
                family="fam_a",
            )
        ],
        routes={"b1.metadata": ["provider_a"]},
        allow_training_providers_for_upload=False,
    )
    result = candidates(cfg, "b1.metadata", need_tools=True, need_json=True, origin="upload")
    assert result == []


# ---------------------------------------------------------------------------
# Plan eval Task 5: `family`, provider `paid`, `exclude_families`
# ---------------------------------------------------------------------------


def _judge_provider(name: str, family: str, *, paid: bool = False) -> ProviderConfig:
    return ProviderConfig(
        name=name,
        base_url="https://api.example.com/v1",
        model=f"model-{name}",
        api_key_env=f"{name.upper()}_KEY",
        supports_tools=True,
        supports_json=True,
        rpm=30,
        rpd=1000,
        trains_on_data=True,
        family=family,
        paid=paid,
    )


def _write_yaml(tmp_path, data: dict) -> Path:  # type: ignore[no-untyped-def]
    import yaml

    path = tmp_path / "llm.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _provider_dict(name: str, family: str, *, paid: bool = False) -> dict:
    data: dict = {
        "name": name,
        "base_url": "https://api.example.com/v1",
        "model": f"model-{name}",
        "api_key_env": f"{name.upper()}_KEY",
        "supports_tools": True,
        "supports_json": True,
        "rpm": 30,
        "rpd": 1000,
        "trains_on_data": True,
        "family": family,
    }
    if paid:
        data["paid"] = True
    return data


def test_paid_provider_rejected_outside_eval_judge(tmp_path: Path) -> None:
    """Provider trả phí trong route của agent -> `load_llm_config` ném (plan eval Task 5)."""
    path = _write_yaml(
        tmp_path,
        {
            "providers": [
                _provider_dict("free_a", "fam_a"),
                _provider_dict("paid_b", "fam_b", paid=True),
            ],
            "routes": {"b3.loop": ["paid_b", "free_a"], "eval.judge": ["paid_b"]},
        },
    )
    with pytest.raises(ValueError, match="paid_b"):
        load_llm_config(path)


def test_paid_provider_allowed_in_eval_judge(tmp_path: Path) -> None:
    """Provider trả phí chỉ trong `eval.judge` thì nạp được."""
    path = _write_yaml(
        tmp_path,
        {
            "providers": [
                _provider_dict("free_a", "fam_a"),
                _provider_dict("paid_b", "fam_b", paid=True),
            ],
            "routes": {"b3.loop": ["free_a"], "eval.judge": ["paid_b"]},
        },
    )
    cfg = load_llm_config(path)
    assert [p.name for p in cfg.providers if p.paid] == ["paid_b"]


def test_candidates_exclude_families() -> None:
    """`exclude_families` loại provider cùng họ (giám khảo khác họ với agent)."""
    cfg = LLMConfig(
        providers=[
            _judge_provider("free_a", "fam_a"),
            _judge_provider("paid_b", "fam_b", paid=True),
        ],
        routes={"eval.judge": ["free_a", "paid_b"]},
    )
    all_names = [
        p.name
        for p in candidates(
            cfg, "eval.judge", need_tools=False, need_json=False, origin="sample"
        )
    ]
    assert all_names == ["free_a", "paid_b"]
    filtered = [
        p.name
        for p in candidates(
            cfg,
            "eval.judge",
            need_tools=False,
            need_json=False,
            origin="sample",
            exclude_families={"fam_a"},
        )
    ]
    assert filtered == ["paid_b"]
