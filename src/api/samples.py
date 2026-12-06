"""Danh mục hợp đồng mẫu từ `samples/samples.yaml`."""

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Sample:
    id: str
    label: str
    file: Path
    mime: str
    default_role: str


class SampleCatalog:
    def __init__(self, samples: list[Sample]) -> None:
        self._by_id = {s.id: s for s in samples}

    @classmethod
    def load(cls, path: Path) -> "SampleCatalog":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(
            [
                Sample(
                    id=str(e["id"]),
                    label=str(e["label"]),
                    file=Path(e["file"]),
                    mime=str(e["mime"]),
                    default_role=str(e.get("default_role", "auto")),
                )
                for e in raw.get("samples", [])
            ]
        )

    def list(self) -> list[dict[str, str]]:
        return [{"id": s.id, "label": s.label} for s in self._by_id.values()]

    def get(self, sample_id: str) -> Sample | None:
        return self._by_id.get(sample_id)
