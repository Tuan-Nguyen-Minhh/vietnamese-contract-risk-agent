"""Mô hình dữ liệu kho luật (spec kho luật): nguồn, văn bản đã tách, hiệu lực, phiên bản điều."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

DocType = Literal["luat", "nghi_dinh"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class LawSource(_Frozen):
    law: str
    slug: str
    doc_type: DocType
    name: str
    short_label: str
    source_url: str
    consolidated: str | None = None
    known_amendments: list[str] = []
    fetched_at: date | None = None
    effective_from: date
    number_confirmed: bool = False
    expected_articles: int | None = None
    reviewed_by: str | None = None

    @property
    def gated(self) -> bool:
        """Qua cổng đồng bộ: đã xác nhận số hiệu và đã có người duyệt."""
        return bool(self.number_confirmed and self.reviewed_by)


class ParsedClause(_Frozen):
    clause: str
    text: str


class ParsedArticle(_Frozen):
    """`text` = nguyên văn cả điều: phần dẫn + dòng khoản (giữ "N. "), không có tiêu đề."""

    article: str
    title: str
    chapter: str | None = None
    text: str
    clauses: list[ParsedClause] = []


class AmendmentNote(_Frozen):
    article: str
    kind: Literal["amended", "repealed"]
    amending_law: str | None = None
    effective_date: date | None = None
    raw: str


class ParsedLaw(_Frozen):
    law: str
    detected_law: str | None = None
    articles: list[ParsedArticle]
    notes: list[AmendmentNote] = []


class Override(_Frozen):
    articles: str
    effective_from: date | None = None
    effective_to: date | None = None
    reason: str
    source: str
    origin: Literal["manual", "vbhn_footnote"] = "manual"
    reviewed_by: str | None = None


class VersionOverride(_Frozen):
    article: str
    effective_from: date
    effective_to: date | None = None
    text: str
    source: str


class EffectiveFile(_Frozen):
    law: str
    overrides: list[Override] = []
    versions: list[VersionOverride] = []


class ArticleVersion(_Frozen):
    """`text` là nguyên văn cả điều (phần dẫn + các khoản), cùng quy ước `ParsedArticle.text`."""

    law: str
    article: str
    version_id: str
    title: str
    text: str
    clauses: list[ParsedClause] = []
    effective_from: date
    effective_to: date | None = None


def make_version_id(law: str, article: str, effective_from: date) -> str:
    return f"{law}:{article}:{effective_from.isoformat()}"


def slugify_law(law: str) -> str:
    """`145/2020/NĐ-CP` -> `145-2020-nd-cp` (`đ` thành `d`, bỏ dấu, `/` thành `-`)."""
    s = unicodedata.normalize("NFC", law).strip().lower().replace("đ", "d")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", "-", s.replace("/", "-"))
