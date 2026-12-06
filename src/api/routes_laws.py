"""Tra cứu điều luật cho panel căn cứ (spec backend mục 7). Công khai, không cần `X-Client-Id`."""

from datetime import date
from typing import Annotated, cast

from fastapi import APIRouter, Query, Request

from src.api.errors import ApiError
from src.api.services import Services
from src.quota.daily import DailyQuota
from src.retrieval.store import normalize_article, normalize_law

router = APIRouter(prefix="/api")


def _fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


@router.get("/laws/article")
async def get_article(
    request: Request,
    law: Annotated[str, Query(min_length=1, max_length=100)],
    article: Annotated[str, Query(min_length=1, max_length=50)],
    on: Annotated[str | None, Query(alias="date")] = None,
) -> dict[str, str]:
    services = cast(Services, request.app.state.services)
    if on is None:
        day = DailyQuota(services.store, request.app.state.settings, clock=services.clock).today()
    else:
        try:
            day = date.fromisoformat(on)
        except ValueError:
            raise ApiError(400, "invalid_date", "Ngày không hợp lệ, cần dạng YYYY-MM-DD") from None
    found = await services.law_store.get(normalize_law(law), normalize_article(article), day)
    if found is None:
        raise ApiError(404, "article_not_found", "Không có điều luật hiệu lực tại ngày này")
    effective = f"Hiệu lực từ {_fmt(found.effective_from)}"
    if found.effective_to is not None:
        effective += f" đến {_fmt(found.effective_to)}"
    return {
        "law_label": found.label,
        "article": found.article,
        "effective_text": effective,
        "text": found.text,
    }
