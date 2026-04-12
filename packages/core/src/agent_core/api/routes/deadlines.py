"""Deadline REST routes — direct CRUD access to stored deadlines.

Provides endpoints for the frontend dashboard to list, delete, toggle
completion, and preview/commit sync operations on deadlines.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agent_core.logging_utils import get_logger
from agent_core.models.deadline import DeadlinePriority, DeadlineRecord

logger = get_logger("api.deadlines")

router = APIRouter(prefix="/deadlines", tags=["deadlines"])

_VALID_PRIORITIES = {p.value for p in DeadlinePriority}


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
