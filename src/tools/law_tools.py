"""Tool tra cứu luật `search_law`, `get_article` (spec agent §9, §9.3; plan agent Task 8).

Chỉ đọc. Ngày lọc hiệu lực luôn lấy từ `ctx.signed_date`, không phải tham số LLM.
Tìm thấy `get_article` ghi `ctx.provenance[(law, article)] = Article` với khóa đã chuẩn hóa.
`args_summary` không bao giờ chứa nội dung hợp đồng (CLAUDE.md §7); truy vấn LLM chỉ hiện
khi không chép 6 từ liên tiếp từ hợp đồng (`shares_ngram`), cắt 80 ký tự.
`prefer_laws` lấy từ `rules/law_priority.yaml` theo `ctx.metadata.contract_type`.
"""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, Field, field_validator

from src.guardrails.text import shares_ngram
from src.retrieval.store import Article, ArticleHit, LawStore, normalize_article, normalize_law
from src.tools.registry import CallerKind, ToolContext, ToolError, ToolSpec

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LAW_PRIORITY_PATH = _REPO_ROOT / "rules" / "law_priority.yaml"

SEARCH_K_DEFAULT = 5
SEARCH_QUERY_MAX = 500
ARGS_SUMMARY_QUERY_CHARS = 80

# ---------------------------------------------------------------------------
# `prefer_laws` từ rules/law_priority.yaml
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _law_priority() -> dict[str, list[str]]:
    if not _LAW_PRIORITY_PATH.exists():
        return {}
    with _LAW_PRIORITY_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    result: dict[str, list[str]] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            result[str(key)] = [normalize_law(str(item)) for item in (value or [])]
    return result


def prefer_laws_for(contract_type: str) -> list[str]:
    """Số hiệu văn bản ưu tiên theo `contract_type` từ `rules/law_priority.yaml` (đã chuẩn hóa).

    Nguồn duy nhất cho `prefer_laws` của `search_law` và `Plan.prefer_laws` (B2).
    """
    return list(_law_priority().get(contract_type, []))


def _prefer_laws_for(ctx: ToolContext) -> list[str]:
    if ctx.metadata is None:
        return []
    return prefer_laws_for(ctx.metadata.contract_type)


def _law_store(ctx: ToolContext) -> LawStore:
    deps: Any = ctx.deps
    store: Any = getattr(deps, "law_store", deps)
    return cast(LawStore, store)


def _signed_date(ctx: ToolContext) -> date:
    """Ngày ký lọc hiệu lực luật; `None` là lỗi lập trình, không đoán (CLAUDE.md §7)."""
    if ctx.signed_date is None:
        raise ToolError("no_signed_date", "Chưa xác định ngày ký")
    return ctx.signed_date


# ---------------------------------------------------------------------------
# `search_law`
# ---------------------------------------------------------------------------


class SearchLawLLMInput(BaseModel):
    """Tham số `search_law` LLM được gọi: chỉ truy vấn + k. Không có ngày."""

    query: str = Field(min_length=1, max_length=SEARCH_QUERY_MAX)
    k: int = Field(default=SEARCH_K_DEFAULT, ge=1, le=10)


class SearchLawInput(SearchLawLLMInput):
    """Tham số đầy đủ khi code gọi: thêm `clause_label` cho `args_summary`."""

    clause_label: str | None = None


class SearchLawOutput(BaseModel):
    """Kết quả `search_law`."""

    hits: list[ArticleHit]


def _summarize_search_args(args: BaseModel, ctx: ToolContext, by: CallerKind) -> str:
    """Không lộ nội dung hợp đồng: code hiện nhãn + ngày; LLM hiện truy vấn khi không chép."""
    if not isinstance(args, SearchLawInput):
        raise TypeError("args phải là SearchLawInput")
    if by == "code":
        clause_label = args.clause_label or ""
        signed = _signed_date(ctx).strftime("%d/%m/%Y")
        return f"{clause_label} · ngày {signed}"
    query = args.query
    if shares_ngram(query, ctx.contract_text):
        return f"truy vấn {len(query)} ký tự"
    return query[:ARGS_SUMMARY_QUERY_CHARS]


