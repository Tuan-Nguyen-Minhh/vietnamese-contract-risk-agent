"""Định danh cấu hình của một đợt eval (plan eval Task 7).

`config_parts` gom các thành phần quyết định kết quả đợt chạy: mã nguồn
(git SHA), phiên bản prompt, hash quy tắc và kho luật, định tuyến LLM,
danh sách hợp đồng và số lượt lặp. `make_eval_id` băm các thành phần đó
thành thư mục `runs/<eval_id>/` ổn định, không phụ thuộc thứ tự khóa.

`corpus_hash` ở đây là giá trị của `src.retrieval.corpus.corpus_hash` trên
`laws/` — đúng giá trị được đồng bộ vào `law_index_meta.corpus_hash` khi
nạp kho luật. Đọc trực tiếp bảng đó cần truy vấn async trong khi
`config_parts` là hàm đồng bộ chạy trong vòng lặp async của bộ chạy, nên
dùng giá trị tương đương tính từ thư mục; giá trị khác truyền qua
`db_corpus_hash`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from src.evals.dataset import ContractCase
from src.llm.config import load_llm_config
from src.prompts.loader import PromptSet
from src.retrieval.corpus import corpus_hash

FALLBACK_LLM_CONFIG = Path("config/llm.example.yaml")


def _git_sha() -> str:
    """`git rev-parse HEAD`, thêm `-dirty` khi cây làm việc khác bản đã commit."""
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = rev.stdout.strip()
    if rev.returncode != 0 or not sha:
        return "unknown"
    try:
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return sha
    if status.returncode == 0 and status.stdout.strip():
        return f"{sha}-dirty"
    return sha


def _rules_hash(rules_dir: Path) -> str:
    """SHA-256 nội dung `rules/**/*.yaml` sắp theo đường dẫn, CRLF chuẩn hóa về LF."""
    h = hashlib.sha256()
    for path in sorted(rules_dir.rglob("*.yaml")):
        h.update(path.relative_to(rules_dir).as_posix().encode("utf-8") + b"\0")
        h.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def _routes(llm_cfg_path: Path) -> dict[str, list[str]]:
    path = llm_cfg_path if llm_cfg_path.exists() else FALLBACK_LLM_CONFIG
    cfg = load_llm_config(path)
    by_name = {p.name: p for p in cfg.providers}
    return {
        purpose: [f"{name}/{by_name[name].model}" for name in names]
        for purpose, names in sorted(cfg.routes.items())
    }


def config_parts(
    *,
    cases: list[ContractCase],
    repeats: int,
    llm_cfg_path: Path,
    prompts: PromptSet | None = None,
    rules_dir: Path = Path("rules"),
    laws_dir: Path = Path("laws"),
    db_corpus_hash: str | None = None,
) -> dict[str, Any]:
    """Các thành phần cấu hình quyết định một đợt eval; xem docstring module."""
    prompt_set = prompts if prompts is not None else PromptSet.load()
    return {
        "git_sha": _git_sha(),
        "prompt_versions": {
            prompt_id: prompt.version
            for prompt_id, prompt in sorted(prompt_set.prompts.items())
        },
        "rules_hash": _rules_hash(rules_dir),
        "corpus_hash": db_corpus_hash if db_corpus_hash is not None else corpus_hash(laws_dir),
        "routes": _routes(llm_cfg_path),
        "contracts": [case.manifest.id for case in cases],
        "repeats": repeats,
    }


def make_eval_id(parts: dict[str, Any], today: date) -> str:
    """`<ngày>-<6 ký tự đầu SHA-256 của config>`; ổn định với thứ tự khóa dict."""
    payload = json.dumps(parts, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:6]
    return f"{today.isoformat()}-{digest}"


__all__ = ["config_parts", "make_eval_id"]
