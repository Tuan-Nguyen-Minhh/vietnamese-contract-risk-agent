"""RRF và gộp đoạn thành điều."""

import pytest

from src.retrieval.chunking import Chunk
from src.retrieval.fusion import aggregate_articles, rrf


def _chunk(cid: str, law: str, art: str) -> Chunk:
    return Chunk(
        chunk_id=cid,
        version_id=f"{law}:{art}:2020-01-01",
        law=law,
        article=art,
        clause=None,
        embed_text="x",
        content_hash=cid,
    )


def test_rrf_sums_reciprocal_ranks() -> None:
    out = rrf([["a", "b"], ["b", "c"]])
    assert out["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert out["a"] == pytest.approx(1 / 61)
    assert out["c"] == pytest.approx(1 / 62)


def test_aggregate_takes_best_chunk_per_article() -> None:
    meta = {"c1": _chunk("c1", "L1", "2"), "c2": _chunk("c2", "L1", "2")}
    res = aggregate_articles({"c1": 0.3, "c2": 0.5}, meta, None, 0.0)
    assert res == [(("L1", "2"), 0.5, "c2")]


def test_prefer_laws_bonus_reorders_but_keeps_others() -> None:
    meta = {"a": _chunk("a", "LAW_A", "1"), "b": _chunk("b", "LAW_B", "1")}
    scores = {"a": 0.5, "b": 0.5 - 1 / 65 + 0.001}
    res = aggregate_articles(scores, meta, ["LAW_B"], 1 / 65)
    assert [r[0] for r in res] == [("LAW_B", "1"), ("LAW_A", "1")]
    assert res[0][1] == pytest.approx(scores["b"] + 1 / 65)
    assert res[1][1] == pytest.approx(0.5)


def test_prefer_laws_normalized() -> None:
    meta = {"a": _chunk("a", "01/2026/NĐ-TEST", "1"), "b": _chunk("b", "LAW_B", "1")}
    res = aggregate_articles({"a": 0.5, "b": 0.51}, meta, ["01/2026/nđ-test"], 1 / 65)
    assert res[0][0] == ("01/2026/NĐ-TEST", "1")
