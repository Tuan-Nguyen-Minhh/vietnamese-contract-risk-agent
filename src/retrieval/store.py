"""Kho luật: `LawStore` Protocol, `Article`/`ArticleHit`, `InMemoryLawStore`, chuẩn hóa số hiệu.

Spec agent §9.3 (plan agent Task 8): chỉ trả điều luật có hiệu lực tại `on_date`.
`InMemoryLawStore` tìm kiếm bằng số từ trùng, chỉ dùng cho dev và test; khi chạy thật
`HybridLawStore` (spec kho luật) thay thế. Dữ liệu fixture là văn bản giả.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel

from src.guardrails.text import nfc

# ---------------------------------------------------------------------------
# Chuẩn hóa số hiệu văn bản / số điều
# ---------------------------------------------------------------------------

_ARTICLE_PREFIX_RE = re.compile(r"^điều\s*", re.IGNORECASE)
_WORD_RE = re.compile(r"\w+", re.UNICODE)

# `prefer_laws` không lọc cứng; cộng điểm nhỏ đóng vai trò tie-breaker (~4-5 hạng ở hybrid
# RRF k=60, không để hạng thấp của luật ưu tiên đè hạng #1 của luật chuyên ngành ngoài danh sách).
PREFER_BONUS: float = 0.002

_SNIPPET_CHARS = 240


def normalize_article(s: str) -> str:
    """Chuẩn hóa số điều: bỏ tiền tố "Điều"/"điều", khoảng trắng, dấu chấm cuối.

    `"Điều 301."` -> `"301"`, `" 301 "` -> `"301"`, `"Điều 2."` -> `"2"`.
    """
    s = nfc(s).strip()
    s = _ARTICLE_PREFIX_RE.sub("", s, count=1).strip()
    s = s.rstrip(".").strip()
    return s.lower()


def normalize_law(s: str) -> str:
    """Chuẩn hóa số hiệu văn bản: strip, NFC, viết hoa (`" 01/2026/test "` -> `"01/2026/TEST"`)."""
    return nfc(s).strip().upper()


# ---------------------------------------------------------------------------
# Kiểu dữ liệu
# ---------------------------------------------------------------------------


class ArticleHit(BaseModel):
    """Một kết quả tìm kiếm luật (không nhất thiết là toàn văn điều)."""

    law: str
    article: str
    label: str
    title: str
    snippet: str
    score: float


class Article(BaseModel):
    """Một điều luật đầy đủ, kèm khoảng hiệu lực."""

    law: str
    article: str
    label: str
    title: str
    text: str
    effective_from: date
    effective_to: date | None


class LawStore(Protocol):
    """Kho luật đã lọc hiệu lực (spec agent §9.3)."""

    async def search(
        self, query: str, on_date: date, k: int, prefer_laws: list[str] | None = None
    ) -> list[ArticleHit]:
        """Tìm điều luật liên quan, chỉ trả điều còn hiệu lực tại `on_date`."""
        ...

    async def get(self, law: str, article: str, on_date: date) -> Article | None:
        """Trả điều luật đã chuẩn hóa, `None` nếu không có hoặc không hiệu lực tại `on_date`."""
        ...


# ---------------------------------------------------------------------------
# InMemoryLawStore
# ---------------------------------------------------------------------------


def _nfc_str(value: Any) -> str:
    return nfc(str(value))


def _as_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"Không đọc được ngày: {value!r}")


def _valid_on(article: Article, on_date: date) -> bool:
    if article.effective_from > on_date:
        return False
    return article.effective_to is None or on_date <= article.effective_to


def _words(s: str) -> list[str]:
    return _WORD_RE.findall(nfc(s).casefold())


def _snippet(text: str) -> str:
    return text if len(text) <= _SNIPPET_CHARS else text[:_SNIPPET_CHARS].rstrip() + "…"


class InMemoryLawStore:
    """Kho luật trong bộ nhớ; tìm kiếm bằng số từ trùng; chỉ dev và test."""

    def __init__(self, articles: list[Article]) -> None:
        self._articles: list[Article] = articles

    @classmethod
    def load(cls, path: Path) -> InMemoryLawStore:
        """Nạp từ YAML (một văn bản mỗi file: `law`, `law_title`, `articles`), NFC."""
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        articles = cls._parse_document(data)
        return cls(articles=articles)

    @staticmethod
    def _parse_document(data: Any) -> list[Article]:
        if not isinstance(data, dict):
            raise ValueError("File luật phải là mapping có `law`, `law_title`, `articles`.")
        law = normalize_law(_nfc_str(data.get("law", "")))
        law_title = _nfc_str(data.get("law_title", ""))
        raw_articles = data.get("articles") or []
        articles: list[Article] = []
        for raw in raw_articles:
            if not isinstance(raw, dict):
                raise ValueError("Mỗi điều phải là mapping.")
            number = normalize_article(_nfc_str(raw.get("article", "")))
            title = _nfc_str(raw.get("title", ""))
            text = _nfc_str(raw.get("text", ""))
            label = _nfc_str(raw.get("label", "")) or _default_label(number, law_title)
            articles.append(
                Article(
                    law=law,
                    article=number,
                    label=label,
                    title=title,
                    text=text,
                    effective_from=_as_date(raw.get("effective_from")),
                    effective_to=(
                        None
                        if raw.get("effective_to") is None
                        else _as_date(raw.get("effective_to"))
                    ),
                )
            )
        return articles

    async def search(
        self, query: str, on_date: date, k: int, prefer_laws: list[str] | None = None
    ) -> list[ArticleHit]:
        """Số từ trùng (không phân biệt hoa thường, NFC); `prefer_laws` cộng điểm, không lọc."""
        prefer = {normalize_law(p) for p in (prefer_laws or [])}
        query_words = _words(query)
        scored: list[tuple[float, str, str, Article]] = []
        for article in self._articles:
            if not _valid_on(article, on_date):
                continue
            score = _overlap_score(query_words, article)
            if article.law in prefer:
                score += PREFER_BONUS
            scored.append((score, article.law, article.article, article))
        scored.sort(key=lambda item: (-item[0], item[1], item[2], item[3].label))
        hits: list[ArticleHit] = []
        for score, _law, _number, article in scored[: max(0, k)]:
            hits.append(
                ArticleHit(
                    law=article.law,
                    article=article.article,
                    label=article.label,
                    title=article.title,
                    snippet=_snippet(article.text),
                    score=score,
                )
            )
        return hits

    async def get(self, law: str, article: str, on_date: date) -> Article | None:
        law_key = normalize_law(law)
        article_key = normalize_article(article)
        for candidate in self._articles:
            if candidate.law != law_key:
                continue
            if normalize_article(candidate.article) != article_key:
                continue
            if _valid_on(candidate, on_date):
                return candidate
        return None


def _default_label(article: str, law_title: str) -> str:
    return f"Điều {article} {law_title}".strip()


def _overlap_score(query_words: list[str], article: Article) -> float:
    if not query_words:
        return 0.0
    haystack = set(_words(article.text)) | set(_words(article.title)) | set(_words(article.label))
    distinct_query = set(query_words)
    matched = sum(1 for word in distinct_query if word in haystack)
    return float(matched)
