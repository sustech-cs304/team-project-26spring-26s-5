"""Pydantic models and enums for the email feature.

Defines the structured types used across the email Controller–Service–Store
layers: database records, API request/response shapes, and domain enums.
"""

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class EmailFlag(StrEnum):
    """IMAP flag identifiers mapped to standard flag names.

    These correspond to the well-known IMAP flags and are used both in
    the local database and when issuing IMAP ``STORE`` commands.
    """

    SEEN = "seen"
    FLAGGED = "flagged"
    ANSWERED = "answered"


class EmailSyncDirection(StrEnum):
    """Direction of an email sync operation."""

    PULL = "pull"
    PUSH = "push"


# ---------------------------------------------------------------------------
# IMAP server config constants
# ---------------------------------------------------------------------------


class ImapDefaults(StrEnum):
    """Default IMAP/SMTP server connection parameters.

    Values correspond to Tencent Enterprise Mail (exmail.qq.com).
    """

    IMAP_HOST = "imap.exmail.qq.com"
    IMAP_PORT = "993"
    SMTP_HOST = "smtp.exmail.qq.com"
    SMTP_PORT = "465"


#: Default number of days to look back when fetching email.
DEFAULT_FETCH_DAYS = 30

#: Maximum number of emails returned in a single list request.
DEFAULT_PAGE_SIZE = 50

#: Directory name (under the project cache root) for email attachments.
ATTACHMENT_CACHE_DIR = "cache/email/attachments"

#: Directory name for cached HTML body files.
HTML_CACHE_DIR = "cache/email/html"


# ---------------------------------------------------------------------------
# Database record models
# ---------------------------------------------------------------------------


class EmailRecord(BaseModel):
    """A single email as persisted in the local SQLite database.

    ``body_text`` stores a plain-text or Markdown rendition for LLM
    consumption; ``html_local_path`` points to a cached HTML file for
    frontend rendering.  Passwords / credentials are never stored here.
    """

    uid: int = Field(..., description="IMAP UID — unique within the mailbox")
    message_id: str = Field(
        default="", description="RFC 2822 Message-ID header value"
    )
    subject: str = Field(default="", description="Email subject line")
    sender: str = Field(
        default="", description="Sender address (From: header, first addr)"
    )
    sender_name: str = Field(default="", description="Sender display name")
    recipients: str = Field(
        default="", description="Comma-separated To: addresses"
    )
    cc: str = Field(default="", description="Comma-separated Cc: addresses")
    date: str = Field(default="", description="ISO-8601 date string")
    body_text: str = Field(
        default="",
        description="Plain-text or Markdown body for LLM / list preview",
    )
    html_local_path: str = Field(
        default="",
        description="Path to cached HTML file relative to project data root",
    )
    is_seen: bool = Field(default=False, description="IMAP \\Seen flag")
    is_flagged: bool = Field(default=False, description="IMAP \\Flagged flag")
    is_answered: bool = Field(
        default=False, description="IMAP \\Answered flag"
    )
    has_attachments: bool = Field(
        default=False, description="True if the email has attachments"
    )
    synced_at: str = Field(
        default="", description="ISO-8601 timestamp of last sync"
    )


class AttachmentRecord(BaseModel):
    """Metadata for an email attachment cached on disk.

    The actual file content lives at ``local_path``; this record tracks
    the mapping between IMAP UID, filename, and local cache location.
    """

    id: int = Field(default=0, description="Auto-increment primary key")
    email_uid: int = Field(..., description="Parent email UID")
    filename: str = Field(default="", description="Original filename")
    content_type: str = Field(
        default="application/octet-stream", description="MIME content type"
    )
    local_path: str = Field(
        default="", description="Relative path inside attachment cache"
    )
    file_size: int = Field(default=0, description="File size in bytes")
    download_time: str = Field(
        default="", description="ISO-8601 timestamp of when it was cached"
    )


# ---------------------------------------------------------------------------
# API request / response models
# ---------------------------------------------------------------------------