def _summarize_search_result(output: BaseModel) -> str:
    if not isinstance(output, SearchLawOutput):
        raise TypeError("output phải là SearchLawOutput")
    return f"{len(output.hits)} kết quả"


async def _search_law_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    if not isinstance(args, SearchLawInput):
        raise TypeError("args phải là SearchLawInput")
    store = _law_store(ctx)
    signed = _signed_date(ctx)
    hits = await store.search(
        args.query, signed, args.k, prefer_laws=_prefer_laws_for(ctx)
    )
    return SearchLawOutput(hits=hits)


SEARCH_LAW: ToolSpec = ToolSpec(
    name="search_law",
    description=(
        "Tìm điều luật liên quan theo truy vấn, chỉ trả điều còn hiệu lực tại ngày ký hợp đồng. "
        "Truy vấn lại bằng ngôn ngữ luật nếu chưa thấy đúng điều."
    ),
    input_model=SearchLawInput,
    llm_input_model=SearchLawLLMInput,
    output_model=SearchLawOutput,
    fn=_search_law_fn,
    llm_callable=True,
    summarize_args=_summarize_search_args,
    summarize_result=_summarize_search_result,
)

# ---------------------------------------------------------------------------
# `get_article`
# ---------------------------------------------------------------------------


_LAW_SHAPE_RE = re.compile(r"^\d+/\d{4}/[A-ZĐ0-9-]+$")
_ARTICLE_SHAPE_RE = re.compile(r"^\d+[a-zđ]?$")


class GetArticleInput(BaseModel):
    """`law` số hiệu văn bản, `article` số điều; validator chuẩn hóa `normalize_*` + kiểm hình dạng.

    Nội dung do LLM điền là dữ liệu không tin cậy (CLAUDE.md §7): `law` phải khớp số hiệu văn bản
    `NN/NNNN/...`, `article` phải khớp `N[a-zđ]?`; sai thì `ValidationError`, không lộ chuỗi.
    """

    law: str
    article: str

    @field_validator("law")
    @classmethod
    def _normalize_law_field(cls, value: str) -> str:
        law = normalize_law(value)
        if not _LAW_SHAPE_RE.fullmatch(law):
            raise ValueError("Số hiệu văn bản không đúng dạng")
        return law

    @field_validator("article")
    @classmethod
    def _normalize_article_field(cls, value: str) -> str:
        article = normalize_article(value)
        if not _ARTICLE_SHAPE_RE.fullmatch(article):
            raise ValueError("Số điều không đúng dạng")
        return article


class GetArticleOutput(BaseModel):
    """Kết quả `get_article`."""

    found: bool
    article: Article | None


def _summarize_get_article_args(args: BaseModel, ctx: ToolContext, by: CallerKind) -> str:
    if not isinstance(args, GetArticleInput):
        raise TypeError("args phải là GetArticleInput")
    return f"{args.law} · Điều {args.article}"


def _summarize_get_article_result(output: BaseModel) -> str:
    if not isinstance(output, GetArticleOutput):
        raise TypeError("output phải là GetArticleOutput")
    return "đã tìm thấy" if output.found else "không tìm thấy"


async def _get_article_fn(ctx: ToolContext, args: BaseModel) -> BaseModel:
    if not isinstance(args, GetArticleInput):
        raise TypeError("args phải là GetArticleInput")
    law = normalize_law(args.law)
    article = normalize_article(args.article)
    store = _law_store(ctx)
    found = await store.get(law, article, _signed_date(ctx))
    if found is not None:
        ctx.provenance[(law, article)] = found
        return GetArticleOutput(found=True, article=found)
    return GetArticleOutput(found=False, article=None)


GET_ARTICLE: ToolSpec = ToolSpec(
    name="get_article",
    description=(
        "Lấy nguyên văn một điều luật còn hiệu lực tại ngày ký, theo số hiệu văn bản và số điều. "
        "Dùng để kiểm chứng căn cứ pháp lý trước khi kết luận Sai luật."
    ),
    input_model=GetArticleInput,
    llm_input_model=None,
    output_model=GetArticleOutput,
    fn=_get_article_fn,
    llm_callable=True,
    summarize_args=_summarize_get_article_args,
    summarize_result=_summarize_get_article_result,
)
