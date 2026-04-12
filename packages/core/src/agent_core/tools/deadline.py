"""Deadline management tools — fetch, extract, store, and display academic deadlines.

External data sources (Blackboard, Email, TAS) are currently mocked.
All tools follow the ``register_*_tools(registry)`` convention so they
are auto-discovered by :func:`agent_core.tools.auto_discover_and_register`.
"""

import json
import re
import uuid
from pathlib import Path
from typing import Any

from agent_core.logging_utils import get_logger
from agent_core.models.deadline import (
    DateType,
    DeadlinePriority,
    DeadlineRecord,
    DeadlineSource,
)
from agent_core.persistence.deadline_store import DeadlineStore
from agent_core.tools.registry import ToolRegistry, ToolSensitivity
from agent_core.tools.widgets import CalendarWidgetData

logger = get_logger("tools.deadline")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_DEFAULT_TITLE = "Untitled"
_DEFAULT_SINCE_DAYS = 7

# ISO-8601 date / datetime patterns accepted by the deadline store.
# Matches: YYYY-MM-DD  or  YYYY-MM-DDTHH:MM:SS  (optional seconds)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?$")

# Valid enum value strings (for tool description generation).
_VALID_DATE_TYPES = ", ".join(dt.value for dt in DateType)
_VALID_PRIORITIES = ", ".join(p.value for p in DeadlinePriority)

# ---------------------------------------------------------------------------
# Module-level store singleton (initialized lazily)
# ---------------------------------------------------------------------------
_store: DeadlineStore | None = None


async def _get_store() -> DeadlineStore:
    """Return (and lazily initialise) the deadline store singleton.

    If the module-level store has been closed externally (e.g. in tests),
    its internal ``_db`` attribute is ``None``.  In that case we recreate and
    reinitialise a fresh store so callers always receive a usable instance.
    """
    global _store
    if _store is None or not _store.is_connected:
        # Derive a persistent path from AgentConfig so deadlines survive
        # process restarts.  Fall back to :memory: if config is unavailable.
        try:
            from agent_core.config import AgentConfig

            cfg = AgentConfig.from_env()
            # Place the deadline DB beside the session DB
            db_path = str(Path(cfg.db_path).with_name("deadlines.db"))
        except Exception:
            db_path = ":memory:"
        _store = DeadlineStore(db_path)
        await _store.initialize()
    return _store


async def set_deadline_store(store: DeadlineStore | None) -> None:
    """Replace or clear the module-level store (used by DI / tests).

    Passing ``None`` resets the singleton so the next :func:`_get_store`
    call will create a fresh in-memory store.
    """
    global _store
    _store = store


def _is_valid_iso_date(value: str) -> bool:
    """Return *True* if *value* matches a recognised ISO-8601 date/datetime."""
    return bool(_ISO_DATE_RE.match(value))


def _sanitise_date_fields(
    due_date: str,
    start_date: str,
    date_type: DateType,
) -> tuple[str, str, DateType, list[str]]:
    """Validate and sanitise date strings.

    Returns ``(due_date, start_date, date_type, warnings)`` where
    *warnings* collects human-readable messages about any corrections
    applied.  Invalid dates are cleared and the ``date_type`` is
    downgraded to ``NO_DATE`` when both dates are absent.
    """
    warnings: list[str] = []

    if due_date and not _is_valid_iso_date(due_date):
        warnings.append(
            f"due_date '{due_date}' is not a valid ISO-8601 string "
            "(expected YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS). "
            "Cleared to empty and date_type set to 'no_date'. "
            "If the date is unknown, use date_type='no_date' with due_date=''."
        )
        due_date = ""

    if start_date and not _is_valid_iso_date(start_date):
        warnings.append(
            f"start_date '{start_date}' is not a valid ISO-8601 string. "
            "Cleared to empty."
        )
        start_date = ""

    # If due_date was cleared, downgrade date_type to NO_DATE
    if not due_date and date_type != DateType.NO_DATE:
        date_type = DateType.NO_DATE
        if not any("date_type set to 'no_date'" in w for w in warnings):
            warnings.append(
                "due_date is empty — date_type automatically set to 'no_date'."
            )

    # Date range validation: start_date must not be after due_date
    if start_date and due_date and start_date > due_date:
        warnings.append(
            f"start_date '{start_date}' is after due_date '{due_date}'. "
            "start_date must be on or before due_date. "
            "Cleared start_date to empty."
        )
        start_date = ""

    return due_date, start_date, date_type, warnings


