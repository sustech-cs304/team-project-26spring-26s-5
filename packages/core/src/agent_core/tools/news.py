"""Campus news tools - fetch, search, and summarize daily campus news.

External campus news sources are currently mocked. All tools follow the
``register_*_tools(registry)`` convention so they are auto-discovered by
``agent_core.tools.auto_discover_and_register``.
"""

import json
from datetime import date
from typing import Any

from agent_core.models.news import (
    NewsArticle,
    NewsArticleDetail,
    NewsDigestWidgetData,
    NewsHighlight,
    NewsSourceRef,
    NewsSourceType,
)
from agent_core.tools.registry import ToolRegistry, ToolSensitivity

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_LIMIT = 5


# ---------------------------------------------------------------------------
# Mock campus news source
# ---------------------------------------------------------------------------

_MOCK_NEWS: list[dict[str, Any]] = [
    {
        "id": "news-today-001",
        "title": "Daily campus briefing is available",
        "date": date.today().isoformat(),
        "category": "announcement",
        "summary": (
            "A fresh campus briefing is ready with today's student services, "
            "events, and academic reminders."
        ),
        "source": "Campus Communications",
        "source_type": NewsSourceType.MOCK,
        "source_name": "Campus Communications",
        "source_id": "mock-campus-comms",
        "external_id": "daily-campus-briefing",
        "tags": ["daily", "student-services"],
        "url": "https://example.edu/news/daily-campus-briefing",
        "content": (
            "The daily campus briefing collects student service updates, "
            "campus activities, academic reminders, and opportunity highlights "
            "for the current day."
        ),
        "raw_metadata": {"mock": True, "future_adapter": "campus_api"},
    },
    {
        "id": "news-001",
        "title": "Library extends opening hours during exam week",
        "date": "2026-04-11",
        "category": "announcement",
        "summary": (
            "The university library will stay open until midnight during the "
            "upcoming exam week."
        ),
        "source": "University Library",
        "source_type": NewsSourceType.OFFICIAL_SITE,
        "source_name": "University Library",
        "source_id": "library",
        "external_id": "library-hours",
        "tags": ["library", "exam-week"],
        "url": "https://example.edu/news/library-hours",
        "content": (
            "To support students during exam preparation, the university library "
            "will extend its opening hours until midnight from April 13 to "
            "April 24. Study rooms can be reserved through the library portal."
        ),
        "raw_metadata": {"mock": True, "future_adapter": "official_site"},
    },
    {
        "id": "news-002",
        "title": "Spring career fair registration is now open",
        "date": "2026-04-10",
        "category": "opportunity",
        "summary": (
            "Students can register for the spring career fair featuring campus "
            "recruiters and internship opportunities."
        ),
        "source": "Career Development Center",
        "source_type": NewsSourceType.WECHAT,
        "source_name": "Career Development Center",
        "source_id": "career-center-wechat",
        "external_id": "spring-career-fair",
        "tags": ["career", "internship", "event"],
        "url": "https://example.edu/news/spring-career-fair",
        "content": (
            "The Spring Career Fair will be held at the Student Activity Center "
            "on April 18. Participating employers will offer internships, "
            "graduate roles, and resume review sessions."
        ),
        "raw_metadata": {"mock": True, "future_adapter": "wechat"},
    },
    {
        "id": "news-003",
        "title": "Campus volunteer program seeks weekend mentors",
        "date": "2026-04-09",
        "category": "event",
        "summary": (
            "The student volunteer office is recruiting mentors for a weekend "
            "community learning program."
        ),
        "source": "Student Volunteer Office",
        "source_type": NewsSourceType.EMAIL,
        "source_name": "Student Volunteer Office",
        "source_id": "student-volunteer-office",
        "external_id": "weekend-mentors",
        "tags": ["volunteer", "mentor", "weekend"],
        "url": "https://example.edu/news/weekend-mentors",
        "content": (
            "Volunteers will mentor local middle school students in science, "
            "reading, and English. Training sessions are scheduled this Friday."
        ),
        "raw_metadata": {"mock": True, "future_adapter": "email"},
    },
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _limit_items(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Return at most ``limit`` items, with a safe fallback for invalid limits."""
    safe_limit = limit if limit > 0 else _DEFAULT_LIMIT
    return items[:safe_limit]


def _public_news_fields(article: dict[str, Any]) -> dict[str, Any]:
    """Return the compact article fields suitable for list/search responses."""
    return NewsArticle.model_validate(article).model_dump(mode="json")


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def get_latest_news(limit: int = _DEFAULT_LIMIT) -> str:
    """Fetch the latest campus news articles.

    Args:
        limit: Maximum number of news articles to return.

    Returns:
        JSON array of compact news article objects.
    """
    articles = sorted(_MOCK_NEWS, key=lambda item: item["date"], reverse=True)
    return json.dumps(
        [_public_news_fields(article) for article in _limit_items(articles, limit)],
        ensure_ascii=False,
    )


def get_daily_news(target_date: str = "") -> str:
    """Fetch campus news for a specific day.

    Args:
        target_date: ISO date string like ``2026-04-11``. Empty means today.

    Returns:
        JSON object with the date and matching news articles.
    """
    selected_date = target_date or date.today().isoformat()
    articles = [
        _public_news_fields(article)
        for article in _MOCK_NEWS
        if article["date"] == selected_date
    ]
    return json.dumps(
        {
            "date": selected_date,
            "count": len(articles),
            "articles": articles,
        },
        ensure_ascii=False,
    )


def search_news(query: str, limit: int = _DEFAULT_LIMIT) -> str:
    """Search campus news by keyword.

    Args:
        query: Keyword to match against title, summary, category, source, or content.
        limit: Maximum number of matching news articles to return.

    Returns:
        JSON array of compact matching article objects.
    """
    normalized_query = query.strip().lower()
    if not normalized_query:
        return get_latest_news(limit)

    matches = []
    for article in _MOCK_NEWS:
        searchable_text = " ".join(
            [
                article["title"],
                article["summary"],
                article["category"],
                article["source"],
                article["content"],
            ]
        ).lower()
        if normalized_query in searchable_text:
            matches.append(article)

    matches.sort(key=lambda item: item["date"], reverse=True)
    return json.dumps(
        [_public_news_fields(article) for article in _limit_items(matches, limit)],
        ensure_ascii=False,
    )


def get_news_detail(news_id: str) -> str:
    """Fetch detailed content for a single campus news article.

    Args:
        news_id: Article identifier returned by get_latest_news or search_news.

    Returns:
        JSON object for the matching article, or an error object if not found.
    """
    for article in _MOCK_NEWS:
        if article["id"] == news_id:
            detail = NewsArticleDetail.model_validate(article)
            return detail.model_dump_json()
    return json.dumps(
        {"error": f"News article not found: {news_id}"},
        ensure_ascii=False,
    )


def create_news_digest(target_date: str = "", limit: int = _DEFAULT_LIMIT) -> str:
    """Create a compact daily campus news digest.

    Args:
        target_date: ISO date string like ``2026-04-11``. Empty means today.
        limit: Maximum number of items to include when no same-day news exists.

    Returns:
        JSON object with digest metadata, highlights, and source links.
    """
    selected_date = target_date or date.today().isoformat()
    same_day = [article for article in _MOCK_NEWS if article["date"] == selected_date]
    articles = same_day or sorted(_MOCK_NEWS, key=lambda item: item["date"], reverse=True)
    selected_articles = _limit_items(articles, limit)

    digest = NewsDigestWidgetData(
        date=selected_date,
        mode="daily" if same_day else "latest_available",
        headline_count=len(selected_articles),
        highlights=[
            NewsHighlight(
                id=article["id"],
                title=article["title"],
                category=article["category"],
                summary=article["summary"],
                source_type=article.get("source_type", NewsSourceType.UNKNOWN),
            )
            for article in selected_articles
        ],
        sources=[
            NewsSourceRef(
                title=article["title"],
                source=article["source"],
                url=article["url"],
                source_type=article.get("source_type", NewsSourceType.UNKNOWN),
            )
            for article in selected_articles
        ],
    )
    return digest.model_dump_json()


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TOOL_DESCRIPTIONS: list[tuple[Any, str, ToolSensitivity]] = [
    (
        get_latest_news,
        "Fetch the latest campus news articles. Returns a JSON array with id, "
        "title, date, category, summary, source, and url fields. Call this when "
        "the user asks for recent campus news or updates.",
        ToolSensitivity.SAFE,
    ),
    (
        get_daily_news,
        "Fetch campus news for a specific date. Pass target_date as an ISO date "
        "like 2026-04-11, or leave it empty for today. Returns a JSON object "
        "with matching articles.",
        ToolSensitivity.SAFE,
    ),
    (
        search_news,
        "Search campus news by keyword. Returns a JSON array of matching "
        "articles. Call this when the user asks about a topic such as career "
        "fair, library, volunteer, event, or announcement.",
        ToolSensitivity.SAFE,
    ),
    (
        get_news_detail,
        "Fetch detailed content for one campus news article by news_id. Use an "
        "id returned by get_latest_news, get_daily_news, or search_news.",
        ToolSensitivity.SAFE,
    ),
    (
        create_news_digest,
        "Create a compact daily campus news digest with highlights and source "
        "links. Call this when the user asks for a daily digest or summary.",
        ToolSensitivity.SAFE,
    ),
]


def register_news_tools(registry: ToolRegistry) -> None:
    """Register all campus news tools with the given registry."""
    for func, description, sensitivity in _TOOL_DESCRIPTIONS:
        registry.add_tool(func=func, description=description, sensitivity=sensitivity)
