"""Email-backed campus news source adapter.

This adapter intentionally reads from :class:`EmailService` only. It does not
connect to IMAP or trigger email sync by itself; the Email feature remains
responsible for fetching mail, while Campus News interprets cached mail as
news-like content.
"""

from __future__ import annotations

from datetime import datetime

from agent_core.models.email import EmailDetail, EmailSummary
from agent_core.models.news import NewsArticle, NewsArticleDetail, NewsSourceType
from agent_core.services.email_service import EmailService

_EMAIL_NEWS_KEYWORDS: tuple[str, ...] = (
    "announcement",
    "notice",
    "campus",
    "event",
    "seminar",
    "career",
    "workshop",
    "volunteer",
    "library",
    "registration",
    "lecture",
    "forum",
    "招聘",
    "通知",
    "公告",
    "活动",
    "讲座",
    "论坛",
    "报名",
    "志愿",
    "图书馆",
)

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("opportunity", ("career", "job", "internship", "招聘", "实习", "就业")),
    (
        "event",
        ("event", "seminar", "workshop", "lecture", "forum", "活动", "讲座", "论坛"),
    ),
    (
        "announcement",
        ("announcement", "notice", "registration", "通知", "公告", "报名"),
    ),
)


def _date_only(value: str) -> str:
    """Return the YYYY-MM-DD portion from an email date string."""
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).date().isoformat()
    except ValueError:
        return value[:10]


def _matches_news_keywords(email: EmailSummary) -> bool:
    """Heuristically decide whether an email looks like campus news."""
    text = " ".join(
        [
            email.subject,
            email.sender,
            email.sender_name,
            email.preview,
        ]
    ).lower()
    return any(keyword.lower() in text for keyword in _EMAIL_NEWS_KEYWORDS)


def _infer_category(email: EmailSummary | EmailDetail) -> str:
    """Infer a coarse news category from email text."""
    text = " ".join(
        [
            email.subject,
            email.sender,
            email.sender_name,
            getattr(email, "preview", ""),
            getattr(email, "body_text", ""),
        ]
    ).lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(keyword.lower() in text for keyword in keywords):
            return category
    return "announcement"


def _summary_from_text(text: str, max_length: int = 220) -> str:
    """Create a compact single-line summary from email text."""
    compact = " ".join(text.split())
    if len(compact) <= max_length:
        return compact
    return compact[: max_length - 3].rstrip() + "..."


def email_summary_to_news_article(email: EmailSummary) -> NewsArticle:
    """Convert an email list summary into a compact news article."""
    source = email.sender_name or email.sender or "Email"
    category = _infer_category(email)
    return NewsArticle(
        id=f"email-{email.uid}",
        title=email.subject or "(No subject)",
        date=_date_only(email.date),
        category=category,
        summary=_summary_from_text(email.preview or email.subject),
        source=source,
        url="",
        source_type=NewsSourceType.EMAIL,
        source_name=source,
        source_id=email.sender,
        external_id=str(email.uid),
        author=source,
        tags=["email", category],
        raw_metadata={
            "uid": email.uid,
            "sender": email.sender,
            "sender_name": email.sender_name,
            "has_attachments": email.has_attachments,
        },
    )


def email_detail_to_news_article(email: EmailDetail) -> NewsArticleDetail:
    """Convert a full email detail into a news article detail."""
    source = email.sender_name or email.sender or "Email"
    category = _infer_category(email)
    return NewsArticleDetail(
        id=f"email-{email.uid}",
        title=email.subject or "(No subject)",
        date=_date_only(email.date),
        category=category,
        summary=_summary_from_text(email.body_text or email.subject),
        source=source,
        url="",
        source_type=NewsSourceType.EMAIL,
        source_name=source,
        source_id=email.sender,
        external_id=email.message_id or str(email.uid),
        author=source,
        tags=["email", category],
        raw_metadata={
            "uid": email.uid,
            "message_id": email.message_id,
            "sender": email.sender,
            "sender_name": email.sender_name,
            "recipients": email.recipients,
            "cc": email.cc,
            "has_attachments": email.has_attachments,
            "html_local_path": email.html_local_path,
        },
        content=email.body_text,
    )


class EmailNewsAdapter:
    """Read cached emails and expose news-like messages as news articles."""

    source_type = NewsSourceType.EMAIL

    def __init__(self, email_service: EmailService) -> None:
        self._email_service = email_service

    async def list_articles(
        self,
        *,
        limit: int = 50,
        folder: str | None = "INBOX",
        include_unmatched: bool = False,
    ) -> list[NewsArticle]:
        """Return cached email messages converted to news articles."""
        emails = await self._email_service.list_emails(limit=limit, folder=folder)
        selected = [
            email
            for email in emails
            if include_unmatched or _matches_news_keywords(email)
        ]
        return [email_summary_to_news_article(email) for email in selected]

    async def get_article_detail(
        self,
        news_id: str,
        *,
        folder: str = "INBOX",
    ) -> NewsArticleDetail | None:
        """Return full detail for an ``email-{uid}`` news article."""
        prefix = "email-"
        if not news_id.startswith(prefix):
            return None
        try:
            uid = int(news_id.removeprefix(prefix))
        except ValueError:
            return None

        detail = await self._email_service.get_email_detail(uid, folder=folder)
        if detail is None:
            return None
        return email_detail_to_news_article(detail)
