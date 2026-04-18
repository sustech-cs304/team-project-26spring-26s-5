"""Campus news aggregation service.

The service owns cross-source behavior: aggregation, filtering, search,
sorting, de-duplication, detail dispatch, and digest creation.  Individual
sources only convert their own raw data into the canonical news models.
"""

from __future__ import annotations

from datetime import date

from agent_core.logging_utils import get_logger
from agent_core.models.news import (
    NewsArticle,
    NewsArticleDetail,
    NewsDigestWidgetData,
    NewsHighlight,
    NewsListResponse,
    NewsSourceRef,
)
from agent_core.services.news_sources.base import NewsSourceAdapter
from agent_core.services.news_sources.mock_source import MockNewsSource

logger = get_logger("services.news")

_DEFAULT_LIMIT = 10


def _matches_query(article: NewsArticle, query: str) -> bool:
    """Return True if a compact article matches a keyword query."""
    normalized = query.strip().lower()
    if not normalized:
        return True
    text = " ".join(
        [
            article.title,
            article.summary,
            article.category,
            article.source,
            article.source_name,
            article.source_id,
            article.author,
            " ".join(article.tags),
        ]
    ).lower()
    return normalized in text


def _dedupe_articles(articles: list[NewsArticle]) -> list[NewsArticle]:
    """Deduplicate articles while preserving newest-first ordering."""
    seen: set[tuple[str, str, str]] = set()
    deduped: list[NewsArticle] = []
    for article in articles:
        key = (
            str(article.source_type),
            article.source_id or article.source,
            article.external_id or article.id,
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(article)
    return deduped


class NewsService:
    """Aggregate campus news from one or more source adapters."""

    def __init__(self, sources: list[NewsSourceAdapter]) -> None:
        self._sources = sources

    async def _collect_articles(
        self,
        *,
        source: str = "all",
        limit_per_source: int = 50,
    ) -> list[NewsArticle]:
        """Collect compact articles from enabled sources."""
        selected_source = source.strip().lower() if source else "all"
        articles: list[NewsArticle] = []
        for adapter in self._sources:
            if selected_source not in {"all", str(adapter.source_type)}:
                continue
            try:
                articles.extend(await adapter.list_articles(limit=limit_per_source))
            except Exception as exc:
                logger.warning(
                    "Skipping news source %s after error: %s",
                    adapter.source_type,
                    exc,
                )
        articles.sort(key=lambda item: item.date, reverse=True)
        return _dedupe_articles(articles)

    async def list_articles(
        self,
        *,
        target_date: str | None = None,
        query: str | None = None,
        source: str = "all",
        limit: int = _DEFAULT_LIMIT,
    ) -> NewsListResponse:
        """Return news articles filtered by optional date and keyword."""
        selected_date = target_date.strip() if target_date else ""
        selected_query = query.strip() if query else ""
        safe_limit = limit if limit > 0 else _DEFAULT_LIMIT

        articles = await self._collect_articles(
            source=source,
            limit_per_source=max(safe_limit, 50),
        )
        if selected_date:
            articles = [
                article for article in articles if article.date == selected_date
            ]
        if selected_query:
            articles = [
                article
                for article in articles
                if _matches_query(article, selected_query)
            ]

        mode = "search" if selected_query else "daily" if selected_date else "latest"
        limited = articles[:safe_limit]
        return NewsListResponse(
            date=selected_date or None,
            query=selected_query or None,
            mode=mode,
            count=len(limited),
            articles=limited,
        )

    async def get_article_detail(self, news_id: str) -> NewsArticleDetail | None:
        """Return full detail for one article from whichever source owns it."""
        for adapter in self._sources:
            try:
                detail = await adapter.get_article_detail(news_id)
            except Exception as exc:
                logger.warning(
                    "Detail lookup failed in source %s for %s: %s",
                    adapter.source_type,
                    news_id,
                    exc,
                )
                continue
            if detail is not None:
                return detail
        return None

    async def create_digest(
        self,
        *,
        target_date: str | None = None,
        source: str = "all",
        limit: int = 5,
    ) -> NewsDigestWidgetData:
        """Create a compact digest from aggregated campus news."""
        selected_date = target_date or date.today().isoformat()
        safe_limit = limit if limit > 0 else 5
        daily = await self.list_articles(
            target_date=selected_date,
            source=source,
            limit=safe_limit,
        )
        latest = daily
        mode = "daily"
        if not daily.articles:
            latest = await self.list_articles(source=source, limit=safe_limit)
            mode = "latest_available"

        articles = latest.articles[:safe_limit]
        return NewsDigestWidgetData(
            date=selected_date,
            mode=mode,
            headline_count=len(articles),
            highlights=[
                NewsHighlight(
                    id=article.id,
                    title=article.title,
                    category=article.category,
                    summary=article.summary,
                    source_type=article.source_type,
                )
                for article in articles
            ],
            sources=[
                NewsSourceRef(
                    title=article.title,
                    source=article.source,
                    url=article.url,
                    source_type=article.source_type,
                )
                for article in articles
            ],
        )


async def create_default_news_service(include_email: bool = True) -> NewsService:
    """Build a NewsService with all currently available source adapters."""
    sources: list[NewsSourceAdapter] = [MockNewsSource()]
    if include_email:
        try:
            from agent_core.persistence.email_provider import get_current_email_service
            from agent_core.services.news_sources.email_source import EmailNewsAdapter

            email_service = get_current_email_service()
            if email_service is not None:
                sources.append(EmailNewsAdapter(email_service))
        except Exception as exc:
            logger.warning("Email news source unavailable: %s", exc)
    return NewsService(sources)


async def get_default_news_service() -> NewsService:
    """Return a newly wired NewsService.

    The service is intentionally lightweight and rebuilt per call for now, so it
    always picks up the latest email service singleton from dependency setup.
    """
    return await create_default_news_service()
