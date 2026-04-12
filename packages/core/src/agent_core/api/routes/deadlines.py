"""Deadline REST routes — direct CRUD access to stored deadlines.

Provides endpoints for the frontend dashboard to list, delete, toggle
completion, create, update, and preview/commit sync operations on deadlines.
"""

import re
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agent_core.logging_utils import get_logger
from agent_core.models.deadline import (
    DateType,
    DeadlinePriority,
    DeadlineRecord,
    DeadlineSource,
)

logger = get_logger("api.deadlines")

router = APIRouter(prefix="/deadlines", tags=["deadlines"])

_VALID_PRIORITIES = {p.value for p in DeadlinePriority}
_VALID_DATE_TYPES = {dt.value for dt in DateType}
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?$")


# ------------------------------------------------------------------
# Response / Request models
# ------------------------------------------------------------------


class DeadlineListResponse(BaseModel):
    """Response body for the list-deadlines endpoint."""

    deadlines: list[DeadlineRecord]


class DeadlineDeleteResponse(BaseModel):
    """Response body for the delete-deadline endpoint."""

    status: str
    id: str


class ToggleCompleteRequest(BaseModel):
    """Request body to set the completed flag on a deadline."""

    completed: bool


class ToggleCompleteResponse(BaseModel):
    """Response body after toggling a deadline's completed status."""

    id: str
    completed: bool


class UpdateDeadlineRequest(BaseModel):
    """Request body for partial-update of a deadline's fields.

    All fields are optional; only provided fields are updated.
    """

    title: str | None = None
    course: str | None = None
    due_date: str | None = None
    priority: str | None = None
    description: str | None = None
    date_type: str | None = None
    start_date: str | None = None
    completed: bool | None = None


class CreateDeadlineRequest(BaseModel):
    """Request body for creating a new deadline.

    ``title`` is required; all other fields have sensible defaults.
    """

    title: str
    course: str = ""
    due_date: str = ""
    priority: str = "medium"
    description: str = ""
    date_type: str = "moment_day"
    start_date: str = ""


class DuplicateEntry(BaseModel):
    """A candidate that duplicates an existing deadline."""

    candidate: DeadlineRecord
    existing_id: str


class SyncPreviewRequest(BaseModel):
    """Request body for sync-preview: list of candidate deadlines."""

    deadlines: list[DeadlineRecord]


class SyncPreviewResponse(BaseModel):
    """Response body for sync-preview: new vs duplicate breakdown."""

    new_tasks: list[DeadlineRecord]
    duplicate_tasks: list[DuplicateEntry]


class SyncCommitRequest(BaseModel):
    """Request body for sync-commit: tasks the user confirmed to add."""

    tasks: list[DeadlineRecord]


class SyncCommitResponse(BaseModel):
    """Response body after committing sync results."""

    added: list[DeadlineRecord]


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


async def _get_deadline_store():
    """Lazy import to get the module-level store from the tools module."""
    from agent_core.tools.deadline import _get_store

    return await _get_store()


def _validate_date_range(start_date: str, due_date: str) -> None:
    """Raise 422 if *start_date* is after *due_date*.

    Both values must be non-empty for the check to fire.
    """
    if start_date and due_date and start_date > due_date:
        raise HTTPException(
            status_code=422,
            detail=(
                f"start_date '{start_date}' must be on or before due_date '{due_date}'."
            ),
        )


def _validate_iso_date(value: str, field_name: str) -> None:
    """Raise 422 if non-empty *value* is not a valid ISO-8601 date."""
    if value and not _ISO_DATE_RE.match(value):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Invalid {field_name} '{value}'. "
                "Must be ISO-8601 (YYYY-MM-DD or "
                "YYYY-MM-DDTHH:MM:SS)."
            ),
        )


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------


@router.get("", response_model=DeadlineListResponse)
async def list_deadlines(
    course: str | None = None,
    priority: str | None = None,
) -> DeadlineListResponse:
    """List stored deadlines with optional filters.

    Args:
        course: Filter by course (case-insensitive).
        priority: Filter by priority level (case-insensitive; high/medium/low).

    Returns:
        List of matching deadline records.

    Raises:
        HTTPException: 422 if priority is provided but not a valid value.
    """
    normalized_priority: str | None = None
    if priority is not None:
        normalized_priority = priority.strip().lower()
        if normalized_priority not in _VALID_PRIORITIES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Invalid priority '{priority}'. Must be one of: high, medium, low."
                ),
            )
    store = await _get_deadline_store()
    records = await store.list_all(course=course, priority=normalized_priority)
    return DeadlineListResponse(deadlines=records)


