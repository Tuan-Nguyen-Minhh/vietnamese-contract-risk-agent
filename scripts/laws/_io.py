"""Tiện ích dùng chung cho script `scripts/laws/`."""

from __future__ import annotations

import sys


def use_utf8_stdout() -> None:
    """Windows mặc định charmap khi stdout bị chuyển hướng; ép UTF-8 để in tiếng Việt."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