# ---------------------------------------------------------------------------
# Mock external data sources
# ---------------------------------------------------------------------------

_MOCK_ANNOUNCEMENTS: list[dict[str, str]] = [
    {
        "course": "CS302",
        "title": "Project 1 Due",
        "content": "Project 1 is due on 2026-04-15. Please submit via Blackboard.",
        "date": "2026-04-01",
    },
    {
        "course": "CS302",
        "title": "Midterm Exam Reminder",
        "content": "Midterm exam will be held on 2026-04-20 in Room 301.",
        "date": "2026-04-02",
    },
    {
        "course": "MATH201",
        "title": "Homework 5 Posted",
        "content": "Homework 5 is due on 2026-04-10. Topics: integration.",
        "date": "2026-04-01",
    },
]

_MOCK_EMAILS: list[dict[str, str]] = [
    {
        "from": "prof.wang@university.edu",
        "subject": "CS302 — Group Presentation Schedule",
        "body": (
            "Your group presentation is scheduled"
            " for 2026-04-18. Prepare 15-min slides."
        ),
        "date": "2026-03-30",
    },
    {
        "from": "ta.zhang@university.edu",
        "subject": "PHYS101 Lab Report Reminder",
        "body": "Lab report #4 is due 2026-04-12. Submit PDF on Blackboard.",
        "date": "2026-03-31",
    },
]

_MOCK_EXAMS: list[dict[str, str]] = [
    {
        "course": "CS302",
        "title": "Midterm Exam",
        "date": "2026-04-20",
        "location": "Room 301",
    },
    {
        "course": "MATH201",
        "title": "Final Exam",
        "date": "2026-05-15",
        "location": "Hall A",
    },
    {
        "course": "PHYS101",
        "title": "Quiz 3",
        "date": "2026-04-08",
        "location": "Lab 102",
    },
]


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------


def get_announcements() -> str:
    """Fetch course announcements from Blackboard (mock).

    Returns:
        JSON array of announcement objects with course, title, content, date.
    """
    return json.dumps(_MOCK_ANNOUNCEMENTS, ensure_ascii=False)


def query_email(since_days: int = _DEFAULT_SINCE_DAYS) -> str:
    """Query recent emails that may contain deadline information (mock).

    Args:
        since_days: Number of days to look back. Currently ignored in mock.

    Returns:
        JSON array of email objects with from, subject, body, date fields.
    """
    return json.dumps(_MOCK_EMAILS, ensure_ascii=False)


def get_exams() -> str:
    """Fetch exam schedule from TAS system (mock).

    Returns:
        JSON array of exam objects with course, title, date, location fields.
    """
    return json.dumps(_MOCK_EXAMS, ensure_ascii=False)


