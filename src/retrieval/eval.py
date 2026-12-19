"""Bộ đo retrieval (spec kho luật §11): câu hỏi, chỉ số, chạy ba chế độ x các bộ tách từ.

Truy vấn chỉ nằm trong bộ nhớ của lần chạy; không vào log, trace hay file kết quả.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, field_validator

from src.domain.codes import load_codes
from src.guardrails.text import nfc
from src.retrieval.hybrid import HybridLawStore, SearchMode
from src.retrieval.store import normalize_article, normalize_law

DEFAULT_ON_DATE = date(2026, 9, 15)
TOP_K = 10
UNAVAILABLE = "unavailable"


class LawRef(BaseModel):
    law: str
    article: str


_VALID_GROUPS: frozenset[str] = frozenset(f"{p}{i}" for p in "LB" for i in range(1, 6))


@lru_cache(maxsize=1)
def _valid_contract_types() -> frozenset[str]:
    return frozenset(load_codes().contract_types)


class EvalQuery(BaseModel):
    id: str
    query: str
    style: Literal["clause", "legal"]
    on_date: date
    group: str | None = None
    expected: list[LawRef] = []
    must_not: list[LawRef] = []
    cross_doc: bool = False
    contract_type: str | None = None
    status: Literal["draft", "reviewed", "rejected"] = "draft"
    reviewed_by: str | None = None

    @field_validator("group")
    @classmethod
    def _validate_group(cls, value: str | None) -> str | None:
        if value is not None and value not in _VALID_GROUPS:
            valid = ", ".join(sorted(_VALID_GROUPS))
            raise ValueError(f"group {value!r} không hợp lệ ({valid})")
        return value

    @field_validator("contract_type")
    @classmethod
    def _validate_contract_type(cls, value: str | None) -> str | None:
        if value is not None and value not in _valid_contract_types():
            valid = ", ".join(sorted(_valid_contract_types()))
            raise ValueError(f"contract_type {value!r} không có trong rules/codes.yaml ({valid})")
        return value


def load_queries(path: Path) -> list[EvalQuery]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or []
    return [EvalQuery.model_validate(item) for item in data]


def save_queries(path: Path, queries: list[EvalQuery]) -> None:
    items = [q.model_dump(mode="python") for q in queries]
    with path.open("w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(items, f, allow_unicode=True, sort_keys=False)


def scored(qs: list[EvalQuery]) -> list[EvalQuery]:
    return [q for q in qs if q.status == "reviewed"]


def _key(ref: LawRef) -> tuple[str, str]:
    return normalize_law(nfc(ref.law)), normalize_article(nfc(ref.article))


def recall_at(hits: list[LawRef], expected: list[LawRef], k: int) -> float | None:
    if not expected:
        return None
    top = {_key(h) for h in hits[:k]}
    return sum(1 for e in expected if _key(e) in top) / len(expected)


def mrr(hits: list[LawRef], expected: list[LawRef]) -> float | None:
    if not expected:
        return None
    wanted = {_key(e) for e in expected}
    for rank, h in enumerate(hits, start=1):
        if _key(h) in wanted:
            return 1.0 / rank
    return 0.0


def must_not_violations(hits: list[LawRef], must_not: list[LawRef]) -> int:
    banned = {_key(m) for m in must_not}
    return sum(1 for h in hits if _key(h) in banned)


def coverage(qs: list[EvalQuery], laws: list[str]) -> dict[str, int]:
    """Số câu `reviewed` theo văn bản của điều mong đợi đầu tiên (hoặc `must_not` đầu tiên)."""
    counts = Counter(_law_of(q) for q in scored(qs))
    return {law: counts.get(normalize_law(law), 0) for law in laws}


def _law_of(q: EvalQuery) -> str:
    refs = q.expected or q.must_not
    return _key(refs[0])[0] if refs else ""


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _p95(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def _summary(rows: list[tuple[str, float | None, float | None, float | None]]) -> dict[str, Any]:
    return {
        "recall@5": _mean([r[1] for r in rows if r[1] is not None]),
        "recall@10": _mean([r[2] for r in rows if r[2] is not None]),
        "mrr": _mean([r[3] for r in rows if r[3] is not None]),
        "n": len(rows),
    }


_EXPECTED_TRACE_MODE = {"bm25": "bm25_only", "dense": "dense_only", "hybrid": "hybrid"}
VALID_MODES: tuple[SearchMode, ...] = ("bm25", "dense", "hybrid")
INVALID = "invalid"


def _degraded(records: list[dict[str, Any]], mode: SearchMode) -> int:
    """Số lần tìm có `fallback_reason` hoặc chạy khác chế độ đã yêu cầu (lùi về nhánh khác)."""
    want = _EXPECTED_TRACE_MODE[mode]
    n = 0
    for r in records:
        if r.get("kind") != "retrieval_search":
            continue
        reason = r.get("fallback_reason")
        if mode == "dense" and reason == "tokenizer_unavailable":
            reason = None  # dense không dùng bộ tách từ
        if reason is not None or r.get("mode") != want or not r.get("ok", True):
            n += 1
    return n


async def _run_combo(
    store: HybridLawStore,
    queries: list[EvalQuery],
    mode: SearchMode,
    prefer_laws_fn: Callable[[EvalQuery], list[str] | None] | None = None,
) -> dict[str, Any] | str:
    records: list[dict[str, Any]] = getattr(store.trace, "records", [])
    start = len(records)
    rows: list[tuple[str, float | None, float | None, float | None]] = []
    violations = 0
    for q in queries:
        if prefer_laws_fn is None:
            found = await store.search(q.query, q.on_date, TOP_K)
        else:
            prefer = prefer_laws_fn(q)
            found = await store.search(q.query, q.on_date, TOP_K, prefer_laws=prefer or None)
        hits = [LawRef(law=h.law, article=h.article) for h in found]
        rows.append(
            (
                _law_of(q),
                recall_at(hits, q.expected, 5),
                recall_at(hits, q.expected, 10),
                mrr(hits, q.expected),
            )
        )
        violations += must_not_violations(hits, q.must_not)
    window = records[start:]
    degraded = _degraded(window, mode)
    if degraded:
        return INVALID  # số liệu của lần chạy bị lùi nhánh không phản ánh chế độ đã yêu cầu
    latencies = [
        float(r["dense_latency_ms"])
        for r in window
        if r.get("kind") == "retrieval_search" and r.get("mode") in ("hybrid", "dense_only")
    ]
    by_law = {
        law: _summary([r for r in rows if r[0] == law]) for law in sorted({r[0] for r in rows})
    }
    return {
        **_summary(rows),
        "must_not_violations": violations,
        "degraded": degraded,
        "dense_latency_ms_mean": _mean(latencies),
        "dense_latency_ms_p95": _p95(latencies),
        "by_law": by_law,
    }


async def run_eval(
    queries: list[EvalQuery],
    make_store: Callable[[SearchMode, str], HybridLawStore],
    modes: tuple[SearchMode, ...] = VALID_MODES,
    tokenizers: tuple[str, ...] = ("syllable_bigram", "pyvi", "underthesea"),
    prefer_laws_fn: Callable[[EvalQuery], list[str] | None] | None = None,
) -> dict[str, Any]:
    """Khóa `"<mode>|<tokenizer>"`. Chế độ `dense` không dùng bộ tách từ nên chạy một lần
    (bộ đầu tiên) rồi dùng lại cho các bộ còn lại; bộ tách từ thiếu gói thì ghi `"unavailable"`;
    tổ hợp có lần tìm bị lùi nhánh (embedding lỗi, kho thiếu dense) thì ghi `"invalid"`."""
    for m in modes:
        if m not in VALID_MODES:
            raise ValueError(f"Chế độ không hợp lệ: {m!r}")
    qs = scored(queries)
    results: dict[str, Any] = {}
    dense_result: dict[str, Any] | str | None = None
    for mode in modes:
        for tok in tokenizers:
            if mode == "dense" and dense_result is not None:
                results[f"{mode}|{tok}"] = dense_result
                continue
            store = make_store(mode, tok)
            await store.start()
            if mode != "dense" and not store.bm25_available:
                results[f"{mode}|{tok}"] = UNAVAILABLE
                continue
            res = await _run_combo(store, qs, mode, prefer_laws_fn=prefer_laws_fn)
            results[f"{mode}|{tok}"] = res
            if mode == "dense":
                dense_result = res
    return results