@router.post("", response_model=DeadlineRecord, status_code=201)
async def create_deadline(body: CreateDeadlineRequest) -> DeadlineRecord:
    """Create a new deadline.

    Validates priority, date_type, and ensures start_date <= due_date.

    Raises:
        HTTPException: 422 if priority, date_type, or date range is invalid.
    """
    normalized_priority = body.priority.strip().lower()
    if normalized_priority not in _VALID_PRIORITIES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Invalid priority '{body.priority}'. "
                "Must be one of: high, medium, low."
            ),
        )
    normalized_dt = body.date_type.strip().lower()
    if normalized_dt not in _VALID_DATE_TYPES:
        valid_str = ", ".join(sorted(_VALID_DATE_TYPES))
        raise HTTPException(
            status_code=422,
            detail=(
                f"Invalid date_type '{body.date_type}'. Must be one of: {valid_str}."
            ),
        )
    _validate_iso_date(body.due_date, "due_date")
    _validate_iso_date(body.start_date, "start_date")
    _validate_date_range(body.start_date, body.due_date)

    record = DeadlineRecord(
        id=str(uuid.uuid4()),
        title=body.title,
        course=body.course,
        due_date=body.due_date,
        priority=DeadlinePriority(normalized_priority),
        source=DeadlineSource.MANUAL,
        description=body.description,
        date_type=DateType(normalized_dt),
        start_date=body.start_date,
    )
    store = await _get_deadline_store()
    saved = await store.add(record)
    return saved


@router.delete("/{deadline_id}", response_model=DeadlineDeleteResponse)
async def delete_deadline(deadline_id: str) -> DeadlineDeleteResponse:
    """Delete a deadline by ID.

    Raises:
        HTTPException: 404 if the deadline does not exist.
    """
    store = await _get_deadline_store()
    deleted = await store.delete(deadline_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Deadline not found")
    return DeadlineDeleteResponse(status="deleted", id=deadline_id)


@router.patch("/{deadline_id}/complete", response_model=ToggleCompleteResponse)
async def toggle_complete(
    deadline_id: str, body: ToggleCompleteRequest
) -> ToggleCompleteResponse:
    """Toggle the completed status of a deadline.

    Raises:
        HTTPException: 404 if the deadline does not exist.
    """
    store = await _get_deadline_store()
    updated = await store.toggle_completed(deadline_id, body.completed)
    if updated is None:
        raise HTTPException(status_code=404, detail="Deadline not found")
    return ToggleCompleteResponse(id=updated.id, completed=updated.completed)


@router.patch("/{deadline_id}", response_model=DeadlineRecord)
async def update_deadline(
    deadline_id: str, body: UpdateDeadlineRequest
) -> DeadlineRecord:
    """Update one or more fields of a deadline.

    Only the fields provided in the request body are updated; omitted
    fields keep their current values.

    Raises:
        HTTPException: 404 if the deadline does not exist.
        HTTPException: 422 if priority or date_type has an invalid value.
    """
    fields: dict[str, object] = {}
    if body.title is not None:
        fields["title"] = body.title
    if body.course is not None:
        fields["course"] = body.course
    if body.due_date is not None:
        _validate_iso_date(body.due_date, "due_date")
        fields["due_date"] = body.due_date
    if body.priority is not None:
        normalized = body.priority.strip().lower()
        if normalized not in _VALID_PRIORITIES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Invalid priority '{body.priority}'. "
                    "Must be one of: high, medium, low."
                ),
            )
        fields["priority"] = normalized
    if body.description is not None:
        fields["description"] = body.description
    if body.date_type is not None:
        normalized_dt = body.date_type.strip().lower()
        if normalized_dt not in _VALID_DATE_TYPES:
            valid_str = ", ".join(sorted(_VALID_DATE_TYPES))
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Invalid date_type '{body.date_type}'. "
                    f"Must be one of: {valid_str}."
                ),
            )
        fields["date_type"] = normalized_dt
    if body.start_date is not None:
        _validate_iso_date(body.start_date, "start_date")
        fields["start_date"] = body.start_date
    if body.completed is not None:
        fields["completed"] = int(body.completed)

    # Date range validation: resolve effective start/due from update + existing
    store = await _get_deadline_store()
    if body.start_date is not None or body.due_date is not None:
        existing = await store.get(deadline_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Deadline not found")
        effective_start = (
            body.start_date if body.start_date is not None else existing.start_date
        )
        effective_due = (
            body.due_date if body.due_date is not None else existing.due_date
        )
        _validate_date_range(effective_start, effective_due)

    updated = await store.update(deadline_id, fields)
    if updated is None:
        raise HTTPException(status_code=404, detail="Deadline not found")
    return updated


@router.post("/sync-preview", response_model=SyncPreviewResponse)
async def sync_preview(body: SyncPreviewRequest) -> SyncPreviewResponse:
    """Preview which candidate deadlines are new vs duplicates.

    Dedup rule: match on normalised title + due_date.  Candidates whose
    title + due_date already exist in the store are classified as
    duplicates; all others are new.
    """
    store = await _get_deadline_store()
    new_tasks: list[DeadlineRecord] = []
    duplicate_tasks: list[DuplicateEntry] = []

    for candidate in body.deadlines:
        existing = await store.find_duplicate(candidate.title, candidate.due_date)
        if existing:
            duplicate_tasks.append(
                DuplicateEntry(candidate=candidate, existing_id=existing.id)
            )
        else:
            new_tasks.append(candidate)

    return SyncPreviewResponse(new_tasks=new_tasks, duplicate_tasks=duplicate_tasks)


@router.post("/sync-commit", response_model=SyncCommitResponse)
async def sync_commit(body: SyncCommitRequest) -> SyncCommitResponse:
    """Persist the set of tasks the user confirmed after sync preview."""
    store = await _get_deadline_store()
    added: list[DeadlineRecord] = []
    for task in body.tasks:
        saved = await store.add(task)
        added.append(saved)
    return SyncCommitResponse(added=added)
