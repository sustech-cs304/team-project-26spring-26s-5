"""Deadline data models — structured types for academic deadline management.

Provides enums and SQLModel/Pydantic models used by the deadline tools,
persistence layer (SQLModel table), and API routes.

Architecture note:
  ``DeadlineRecord`` is the single canonical model shared by all layers.
  It serves as the SQLModel ORM table *and* the Pydantic response schema.
  Date fields use ``datetime.date`` / ``datetime.datetime`` so that format
  validation is fully delegated to Pydantic — no hand-written regex needed.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel


class DeadlinePriority(StrEnum):
    """Urgency level for a deadline item."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DeadlineSource(StrEnum):
    """Origin of a deadline entry.

    Indicates where the deadline information was collected from.
    """

    BLACKBOARD = "blackboard"
    EMAIL = "email"
    TAS = "tas"
    MANUAL = "manual"


class DateType(StrEnum):
    """Date classification for a deadline task.

    Determines how the task is displayed on the timeline:

    - NO_DATE: no explicit date, shown in backlog section
    - MOMENT_DAY: deadline is a specific date (day precision)
    - MOMENT_HM: deadline is a specific datetime (hour:minute precision)
    - PERIOD_DAY: task spans a date range (day precision)
    - PERIOD_HM: task spans a datetime range (hour:minute precision)
    """

    NO_DATE = "no_date"
    MOMENT_DAY = "moment_day"
    MOMENT_HM = "moment_hm"
    PERIOD_DAY = "period_day"
    PERIOD_HM = "period_hm"


class DeadlineRecord(SQLModel, table=True):
    """A single academic deadline persisted in the store.

    Used as both the SQLModel ORM table and the Pydantic schema for API
    responses.  Date fields are ``date`` / ``datetime`` objects — format
    validation is handled automatically by Pydantic; the Store layer
    receives only well-typed values.

    Attributes:
        id: Unique identifier (UUID), primary key.
        title: Short description of the deadline item.
        course: Course code or name (e.g. "CS302").
        due_date: End date/datetime (``None`` when ``date_type`` is NO_DATE).
        priority: Urgency level.
        source: Where this deadline was collected from.
        description: Optional longer description or notes.
        date_type: How the task date should be interpreted.
        start_date: Period start date (PERIOD_DAY/PERIOD_HM only; else None).
        completed: Whether the task has been marked as done.
    """

    __tablename__ = "deadlines"  # type: ignore[assignment]

    id: str = Field(default="", primary_key=True)
    title: str
    course: str = Field(default="")
    due_date: date | None = Field(default=None)
    priority: DeadlinePriority = Field(default=DeadlinePriority.MEDIUM)
    source: DeadlineSource = Field(default=DeadlineSource.MANUAL)
    description: str = Field(default="")
    date_type: DateType = Field(default=DateType.MOMENT_DAY)
    start_date: date | None = Field(default=None)
    completed: bool = Field(default=False)


class DeadlineRecordCreate(SQLModel):
    """DTO for creating a deadline (no table, no id required).

    Used internally by the service layer to construct new records before
    assigning an ID and persisting them.
    """

    title: str
    course: str = ""
    due_date: date | None = None
    priority: DeadlinePriority = DeadlinePriority.MEDIUM
    source: DeadlineSource = DeadlineSource.MANUAL
    description: str = ""
    date_type: DateType = DateType.MOMENT_DAY
    start_date: date | None = None
    completed: bool = False


def parse_date_field(value: str | date | datetime | None) -> date | None:
    """Parse a date string, date, or datetime to ``date | None``.

    Accepts:
    - ``None`` or empty string → ``None``
    - ISO-8601 date string ``"YYYY-MM-DD"`` → ``date``
    - ISO-8601 datetime string ``"YYYY-MM-DDTHH:MM:SS"`` → ``date`` (date part)
    - ``datetime`` object → ``date`` (date part)
    - ``date`` object → pass-through

    Returns:
        Parsed ``date`` or ``None`` if the value is absent/invalid.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    # Try YYYY-MM-DD
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None