class EmailSummary(BaseModel):
    """Lightweight email summary returned in list endpoints.

    Used by both the REST API (frontend) and the LLM tool layer.
    """

    uid: int
    subject: str = ""
    sender: str = ""
    sender_name: str = ""
    date: str = ""
    preview: str = Field(
        default="",
        description="First ~200 chars of body_text for list display",
    )
    is_seen: bool = False
    is_flagged: bool = False
    is_answered: bool = False
    has_attachments: bool = False


class EmailDetail(BaseModel):
    """Full email detail returned by the single-email endpoint.

    Includes the complete body text and list of attachments.
    """

    uid: int
    message_id: str = ""
    subject: str = ""
    sender: str = ""
    sender_name: str = ""
    recipients: str = ""
    cc: str = ""
    date: str = ""
    body_text: str = ""
    html_local_path: str = ""
    is_seen: bool = False
    is_flagged: bool = False
    is_answered: bool = False
    has_attachments: bool = False
    attachments: list[AttachmentRecord] = Field(default_factory=list)


class SendEmailRequest(BaseModel):
    """Request body for sending / replying to an email.

    ``html_body`` is the rich-text content from the WangEditor; plain
    ``attachments`` are file paths relative to the project cache.
    """

    to: str = Field(..., description="Comma-separated recipient addresses")
    cc: str = Field(default="", description="Comma-separated CC addresses")
    subject: str = Field(default="", description="Email subject")
    html_body: str = Field(default="", description="HTML body from editor")
    plain_body: str = Field(
        default="", description="Plain-text fallback body"
    )
    in_reply_to: str = Field(
        default="",
        description="Message-ID of the email being replied to",
    )
    references: str = Field(
        default="", description="References header for threading"
    )
    attachment_paths: list[str] = Field(
        default_factory=list,
        description="Local paths to files to attach",
    )


class UpdateFlagRequest(BaseModel):
    """Request body for toggling an email flag."""

    flag: EmailFlag
    value: bool = Field(
        ..., description="True to set the flag, False to clear it"
    )


class EmailSyncResult(BaseModel):
    """Result of an email sync operation."""

    new_count: int = Field(
        default=0, description="Number of newly fetched emails"
    )
    updated_count: int = Field(
        default=0, description="Number of emails whose flags were updated"
    )
    total_count: int = Field(
        default=0, description="Total emails in local store after sync"
    )
    synced_at: str = Field(
        default="", description="ISO-8601 timestamp of this sync"
    )


class EmailConnectionTestResult(BaseModel):
    """Result of a connection test to the mail server."""

    success: bool = False
    message: str = ""
    imap_ok: bool = False
    smtp_ok: bool = False


class EmailSettingsInfo(BaseModel):
    """Email-specific settings exposed to the frontend.

    Extends the general profile with email-related preferences.
    """

    email_fetch_days: int = Field(
        default=DEFAULT_FETCH_DAYS,
        description="How many days back to fetch email",
    )
    auto_sync: bool = Field(
        default=True,
        description="Auto-sync when opening email panel or using Email Agent",
    )


class ClearCacheResult(BaseModel):
    """Result of clearing the attachment / HTML cache."""

    cleared_files: int = 0
    cleared_bytes: int = 0


# ---------------------------------------------------------------------------
# Helper: record → summary conversion
# ---------------------------------------------------------------------------

#: Maximum length of the preview snippet in list view.
_PREVIEW_MAX_LEN = 200


def record_to_summary(record: EmailRecord) -> EmailSummary:
    """Convert a full :class:`EmailRecord` to a lightweight :class:`EmailSummary`.

    The ``preview`` field is truncated to :data:`_PREVIEW_MAX_LEN` characters.
    """
    preview = record.body_text[:_PREVIEW_MAX_LEN]
    if len(record.body_text) > _PREVIEW_MAX_LEN:
        preview += "..."
    return EmailSummary(
        uid=record.uid,
        subject=record.subject,
        sender=record.sender,
        sender_name=record.sender_name,
        date=record.date,
        preview=preview,
        is_seen=record.is_seen,
        is_flagged=record.is_flagged,
        is_answered=record.is_answered,
        has_attachments=record.has_attachments,
    )


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()
