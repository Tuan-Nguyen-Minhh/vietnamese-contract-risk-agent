"""Danh sách mã loại hợp đồng và mã chủ đề điều khoản, đọc từ `rules/codes.yaml`."""

from pathlib import Path

import yaml
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
CODES_PATH = REPO_ROOT / "rules" / "codes.yaml"


class Codes(BaseModel):
    """Mã → nhãn tiếng Việt."""

    contract_types: dict[str, str]
    clause_topics: dict[str, str]


def load_codes(path: Path = CODES_PATH) -> Codes:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Codes.model_validate(data)