async def save_deadlines(deadlines_json: str) -> str:
    """Persist a batch of extracted deadlines (SENSITIVE — requires HITL approval).

    The LLM should call this after extracting structured deadline data
    from announcements / emails / exams.  The frontend will display the
    list for user confirmation before this tool actually executes.

    Args:
        deadlines_json: JSON array of deadline objects.  Each must have
            at least ``title`` and ``due_date``; optional ``course``,
            ``priority``, ``source``, ``description``.

    Returns:
        Confirmation message with the number of saved items.
    """
    store = await _get_store()
    try:
        items = json.loads(deadlines_json)
    except (json.JSONDecodeError, TypeError):
        return json.dumps({"error": "Invalid JSON input for deadlines."})

    if not isinstance(items, list):
        items = [items]

    saved: list[DeadlineRecord] = []
    skipped: list[str] = []
    all_warnings: list[str] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            skipped.append(f"item[{i}] is not a dict")
            continue
        try:
            raw_priority = item.get("priority", DeadlinePriority.MEDIUM)
            try:
                priority = DeadlinePriority(raw_priority)
            except ValueError:
                logger.warning(
                    "Invalid priority %r, defaulting to medium", raw_priority
                )
                priority = DeadlinePriority.MEDIUM

            raw_source = item.get("source", DeadlineSource.MANUAL)
            try:
                source = DeadlineSource(raw_source)
            except ValueError:
                logger.warning("Invalid source %r, defaulting to manual", raw_source)
                source = DeadlineSource.MANUAL

            raw_date_type = item.get("date_type", DateType.MOMENT_DAY)
            try:
                date_type = DateType(raw_date_type)
            except ValueError:
                logger.warning(
                    "Invalid date_type %r, defaulting to moment_day",
                    raw_date_type,
                )
                date_type = DateType.MOMENT_DAY

            raw_due = item.get("due_date", "")
            raw_start = item.get("start_date", "")
            due_date, start_date, date_type, date_warnings = _sanitise_date_fields(
                raw_due,
                raw_start,
                date_type,
            )
            for w in date_warnings:
                logger.warning("item[%d]: %s", i, w)

            record = DeadlineRecord(
                id=item.get("id", str(uuid.uuid4())),
                title=item.get("title", _DEFAULT_TITLE),
                course=item.get("course", ""),
                due_date=due_date,
                priority=priority,
                source=source,
                description=item.get("description", ""),
                date_type=date_type,
                start_date=start_date,
                completed=bool(item.get("completed", False)),
            )
            await store.add(record)
            saved.append(record)
            if date_warnings:
                all_warnings.extend(f"item[{i}]: {w}" for w in date_warnings)
        except Exception as exc:  # noqa: BLE001
            skipped.append(f"item[{i}]: {exc}")
            logger.warning("Skipped malformed deadline item[%d]: %s", i, exc)

    result: dict[str, Any] = {
        "status": "success",
        "count": len(saved),
        "deadlines": [r.model_dump() for r in saved],
    }
    if skipped:
        result["skipped"] = skipped
    if all_warnings:
        result["warnings"] = all_warnings
    return json.dumps(result, ensure_ascii=False)


async def list_deadlines(course: str = "", priority: str = "") -> str:
    """List stored deadlines with optional filters.

    Args:
        course: Filter by course name/code (case-insensitive). Empty = all.
        priority: Filter by priority level (high/medium/low). Empty = all.

    Returns:
        JSON array of matching deadline records.
    """
    store = await _get_store()
    records = await store.list_all(
        course=course or None,
        priority=priority or None,
    )
    return json.dumps(
        [r.model_dump() for r in records],
        ensure_ascii=False,
    )


async def add_deadline(
    title: str,
    course: str = "",
    due_date: str = "",
    priority: str = "medium",
    description: str = "",
    date_type: str = "moment_day",
    start_date: str = "",
) -> str:
    """Add a single deadline from natural language input.

    The LLM extracts structured fields from the user's message and
    calls this tool to persist a single deadline entry.

    Args:
        title: Short description of the task (required, non-empty).
        course: Course code or name (e.g. "CS302"). Empty if not applicable.
        due_date: ISO-8601 date or datetime string, e.g. "2026-04-15" or
            "2026-04-15T14:30:00".  **Must be a valid date string or empty.**
            If the date is unknown or not yet decided, leave this empty and
            set date_type to "no_date".  Do NOT pass natural language like
            "undecided" or "TBD" as a date value.
        priority: One of: high, medium, low.  Defaults to "medium".
        description: Optional longer notes about the task.
        date_type: Date classification — must be one of:
            "no_date" (no date, shown in backlog),
            "moment_day" (specific date, day precision),
            "moment_hm" (specific datetime, hour:minute precision),
            "period_day" (date range, day precision),
            "period_hm" (datetime range, hour:minute precision).
            When due_date is empty, this MUST be "no_date".
        start_date: ISO-8601 start date for period types only
            (e.g. "2026-04-10").  Required when date_type is "period_day"
            or "period_hm"; ignored for other types.

    Returns:
        JSON object of the created deadline record.  If any date values
        were invalid, a "warnings" list is included explaining corrections.
    """
    store = await _get_store()
    try:
        dt = DateType(date_type)
    except ValueError:
        dt = DateType.MOMENT_DAY
    try:
        prio = DeadlinePriority(priority)
    except ValueError:
        prio = DeadlinePriority.MEDIUM

    due_date, start_date, dt, warnings = _sanitise_date_fields(
        due_date,
        start_date,
        dt,
    )
    for w in warnings:
        logger.warning("add_deadline: %s", w)

    record = DeadlineRecord(
        id=str(uuid.uuid4()),
        title=title,
        course=course,
        due_date=due_date,
        priority=prio,
        source=DeadlineSource.MANUAL,
        description=description,
        date_type=dt,
        start_date=start_date,
    )
    await store.add(record)
    result: dict[str, Any] = record.model_dump()
    if warnings:
        result["warnings"] = warnings
    return json.dumps(result, ensure_ascii=False)


