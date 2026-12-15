"""BM25 tự cài, chỉ mục ngược gọn bằng `array` (spec kho luật §8.3).

Mỗi từ giữ hai `array.array` (id đoạn `"I"`, tần suất `"H"`); không dict hay tuple cho từng posting.
"""

from __future__ import annotations

import math
from array import array
from collections import Counter

_TF_MAX = 65535


class BM25Index:
    def __init__(
        self,
        ids: list[str],
        postings: dict[str, tuple[array[int], array[int]]],
        lengths: array[int],
        k1: float,
        b: float,
    ) -> None:
        self._ids = ids
        self._index = {cid: i for i, cid in enumerate(ids)}
        self._postings = postings
        self._lengths = lengths
        self._k1 = k1
        self._b = b
        self._avgdl = (sum(lengths) / len(lengths)) if len(lengths) else 0.0

    @classmethod
    def build(
        cls, docs: list[tuple[str, list[str]]], k1: float = 1.5, b: float = 0.75
    ) -> BM25Index:
        ids: list[str] = []
        lengths: array[int] = array("I")
        postings: dict[str, tuple[array[int], array[int]]] = {}
        for n, (cid, tokens) in enumerate(docs):
            ids.append(cid)
            lengths.append(len(tokens))
            for term, tf in Counter(tokens).items():
                try:
                    doc_ids, doc_tfs = postings[term]
                except KeyError:
                    doc_ids, doc_tfs = postings[term] = (array("I"), array("H"))
                doc_ids.append(n)
                doc_tfs.append(tf if tf < _TF_MAX else _TF_MAX)
        return cls(ids, postings, lengths, k1, b)

    def search(
        self, tokens: list[str], allowed: set[str] | None, limit: int
    ) -> list[tuple[str, float]]:
        n_docs = len(self._ids)
        if n_docs == 0 or limit <= 0:
            return []
        allowed_ints: set[int] | None = None
        if allowed is not None:
            allowed_ints = {self._index[c] for c in allowed if c in self._index}
            if not allowed_ints:
                return []
        scores: dict[int, float] = {}
        for term in dict.fromkeys(tokens):
            entry = self._postings.get(term)
            if entry is None:
                continue
            doc_ids, tfs = entry
            df = len(doc_ids)
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            for doc, tf in zip(doc_ids, tfs, strict=True):
                if allowed_ints is not None and doc not in allowed_ints:
                    continue
                norm = 1.0 - self._b + self._b * self._lengths[doc] / self._avgdl
                scores[doc] = scores.get(doc, 0.0) + idf * tf * (self._k1 + 1.0) / (
                    tf + self._k1 * norm
                )
        ranked = sorted(((d, s) for d, s in scores.items() if s > 0), key=lambda x: (-x[1], x[0]))
        return [(self._ids[d], s) for d, s in ranked[:limit]]
