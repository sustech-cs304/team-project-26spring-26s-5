"""Deadline management service — single source of truth for deadline business logic.

Encapsulates validation, date sanitisation, record construction, and
CRUD orchestration.  Both the REST API controller and the LLM tool
functions delegate to this service so that business rules are defined
in exactly one place.
"""

import re
import uuid
from typing import Any

from agent_core.logging_utils import get_logger
from agent_core.models.deadline import (
    DateType,
    DeadlinePriority,
    DeadlineRecord,
    DeadlineSource,
)
from agent_core.persistence.deadline_store import DeadlineStore

logger = get_logger("services.deadline")

# ---------------------------------------------------------------------------
# Constants (single source — no longer duplicated across modules)
# ---------------------------------------------------------------------------
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?$")

VALID_DATE_TYPES = ", ".join(dt.value for dt in DateType)
VALID_PRIORITIES = ", ".join(p.value for p in DeadlinePriority)


# ---------------------------------------------------------------------------
# Pure helpers (stateless — can be imported/tested independently)
# ---------------------------------------------------------------------------


def is_valid_iso_date(value: str) -> bool:
    """Return *True* if *value* matches a recognised ISO-8601 date/datetime."""
    return bool(_ISO_DATE_RE.match(value))


def sanitise_date_fields(
    due_date: str,
    start_date: str,
    date_type: DateType,
) -> tuple[str, str, DateType, list[str]]:
    """Validate and sanitise date strings.

    Returns ``(due_date, start_date, date_type, warnings)`` where
    *warnings* collects human-readable messages about any corrections
    applied.  Invalid dates are cleared and ``date_type`` is
    downgraded to ``NO_DATE`` when both dates are absent.
    """
    warnings: list[str] = []

    if due_date and not is_valid_iso_date(due_date):
        warnings.append(
            f"due_date '{due_date}' is not a valid ISO-8601 string "
            "(expected YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS). "
            "Cleared to empty and date_type set to 'no_date'. "
            "If the date is unknown, use date_type='no_date' with due_date=''."
        )
        due_date = ""

    if start_date and not is_valid_iso_date(start_date):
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


def build_record_from_dict(
    data: dict[str, Any],
    *,
    source: DeadlineSource = DeadlineSource.MANUAL,
) -> tuple[DeadlineRecord, list[str]]:
    """Construct a sanitised :class:`DeadlineRecord` from a loose dict.

    Handles enum parsing with safe fallback defaults, date sanitisation,
    and UUID generation.  Used by both ``save_deadlines`` (batch) and
    ``add_deadline`` (single) code paths.

    Returns:
        ``(record, warnings)`` where *warnings* lists human-readable
        corrections that were applied (e.g. invalid dates cleared).
    """
    title = str(data.get("title", "")).strip() or "Untitled"
    course = str(data.get("course", "")).strip()
    due_date = str(data.get("due_date", "")).strip()
    start_date = str(data.get("start_date", "")).strip()
    description = str(data.get("description", "")).strip()

    # -- enum parsing with safe fallbacks --
    raw_priority = str(data.get("priority", "medium")).strip().lower()
    try:
        priority = DeadlinePriority(raw_priority)
    except ValueError:
        priority = DeadlinePriority.MEDIUM

    raw_dt = str(data.get("date_type", "moment_day")).strip().lower()
    try:
        date_type = DateType(raw_dt)
    except ValueError:
        date_type = DateType.MOMENT_DAY

    raw_source = str(data.get("source", source.value)).strip().lower()
    try:
        src = DeadlineSource(raw_source)
    except ValueError:
        src = source

    # -- date sanitisation --
    due_date, start_date, date_type, warnings = sanitise_date_fields(
        due_date, start_date, date_type
    )

    record = DeadlineRecord(
        id=str(uuid.uuid4()),
        title=title,
        course=course,
        due_date=due_date,
        priority=priority,
        source=src,
        description=description,
        date_type=date_type,
        start_date=start_date,
    )
    return record, warnings


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class DeadlineNotFoundError(Exception):
    """Raised when a deadline ID does not exist in the store."""

    def __init__(self, deadline_id: str) -> None:
        self.deadline_id = deadline_id
        super().__init__(f"Deadline '{deadline_id}' not found.")


