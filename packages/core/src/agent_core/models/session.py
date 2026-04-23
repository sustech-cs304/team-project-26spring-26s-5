"""Pydantic and SQLModel models for session and message persistence."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Index
from sqlmodel import Field as SQLField
from sqlmodel import SQLModel


def _utcnow() -> datetime:
    """Return timezone-aware UTC now (replaces deprecated utcnow)."""
    return datetime.now(UTC)


class MessageRole(StrEnum):
    """Role of a message in the conversation."""

    HUMAN = "human"
    AI = "ai"
    TOOL = "tool"
    SYSTEM = "system"


class MessageStatus(StrEnum):
    """Persistence status for a message."""

    COMPLETED = "completed"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class FallbackMode(StrEnum):
    """Fallback mode for selecting the next provider."""

    MANUAL = "manual"
    AUTO = "auto"


class MessageRecord(BaseModel):
    """A persisted message within a session.

    Attributes:
        id: Auto-incremented database ID.
        session_id: ID of the owning session.
        role: Message role (human/ai/tool/system).
        content: Message text content.
        tool_call_id: Tool call ID (for tool messages only).
        tool_calls: Serialized tool call metadata (for AI messages).
        status: Persistence status (completed/interrupted/failed).
        created_at: Timestamp of message creation.
        ordinal: Position in conversation (0-based).
    """

    id: int | None = None
    session_id: str
    role: MessageRole
    content: str
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    status: MessageStatus = MessageStatus.COMPLETED
    created_at: datetime = Field(default_factory=_utcnow)
    ordinal: int = 0


class SessionRecord(BaseModel):
    """A persisted chat session.

    Attributes:
        id: UUID string.
        title: User-facing label.
        created_at: Session creation timestamp.
        updated_at: Last activity timestamp.
        is_active: Soft-delete flag.
        pending_state: Serialized in-flight tool call state.
        selected_provider_id: Session-level provider preference.
        fallback_mode: Session-level fallback mode.
    """

    id: str
    title: str = ""
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    is_active: bool = True
    pending_state: dict[str, Any] | None = None
    selected_provider_id: str | None = None
    fallback_mode: FallbackMode = FallbackMode.MANUAL


class SessionSummary(BaseModel):
    """Lightweight session info for listing.

    Attributes:
        id: Session UUID.
        title: Session title.
        created_at: Session creation timestamp.
        updated_at: Last activity timestamp.
        message_count: Total messages in session.
        can_resume: True if an interrupted ReAct loop can be resumed.
        selected_provider_id: Session-level provider preference.
        fallback_mode: Session-level fallback mode.
    """

    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    can_resume: bool = False
    selected_provider_id: str | None = None
    fallback_mode: FallbackMode = FallbackMode.MANUAL


class SessionDetail(BaseModel):
    """Full session info with message history.

    Attributes:
        session: The session record.
        messages: All messages in the session.
    """

    session: SessionRecord
    messages: list[MessageRecord]


class SessionTable(SQLModel, table=True):
    """SQLModel table for persisted chat sessions."""

    __tablename__ = "sessions"

    id: str = SQLField(primary_key=True)
    title: str = SQLField(default="")
    created_at: datetime = SQLField(default_factory=_utcnow)
    updated_at: datetime = SQLField(default_factory=_utcnow)
    is_active: bool = SQLField(default=True)
    pending_state: str | None = SQLField(default=None)
    selected_provider_id: str | None = SQLField(default=None)
    fallback_mode: FallbackMode = SQLField(default=FallbackMode.MANUAL)


class MessageTable(SQLModel, table=True):
    """SQLModel table for persisted chat messages."""

    __tablename__ = "messages"
    __table_args__ = (Index("idx_messages_session", "session_id", "ordinal"),)

    id: int | None = SQLField(default=None, primary_key=True)
    session_id: str = SQLField(foreign_key="sessions.id")
    role: MessageRole
    content: str
    tool_call_id: str | None = SQLField(default=None)
    tool_calls: str | None = SQLField(default=None)
    status: MessageStatus = SQLField(default=MessageStatus.COMPLETED)
    created_at: datetime = SQLField(default_factory=_utcnow)
    ordinal: int
