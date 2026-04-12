"""Deadline data models — structured types for academic deadline management.

Provides enums and Pydantic models used by the deadline tools, persistence
layer, and API routes.
"""

from enum import StrEnum

from pydantic import BaseModel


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


class DeadlineRecord(BaseModel):
    """A single academic deadline persisted in the store.

    Attributes:
        id: Unique identifier (UUID).
        title: Short description of the deadline item.
        course: Course code or name (e.g. "CS302").
        due_date: ISO-8601 date/datetime string (end time for period types).
        priority: Urgency level.
        source: Where this deadline was collected from.
        description: Optional longer description or notes.
        date_type: How the task date should be interpreted.
        start_date: ISO-8601 string for period start (PERIOD_DAY/PERIOD_HM only).
        completed: Whether the task has been marked as done.
    """

    id: str = ""
    title: str
    course: str = ""
    due_date: str = ""
    priority: DeadlinePriority = DeadlinePriority.MEDIUM
    source: DeadlineSource = DeadlineSource.MANUAL
    description: str = ""
    date_type: DateType = DateType.MOMENT_DAY
    start_date: str = ""
    completed: bool = False