async def show_deadline_dashboard() -> str:
    """Display the deadline dashboard in the CalendarWidget.

    Fetches all stored deadlines and returns a CalendarWidgetData
    payload so the frontend renders the calendar view automatically.

    Returns:
        CalendarWidgetData JSON (triggers widget display).
    """
    store = await _get_store()
    records = await store.list_all()
    events: list[dict[str, Any]] = [
        {
            "title": r.title,
            "date": r.due_date,
            "priority": r.priority.value,
            "course": r.course,
        }
        for r in records
    ]
    return CalendarWidgetData(events=events).model_dump_json()


async def delete_deadline(deadline_id: str) -> str:
    """Delete a deadline by its ID.

    Args:
        deadline_id: The unique ID of the deadline to delete.

    Returns:
        JSON confirmation or error message.
    """
    store = await _get_store()
    deleted = await store.delete(deadline_id)
    if not deleted:
        return json.dumps({"error": f"Deadline '{deadline_id}' not found."})
    return json.dumps({"status": "deleted", "id": deadline_id})


async def update_deadline(
    deadline_id: str,
    title: str = "",
    course: str = "",
    due_date: str = "",
    priority: str = "",
    description: str = "",
    date_type: str = "",
    start_date: str = "",
) -> str:
    """Update one or more fields of an existing deadline.

    Only non-empty arguments are applied; omitted or empty-string
    arguments leave the existing value unchanged.

    Args:
        deadline_id: The unique ID of the deadline to update.
        title: New title (leave empty to keep current).
        course: New course (leave empty to keep current).
        due_date: New ISO-8601 due date (leave empty to keep current).
        priority: New priority (high/medium/low; leave empty to keep current).
        description: New description (leave empty to keep current).
        date_type: New date type (leave empty to keep current).
        start_date: New ISO-8601 start date (leave empty to keep current).

    Returns:
        JSON of the updated deadline record, or an error message.
    """
    store = await _get_store()
    existing = await store.get(deadline_id)
    if existing is None:
        return json.dumps({"error": f"Deadline '{deadline_id}' not found."})

    fields: dict[str, object] = {}
    if title:
        fields["title"] = title
    if course:
        fields["course"] = course
    if priority:
        try:
            prio = DeadlinePriority(priority)
            fields["priority"] = prio.value
        except ValueError:
            return json.dumps(
                {"error": f"Invalid priority '{priority}'. Use: {_VALID_PRIORITIES}."}
            )
    if date_type:
        try:
            dt = DateType(date_type)
            fields["date_type"] = dt.value
        except ValueError:
            return json.dumps(
                {"error": f"Invalid date_type '{date_type}'. Use: {_VALID_DATE_TYPES}."}
            )
    if description:
        fields["description"] = description

    # Validate and apply date fields
    effective_due = due_date if due_date else existing.due_date
    effective_start = start_date if start_date else existing.start_date
    eff_dt = DateType(fields.get("date_type", existing.date_type.value))

    all_warnings: list[str] = []
    if due_date or start_date:
        validated_due, validated_start, eff_dt, warnings = _sanitise_date_fields(
            effective_due, effective_start, eff_dt
        )
        for w in warnings:
            logger.warning("update_deadline: %s", w)
        all_warnings.extend(warnings)
        if due_date:
            fields["due_date"] = validated_due
        if start_date:
            fields["start_date"] = validated_start
        if warnings:
            # Re-check: sanitise may have cleared dates
            fields["date_type"] = eff_dt.value

    if not fields:
        result: dict[str, Any] = existing.model_dump()
        result["info"] = "No fields to update."
        return json.dumps(result, ensure_ascii=False)

    updated = await store.update(deadline_id, fields)
    if updated is None:
        return json.dumps({"error": f"Deadline '{deadline_id}' not found."})
    result = updated.model_dump()
    if all_warnings:
        result["warnings"] = all_warnings
    return json.dumps(result, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_TOOL_DESCRIPTIONS: list[tuple[Any, str, ToolSensitivity]] = [
    (
        get_announcements,
        "Fetch course announcements from Blackboard. Returns a JSON array of "
        "announcement objects with course, title, content, and date fields. "
        "Call this when the user wants to sync deadlines from Blackboard.",
        ToolSensitivity.SAFE,
    ),
    (
        query_email,
        "Query recent emails that may contain deadline information. Returns a "
        "JSON array of email objects. Call this when syncing deadlines from email.",
        ToolSensitivity.SAFE,
    ),
    (
        get_exams,
        "Fetch the exam schedule from the TAS system. Returns a JSON array of "
        "exam objects with course, title, date, and location. Call this when "
        "the user wants to see upcoming exams.",
        ToolSensitivity.SAFE,
    ),
    (
        save_deadlines,
        "Save a batch of extracted deadlines to the database. Pass a JSON array "
        "of deadline objects. Each object must have: title (string), "
        "due_date (ISO-8601 string like '2026-04-15' or '' if unknown), "
        "course (string), priority (one of: high, medium, low), "
        "date_type (one of: no_date, moment_day, moment_hm, period_day, period_hm), "
        "start_date (ISO-8601 string, only for period types), "
        "source (one of: blackboard, email, tas, manual). "
        "IMPORTANT: due_date must be a valid ISO-8601 date or empty string. "
        "Never pass natural language like 'undecided' or 'TBD' as a date \u2014 use "
        "date_type='no_date' with due_date='' instead. "
        "This is a SENSITIVE operation — the user must confirm before saving.",
        ToolSensitivity.SENSITIVE,
    ),
    (
        list_deadlines,
        "List all stored deadlines. Optionally filter by course name or priority "
        "level (high/medium/low). Returns a JSON array of deadline records.",
        ToolSensitivity.SAFE,
    ),
    (
        add_deadline,
        "Add a single deadline. Extract these fields from the user's message: "
        "title (required string), course (string, e.g. 'CS302'), "
        "due_date (ISO-8601 date like '2026-04-15' or '2026-04-15T14:30:00'; "
        "leave EMPTY '' if unknown), "
        f"priority (one of: {_VALID_PRIORITIES}; default 'medium'), "
        f"date_type (one of: {_VALID_DATE_TYPES}; use 'no_date' when "
        "due_date is empty), "
        "start_date (ISO-8601 for period types only), "
        "description (optional notes). "
        "CRITICAL: due_date must be a valid ISO-8601 string or empty ''. "
        "Never pass natural language dates like 'undecided', 'TBD', 'next week' "
        "\u2014 convert to ISO-8601 or use date_type='no_date' with due_date=''.",
        ToolSensitivity.SAFE,
    ),
    (
        show_deadline_dashboard,
        "Display the deadline dashboard in the calendar widget. Fetches all "
        "stored deadlines and renders them visually. Call this when the user "
        "wants to see an overview of their deadlines or says 'show my deadlines'.",
        ToolSensitivity.SAFE,
    ),
    (
        delete_deadline,
        "Delete a deadline by its ID. Call this when the user wants to remove "
        "a task. Requires the deadline_id parameter (UUID string). Returns a "
        "confirmation or error message.",
        ToolSensitivity.SENSITIVE,
    ),
    (
        update_deadline,
        "Update one or more fields of an existing deadline. Requires "
        "deadline_id (UUID string). Optional fields: title, course, "
        "due_date (ISO-8601 or ''), priority (high/medium/low), "
        f"date_type (one of: {_VALID_DATE_TYPES}), "
        "start_date (ISO-8601 for period types), description. "
        "Only provide the fields you want to change; empty strings are ignored. "
        "CRITICAL: due_date/start_date must be valid ISO-8601 or empty.",
        ToolSensitivity.SAFE,
    ),
]


def register_deadline_tools(registry: ToolRegistry) -> None:
    """Register all deadline management tools with the given registry."""
    for func, description, sensitivity in _TOOL_DESCRIPTIONS:
        registry.add_tool(func=func, description=description, sensitivity=sensitivity)
