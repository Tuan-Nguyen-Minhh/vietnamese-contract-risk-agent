"""Gộp xếp hạng (RRF) và gộp điểm đoạn thành điểm điều."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from src.retrieval.store import normalize_law


class ChunkKey(Protocol):
    """Phần của đoạn mà `aggregate_articles` cần (`Chunk` và `ChunkRow` đều thỏa)."""

    @property
    def law(self) -> str: ...

    @property
    def article(self) -> str: ...


def rrf(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion: điểm = tổng 1/(k + hạng), hạng từ 1."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


def aggregate_articles(
    chunk_scores: dict[str, float],
    chunk_meta: Mapping[str, ChunkKey],
    prefer_laws: list[str] | None,
    prefer_bonus: float,
) -> list[tuple[tuple[str, str], float, str]]:
    """Điểm điều = điểm đoạn cao nhất (+ bonus nếu luật được ưu tiên); xếp giảm dần."""
    best: dict[tuple[str, str], tuple[float, str]] = {}
    for cid, score in chunk_scores.items():
        meta = chunk_meta[cid]
        key = (meta.law, meta.article)
        if key not in best or score > best[key][0]:
            best[key] = (score, cid)
    preferred = {normalize_law(x) for x in prefer_laws or []}
    out = [
        (key, score + (prefer_bonus if normalize_law(key[0]) in preferred else 0.0), cid)
        for key, (score, cid) in best.items()
    ]
    out.sort(key=lambda r: (-r[1], r[0]))
    return out
