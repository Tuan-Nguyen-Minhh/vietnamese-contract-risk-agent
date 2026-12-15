"""So khớp số hiệu văn bản trong một đoạn chữ, theo ranh giới token."""

from __future__ import annotations

import re

_LAW_NUMBER = re.compile(r"\d+/\d{4}/[\w-]+")


def mentions_law(text: str, number: str) -> bool:
    """`number` xuất hiện trọn vẹn trong `text` (không dính vào số hiệu dài hơn)."""
    pattern = rf"(?<![\w/]){re.escape(number)}(?![\w/])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def extract_law_number(entry: str) -> str:
    """Lấy số hiệu từ một mục có thể kèm chữ xung quanh; không thấy thì trả nguyên mục."""
    m = _LAW_NUMBER.search(entry)
    return m.group(0) if m else entry.strip()
