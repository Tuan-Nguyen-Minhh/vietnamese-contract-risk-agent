"""Kiểm cấu hình triển khai (Dockerfile, `.env.example`, nạp `rules/` & `checklists/` thật)."""

from __future__ import annotations

import shlex
from datetime import date
from pathlib import Path

import yaml

from src.api.settings import Settings
from src.rules_engine.checklists import YamlChecklists
from src.rules_engine.engine import YamlRulesEngine
from src.runs.deps import load_assets

REPO_ROOT = Path(__file__).resolve().parents[2]


def _parse_dockerfile(path: Path) -> tuple[list[str], dict[str, str]]:
    """Đọc `Dockerfile`, trả về danh sách nguồn `COPY` (từ build context) và bảng `ENV`."""
    raw_lines = path.read_text(encoding="utf-8").splitlines()
    instructions: list[str] = []
    buf = ""
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            buf += stripped[:-1] + " "
        else:
            instructions.append((buf + stripped).strip())
            buf = ""
    if buf.strip():
        instructions.append(buf.strip())

    copy_sources: list[str] = []
    env_vars: dict[str, str] = {}
    for instr in instructions:
        verb, _, rest = instr.partition(" ")
        upper = verb.upper()
        if upper == "COPY":
            tokens = shlex.split(rest)
            if any(t.startswith("--from=") for t in tokens):
                continue
            args = [t for t in tokens if not t.startswith("--")]
            if len(args) >= 2:
                copy_sources.extend(args[:-1])
        elif upper == "ENV":
            tokens = shlex.split(rest)
            if any("=" in t for t in tokens):
                for tok in tokens:
                    key, sep, val = tok.partition("=")
                    if sep:
                        env_vars[key] = val
            elif len(tokens) >= 2:
                env_vars[tokens[0]] = " ".join(tokens[1:])
    return copy_sources, env_vars


def _parse_env_example(path: Path) -> dict[str, str]:
    """Đọc `.env.example`, bỏ dòng trống và chú thích, trả về map `KEY -> VALUE`."""
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        assert sep == "=", f"Dòng không hợp lệ trong .env.example: {line!r}"
        entries[key.strip()] = value.strip()
    return entries


def test_dockerfile_copies_real_assets_and_sets_production_env() -> None:
    copy_sources, env_vars = _parse_dockerfile(REPO_ROOT / "Dockerfile")

    required_copies = {
        "src/",
        "samples/",
        "rules/",
        "checklists/",
        "migrations/",
        "alembic.ini",
        "config/llm.example.yaml",
    }
    missing = required_copies - set(copy_sources)
    assert not missing, f"Dockerfile thiếu COPY: {sorted(missing)}"

    for src in copy_sources:
        assert src not in {".", "./"}, "Dockerfile phải COPY tường minh từng thư mục, không COPY ."
        normalized = src
        while normalized.startswith("./"):
            normalized = normalized[2:]
        assert not normalized.startswith("tests/fixtures"), (
            f"Dockerfile không được đóng gói fixture test: {src!r}"
        )
        name = Path(normalized).name
        assert name != ".env" and not name.startswith(".env."), (
            f"Dockerfile không được đóng gói file bí mật .env: {src!r}"
        )

    assert env_vars.get("RULES_PATH") == "rules"
    assert env_vars.get("CHECKLISTS_PATH") == "checklists"
    assert env_vars.get("LLM_CONFIG_PATH") == "config/llm.example.yaml"


def test_load_assets_loads_real_yaml_rules_and_checklists() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        rules_path=Path("rules"),
        checklists_path=Path("checklists"),
    )
    assets = load_assets(settings)

    assert isinstance(assets.rules, YamlRulesEngine)
    assert len(assets.rules.rules) > 0

    assert isinstance(assets.checklists, YamlChecklists)
    sample_date = date(2026, 6, 1)
    assert len(assets.checklists.get("mua_ban_hang_hoa", "ben_mua", sample_date)) > 0
    assert len(assets.checklists.get("dich_vu", "ben_su_dung_dich_vu", sample_date)) > 0
    assert len(assets.checklists.get("lao_dong", "nguoi_lao_dong", sample_date)) > 0


def test_env_example_defines_all_key_deployment_variables() -> None:
    env_vars = _parse_env_example(REPO_ROOT / ".env.example")

    required_keys = (
        "DATABASE_URL",
        "FRONTEND_ORIGIN",
        "IP_HASH_SECRET",
        "RULES_PATH",
        "CHECKLISTS_PATH",
        "UPLOADS_PER_IP_PER_DAY",
        "UPLOADS_GLOBAL_PER_DAY",
        "REQUESTS_PER_IP_PER_MINUTE",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
    )
    missing = [key for key in required_keys if not env_vars.get(key)]
    assert not missing, f".env.example thiếu biến hoặc để trống: {missing}"

    assert env_vars["RULES_PATH"] == "rules"
    assert env_vars["CHECKLISTS_PATH"] == "checklists"
    assert env_vars["UPLOADS_PER_IP_PER_DAY"] == "10"
    assert env_vars["UPLOADS_GLOBAL_PER_DAY"] == "50"
    assert env_vars["REQUESTS_PER_IP_PER_MINUTE"] == "180"


def test_render_blueprint_matches_production_requirements() -> None:
    raw = yaml.safe_load((REPO_ROOT / "render.yaml").read_text(encoding="utf-8"))
    services = raw["services"]
    assert len(services) == 1
    svc = services[0]
    assert svc["type"] == "web"
    assert svc["runtime"] == "docker"
    assert svc["plan"] == "free"
    assert svc["healthCheckPath"] == "/api/health"

    env_by_key = {item["key"]: item for item in svc["envVars"]}
    assert env_by_key["RULES_PATH"]["value"] == "rules"
    assert env_by_key["CHECKLISTS_PATH"]["value"] == "checklists"
    assert env_by_key["TRUST_PROXY"]["value"] == "true"
    assert env_by_key["FRONTEND_ORIGIN"]["value"] == "https://vietnamese-contract-risk.pages.dev"
    assert env_by_key["IP_HASH_SECRET"].get("generateValue") is True
    for secret_key in ("DATABASE_URL", "CLOUDFLARE_API_TOKEN", "GROQ_API_KEY"):
        assert env_by_key[secret_key].get("sync") is False
        assert "value" not in env_by_key[secret_key]
