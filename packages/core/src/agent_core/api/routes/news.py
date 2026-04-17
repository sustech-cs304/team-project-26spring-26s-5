"""Campus news REST routes for the frontend news widget.

The first implementation uses the same mock source as the agent tools so
the UI can be developed and tested before connecting real campus feeds.
"""

import json
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException

from agent_core.models.news import (
    NewsArticle,
    NewsArticleDetail,
    NewsDigestWidgetData,
    NewsListResponse,
)
from agent_core.tools.news import (
    create_news_digest,
    get_daily_news,
    get_latest_news,
    get_news_detail,
    search_news,
)

router = APIRouter(prefix="/news", tags=["news"])


def _load_json(payload: str) -> dict[str, Any] | list[dict[str, Any]]:
    """Parse JSON produced by the mock news tools."""
    return json.loads(payload)


@router.get("", response_model=NewsListResponse)
async def list_news(
    target_date: str | None = None,
    query: str | None = None,
    limit: int = 10,
) -> NewsListResponse:
    """List campus news by date or keyword.

    Args:
        target_date: ISO date string. Empty means today.
        query: Keyword search. When provided, query takes precedence over date.
        limit: Maximum number of articles for keyword/latest queries.
    """
    selected_date = target_date.strip() if target_date else ""
    safe_limit = limit if limit > 0 else 10

    if query and query.strip():
        articles = _load_json(search_news(query=query, limit=safe_limit))
        if not isinstance(articles, list):
            articles = []
        if selected_date:
            articles = [
                article for article in articles if article.get("date") == selected_date
            ]
        return NewsListResponse(
            date=selected_date or None,
            query=query.strip(),
            mode="search",
            count=len(articles),
            articles=[NewsArticle.model_validate(article) for article in articles],
        )

    if selected_date:
        daily_payload = _load_json(get_daily_news(target_date=selected_date))
        if isinstance(daily_payload, dict):
            articles = daily_payload.get("articles", [])
        else:
            articles = []
        return NewsListResponse(
            date=selected_date,
            query=None,
            mode="daily",
            count=len(articles),
            articles=[NewsArticle.model_validate(article) for article in articles],
        )

    latest_articles = _load_json(get_latest_news(limit=safe_limit))
    if isinstance(latest_articles, list):
        articles = latest_articles
    else:
        articles = []
    return NewsListResponse(
        date=None,
        query=None,
        mode="latest",
        count=len(articles),
        articles=[NewsArticle.model_validate(article) for article in articles],
    )


@router.get("/latest", response_model=NewsListResponse)
async def latest_news(limit: int = 10) -> NewsListResponse:
    """Return the latest campus news articles."""
    safe_limit = limit if limit > 0 else 10
    articles = _load_json(get_latest_news(limit=safe_limit))
    if not isinstance(articles, list):
        articles = []
    return NewsListResponse(
        mode="latest",
        count=len(articles),
        articles=[NewsArticle.model_validate(article) for article in articles],
    )


@router.get("/digest", response_model=NewsDigestWidgetData)
async def news_digest(
    target_date: str | None = None,
    limit: int = 5,
) -> NewsDigestWidgetData:
    """Return a digest payload suitable for the NewsDigestWidget."""
    payload = _load_json(create_news_digest(target_date=target_date or "", limit=limit))
    if not isinstance(payload, dict):
        payload = {}
    return NewsDigestWidgetData.model_validate(payload)


@router.get("/{news_id}", response_model=NewsArticleDetail)
async def news_detail(news_id: str) -> NewsArticleDetail:
    """Return full content for one campus news article."""
    payload = _load_json(get_news_detail(news_id=news_id))
    if not isinstance(payload, dict) or "error" in payload:
        raise HTTPException(status_code=404, detail="News article not found")
    return NewsArticleDetail.model_validate(payload)
