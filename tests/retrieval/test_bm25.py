"""BM25 tự cài, chỉ mục gọn bằng array (spec §8.3)."""

import array
import random
import time
import tracemalloc

import pytest

from src.retrieval.bm25 import BM25Index

DOCS = [
    ("d1", ["hợp", "đồng", "mua", "bán", "hợp", "đồng"]),
    ("d2", ["hợp", "đồng", "thuê", "nhà"]),
    ("d3", ["hợp", "đồng", "phạt", "vi", "phạm", "hiếm"]),
]


def test_rare_term_ranks_first() -> None:
    idx = BM25Index.build(DOCS)
    res = idx.search(["hiếm"], None, 10)
    assert [i for i, _ in res] == ["d3"]
    res = idx.search(["hợp", "hiếm"], None, 10)
    assert res[0][0] == "d3"
    assert all(s > 0 for _, s in res)


def test_allowed_filters_ids() -> None:
    idx = BM25Index.build(DOCS)
    res = idx.search(["hợp", "đồng"], {"d1", "d2"}, 10)
    ids = [i for i, _ in res]
    assert "d3" not in ids and set(ids) == {"d1", "d2"}


def test_unknown_tokens_return_empty() -> None:
    idx = BM25Index.build(DOCS)
    assert idx.search(["xyz", "abc"], None, 10) == []
    assert idx.search(["hợp"], set(), 10) == []


def test_limit_and_ordering() -> None:
    idx = BM25Index.build(DOCS)
    res = idx.search(["hợp", "đồng"], None, 2)
    assert len(res) == 2
    assert res[0][1] >= res[1][1]


def test_postings_are_compact_arrays() -> None:
    idx = BM25Index.build(DOCS)
    ids, tfs = idx._postings["hợp"]
    assert isinstance(ids, array.array) and ids.typecode == "I"
    assert isinstance(tfs, array.array) and tfs.typecode == "H"
    assert isinstance(idx._lengths, array.array)


@pytest.mark.slow
def test_big_corpus_build_time_and_memory() -> None:
    rng = random.Random(1234)
    vocab = [f"t{i}" for i in range(30_000)]
    docs = [(f"c{i}", rng.choices(vocab, k=120)) for i in range(15_000)]

    start = time.perf_counter()
    idx = BM25Index.build(docs)
    elapsed = time.perf_counter() - start
    assert elapsed < 3.0, f"build {elapsed:.2f}s"
    assert idx.search(["t1", "t2"], None, 5)
    del idx

    tracemalloc.start()
    before = tracemalloc.take_snapshot()
    idx = BM25Index.build(docs)
    current, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del before
    assert current < 64 * 1024 * 1024, f"{current / 1e6:.1f} MB"
    assert idx.search(["t1"], None, 1)