class DeadlineValidationError(Exception):
    """Raised when a request payload fails business-rule validation."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


# ---------------------------------------------------------------------------
# Service class
# ---------------------------------------------------------------------------


class DeadlineService:
    """Stateless service encapsulating all deadline business logic.

    Each method receives its parameters explicitly — no hidden globals.
    The caller (API route or tool function) is responsible for:
    * HTTP status codes / JSON serialisation
    * Tool-specific formatting (e.g. ``json.dumps`` for LLM responses)

    Raises:
        DeadlineNotFoundError: When a referenced deadline ID does not exist.
        DeadlineValidationError: When a field value violates a business rule.
    """

    def __init__(self, store: DeadlineStore) -> None:
        self._store = store

    # ----- Create -----

    async def create_from_dict(
        self,
        data: dict[str, Any],
        *,
        source: DeadlineSource = DeadlineSource.MANUAL,
    ) -> tuple[DeadlineRecord, list[str]]:
        """Create a deadline from a loose dict (used by tools).

        Enum values are parsed with safe fallbacks; invalid dates are
        sanitised.

        Returns:
            ``(saved_record, warnings)``
        """
        record, warnings = build_record_from_dict(data, source=source)
        for w in warnings:
            logger.warning("create_from_dict: %s", w)
        saved = await self._store.add(record)
        return saved, warnings

    async def create(
        self,
        *,
        title: str,
        course: str = "",
        due_date: str = "",
        priority: DeadlinePriority = DeadlinePriority.MEDIUM,
        description: str = "",
        date_type: DateType = DateType.MOMENT_DAY,
        start_date: str = "",
        source: DeadlineSource = DeadlineSource.MANUAL,
    ) -> tuple[DeadlineRecord, list[str]]:
        """Create a deadline with typed parameters (used by API).

        Performs ISO-date validation, date-range checks, and persists
        the record.

        Raises:
            DeadlineValidationError: If dates are malformed or range-invalid.
        """
        _strict_validate_iso("due_date", due_date)
        _strict_validate_iso("start_date", start_date)
        _strict_validate_date_range(start_date, due_date)

        record = DeadlineRecord(
            id=str(uuid.uuid4()),
            title=title,
            course=course,
            due_date=due_date,
            priority=priority,
            source=source,
            description=description,
            date_type=date_type,
            start_date=start_date,
        )
        saved = await self._store.add(record)
        return saved, []

    # ----- Read -----

    async def list_deadlines(
        self,
        *,
        course: str | None = None,
        priority: str | None = None,
    ) -> list[DeadlineRecord]:
        """List deadlines, optionally filtered by course or priority."""
        return await self._store.list_all(course=course, priority=priority)

    async def get(self, deadline_id: str) -> DeadlineRecord:
        """Fetch a single deadline or raise :class:`DeadlineNotFoundError`."""
        record = await self._store.get(deadline_id)
        if record is None:
            raise DeadlineNotFoundError(deadline_id)
        return record

    # ----- Update -----

    async def update(
        self,
        deadline_id: str,
        update_fields: dict[str, object],
    ) -> tuple[DeadlineRecord, list[str]]:
        """Apply a partial update to an existing deadline.

        *update_fields* maps field names to new values.  Empty dict is
        acceptable — returns the current record unchanged.

        Returns:
            ``(updated_record, warnings)``

        Raises:
            DeadlineNotFoundError: If the deadline does not exist.
            DeadlineValidationError: For invalid enum or date values.
        """
        existing = await self._store.get(deadline_id)
        if existing is None:
            raise DeadlineNotFoundError(deadline_id)

        if not update_fields:
            return existing, []

        # Validate ISO dates if being changed
        for field in ("due_date", "start_date"):
            if field in update_fields:
                _strict_validate_iso(field, str(update_fields[field]))

        # Convert bool completed to int for storage
        if "completed" in update_fields:
            update_fields["completed"] = int(update_fields["completed"])

        # Date range validation: resolve effective dates
        effective_start = str(
            update_fields.get("start_date", existing.start_date)
        )
        effective_due = str(
            update_fields.get("due_date", existing.due_date)
        )
        _strict_validate_date_range(effective_start, effective_due)

        updated = await self._store.update(deadline_id, update_fields)
        if updated is None:  # pragma: no cover — should not happen
            raise DeadlineNotFoundError(deadline_id)
        return updated, []

    async def update_from_tool(
        self,
        deadline_id: str,
        *,
        title: str = "",
        course: str = "",
        due_date: str = "",
        priority: str = "",
        description: str = "",
        date_type: str = "",
        start_date: str = "",
    ) -> tuple[DeadlineRecord, list[str]]:
        """Update a deadline from LLM tool parameters.

        Empty-string parameters are treated as "no change".  Invalid
        enum values produce error dicts; invalid dates are sanitised
        with warnings.

        Returns:
            ``(updated_record, warnings)``

        Raises:
            DeadlineNotFoundError: If the deadline does not exist.
        """
        existing = await self._store.get(deadline_id)
        if existing is None:
            raise DeadlineNotFoundError(deadline_id)

        fields: dict[str, object] = {}
        if title:
            fields["title"] = title
        if course:
            fields["course"] = course
        if description:
            fields["description"] = description

        if priority:
            try:
                prio = DeadlinePriority(priority)
                fields["priority"] = prio.value
            except ValueError:
                raise DeadlineValidationError(
                    f"Invalid priority '{priority}'. Use: {VALID_PRIORITIES}."
                ) from None

        if date_type:
            try:
                dt = DateType(date_type)
                fields["date_type"] = dt.value
            except ValueError:
                raise DeadlineValidationError(
                    f"Invalid date_type '{date_type}'. Use: {VALID_DATE_TYPES}."
                ) from None

        # Validate and apply date fields
        effective_due = due_date if due_date else existing.due_date
        effective_start = start_date if start_date else existing.start_date
        eff_dt = DateType(fields.get("date_type", existing.date_type.value))

        all_warnings: list[str] = []
        if due_date or start_date:
            validated_due, validated_start, eff_dt, warnings = sanitise_date_fields(
                effective_due, effective_start, eff_dt
            )
            for w in warnings:
                logger.warning("update_from_tool: %s", w)
            all_warnings.extend(warnings)
            if due_date:
                fields["due_date"] = validated_due
            if start_date:
                fields["start_date"] = validated_start
            if warnings:
                fields["date_type"] = eff_dt.value

        if not fields:
            return existing, []

        updated = await self._store.update(deadline_id, fields)
        if updated is None:  # pragma: no cover
            raise DeadlineNotFoundError(deadline_id)
        return updated, all_warnings

    # ----- Delete -----

    async def delete(self, deadline_id: str) -> bool:
        """Delete a deadline. Returns *True* if a record was removed.

        Raises:
            DeadlineNotFoundError: If the deadline does not exist.
        """
        deleted = await self._store.delete(deadline_id)
        if not deleted:
            raise DeadlineNotFoundError(deadline_id)
        return True

    # ----- Toggle completed -----

    async def toggle_completed(
        self,
        deadline_id: str,
        completed: bool,
    ) -> DeadlineRecord:
        """Set the completed flag on a deadline.

        Raises:
            DeadlineNotFoundError: If the deadline does not exist.
        """
        updated = await self._store.toggle_completed(deadline_id, completed)
        if updated is None:
            raise DeadlineNotFoundError(deadline_id)
        return updated

    # ----- Sync (preview + commit) -----

    async def sync_preview(
        self,
        candidates: list[DeadlineRecord],
    ) -> tuple[list[DeadlineRecord], list[dict[str, Any]]]:
        """Preview which candidates are new vs duplicates.

        Returns:
            ``(new_tasks, duplicate_entries)`` where each duplicate
            entry has ``candidate`` and ``existing_id`` keys.
        """
        new_tasks: list[DeadlineRecord] = []
        duplicates: list[dict[str, Any]] = []

        for candidate in candidates:
            existing = await self._store.find_duplicate(
                candidate.title, candidate.due_date
            )
            if existing:
                duplicates.append(
                    {"candidate": candidate, "existing_id": existing.id}
                )
            else:
                new_tasks.append(candidate)

        return new_tasks, duplicates

    async def sync_commit(
        self,
        tasks: list[DeadlineRecord],
    ) -> list[DeadlineRecord]:
        """Persist a batch of confirmed tasks."""
        added: list[DeadlineRecord] = []
        for task in tasks:
            saved = await self._store.add(task)
            added.append(saved)
        return added

    # ----- Batch save (from tools) -----

    async def save_batch(
        self,
        items: list[dict[str, Any]],
    ) -> tuple[list[DeadlineRecord], list[str], list[str]]:
        """Save a batch of loose dicts as deadlines.

        Skips items that are not dicts.

        Returns:
            ``(saved_records, all_warnings, skipped_reasons)``
        """
        saved: list[DeadlineRecord] = []
        all_warnings: list[str] = []
        skipped: list[str] = []

        for item in items:
            if not isinstance(item, dict):
                skipped.append(f"Skipped non-dict item: {item!r}")
                continue

            record, warnings = build_record_from_dict(item)
            for w in warnings:
                logger.warning("save_batch: %s", w)
            all_warnings.extend(warnings)
            persisted = await self._store.add(record)
            saved.append(persisted)

        return saved, all_warnings, skipped


# ---------------------------------------------------------------------------
# Module-level strict validators (raise DeadlineValidationError)
# ---------------------------------------------------------------------------


def _strict_validate_iso(field_name: str, value: str) -> None:
    """Raise :class:`DeadlineValidationError` if non-empty *value* is not ISO-8601."""
    if value and not is_valid_iso_date(value):
        raise DeadlineValidationError(
            f"Invalid {field_name} '{value}'. "
            "Must be ISO-8601 (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)."
        )


def _strict_validate_date_range(start_date: str, due_date: str) -> None:
    """Raise :class:`DeadlineValidationError` if *start_date* > *due_date*."""
    if start_date and due_date and start_date > due_date:
        raise DeadlineValidationError(
            f"start_date '{start_date}' must be on or before due_date '{due_date}'."
        )
