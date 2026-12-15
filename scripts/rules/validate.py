"""Kiểm tra `rules/` và `checklists/`: `uv run python scripts/rules/validate.py [--strict]`.

In mỗi phát hiện một dòng `LEVEL path code: message`; thoát mã 1 khi có `ERROR`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.domain.codes import CODES_PATH, load_codes  # noqa: E402
from src.rules_engine.validate import validate_all  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra quy tắc và checklist.")
    parser.add_argument(
        "--strict", action="store_true", help="cảnh báo thành lỗi; đòi review.sources"
    )
    parser.add_argument("--rules-dir", type=Path, default=_REPO_ROOT / "rules")
    parser.add_argument("--checklists-dir", type=Path, default=_REPO_ROOT / "checklists")
    parser.add_argument("--laws-dir", type=Path, default=_REPO_ROOT / "laws")
    args = parser.parse_args(argv)

    # Console Windows mặc định không phải UTF-8; tiếng Việt có dấu sẽ lỗi nếu không đổi.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")

    codes_path = args.rules_dir / "codes.yaml"
    issues = validate_all(
        rules_dir=args.rules_dir,
        checklists_dir=args.checklists_dir,
        codes=load_codes(codes_path if codes_path.exists() else CODES_PATH),
        laws_dir=args.laws_dir,
        strict=args.strict,
    )
    for issue in issues:
        print(issue.format())
    return 1 if any(i.level == "error" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
