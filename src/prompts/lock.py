"""Khóa version prompt (`src/prompts/versions.lock`).

`python -m src.prompts.lock` ghi lại lock `{id: {"version": int, "sha256": str}}`
cho mọi prompt trong `src/prompts/`. `check_lock` (loader) dùng để test nội dung
không được đổi mà không tăng `version` (spec §11).
"""

import json
from pathlib import Path

from src.prompts.loader import PROMPTS_DIR, PromptSet, check_lock

__all__ = ["check_lock", "main", "write_lock"]

LOCK_FILENAME = "versions.lock"


def write_lock(ps: PromptSet, lock_path: Path) -> None:
    """Ghi lock cho mọi prompt trong `ps` (id → version + sha256 nội dung)."""
    lock = {
        prompt_id: {"version": prompt.version, "sha256": prompt.sha256}
        for prompt_id, prompt in sorted(ps.prompts.items())
    }
    lock_path.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    ps = PromptSet.load(PROMPTS_DIR)
    write_lock(ps, PROMPTS_DIR / LOCK_FILENAME)


if __name__ == "__main__":
    main()
