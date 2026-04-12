"""Tests for the deadline service layer.

Validates business logic in :class:`DeadlineService` independently of
the HTTP / tool-function adapters, ensuring that the single source of
truth for deadline rules is well-covered.
"""

import pytest

from agent_core.models.deadline import (
    DateType,
    DeadlinePriority,
    DeadlineRecord,
    DeadlineSource,
)
from agent_core.persistence.deadline_store import DeadlineStore
from agent_core.services.deadline_service import (
    DeadlineNotFoundError,
    DeadlineService,
    DeadlineValidationError,
    build_record_from_dict,
    is_valid_iso_date,
    sanitise_date_fields,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def store():
    """In-memory DeadlineStore for isolated testing."""
    s = DeadlineStore(":memory:")
    await s.initialize()
    yield s
    await s.close()


@pytest.fixture
async def svc(store: DeadlineStore):
    """DeadlineService backed by an in-memory store."""
    return DeadlineService(store)


# ---------------------------------------------------------------------------
# Pure helper tests
# ---------------------------------------------------------------------------


class TestIsValidIsoDate:
    """Tests for :func:`is_valid_iso_date`."""

    def test_date_only(self) -> None:
        assert is_valid_iso_date("2026-04-15") is True

    def test_datetime_hm(self) -> None:
        assert is_valid_iso_date("2026-04-15T14:30") is True

    def test_datetime_hms(self) -> None:
        assert is_valid_iso_date("2026-04-15T14:30:00") is True

    def test_empty(self) -> None:
        assert is_valid_iso_date("") is False

    def test_natural_language(self) -> None:
        assert is_valid_iso_date("next week") is False

    def test_tbd(self) -> None:
        assert is_valid_iso_date("TBD") is False


class TestSanitiseDateFields:
    """Tests for :func:`sanitise_date_fields`."""

    def test_valid_dates_pass_through(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "2026-04-15", "2026-04-01", DateType.PERIOD_DAY
        )
        assert due == "2026-04-15"
        assert start == "2026-04-01"
        assert dt == DateType.PERIOD_DAY
        assert warnings == []

    def test_bad_due_date_cleared(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "pending", "", DateType.MOMENT_DAY
        )
        assert due == ""
        assert dt == DateType.NO_DATE
        assert any("pending" in w for w in warnings)

    def test_bad_start_date_cleared(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "2026-04-15", "someday", DateType.PERIOD_DAY
        )
        assert start == ""
        assert len(warnings) == 1

    def test_no_date_stays(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "", "", DateType.NO_DATE
        )
        assert dt == DateType.NO_DATE
        assert warnings == []

    def test_start_after_due_cleared(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "2026-04-10", "2026-04-15", DateType.PERIOD_DAY
        )
        assert start == ""
        assert any("after" in w for w in warnings)

    def test_equal_dates_ok(self) -> None:
        due, start, dt, warnings = sanitise_date_fields(
            "2026-04-10", "2026-04-10", DateType.PERIOD_DAY
        )
        assert start == "2026-04-10"
        assert warnings == []


class TestBuildRecordFromDict:
    """Tests for :func:`build_record_from_dict`."""

    def test_minimal_dict(self) -> None:
        record, warnings = build_record_from_dict({"title": "HW1"})
        assert record.title == "HW1"
        assert record.priority == DeadlinePriority.MEDIUM
        assert record.source == DeadlineSource.MANUAL
        assert record.id  # UUID generated

    def test_full_dict(self) -> None:
        record, warnings = build_record_from_dict({
            "title": "Project",
            "course": "CS302",
            "due_date": "2026-04-15",
            "priority": "high",
            "source": "blackboard",
            "date_type": "moment_day",
            "description": "Submit via BB",
        })
        assert record.priority == DeadlinePriority.HIGH
        assert record.source == DeadlineSource.BLACKBOARD
        assert record.date_type == DateType.MOMENT_DAY
        assert warnings == []

    def test_invalid_priority_defaults(self) -> None:
        record, warnings = build_record_from_dict({
            "title": "Test", "priority": "URGENT"
        })
        assert record.priority == DeadlinePriority.MEDIUM

    def test_invalid_date_type_defaults(self) -> None:
        record, warnings = build_record_from_dict({
            "title": "Test", "date_type": "bogus"
        })
        # date_type defaults to MOMENT_DAY, but no due_date -> downgraded to NO_DATE
        assert record.date_type == DateType.NO_DATE

    def test_invalid_date_produces_warning(self) -> None:
        record, warnings = build_record_from_dict({
            "title": "Test", "due_date": "TBD"
        })
        assert record.due_date == ""
        assert record.date_type == DateType.NO_DATE
        assert len(warnings) >= 1

    def test_empty_title_gets_default(self) -> None:
        record, _ = build_record_from_dict({})
        assert record.title == "Untitled"


# ---------------------------------------------------------------------------
# Service — create
# ---------------------------------------------------------------------------


class TestServiceCreate:
    """Tests for typed :meth:`DeadlineService.create`."""

    @pytest.mark.asyncio
    async def test_create_basic(self, svc: DeadlineService) -> None:
        record, warnings = await svc.create(
            title="HW1", due_date="2026-04-15"
        )
        assert record.title == "HW1"
        assert record.due_date == "2026-04-15"
        assert record.id
        assert warnings == []

    @pytest.mark.asyncio
    async def test_create_with_all_fields(self, svc: DeadlineService) -> None:
        record, _ = await svc.create(
            title="Sprint",
            course="CS302",
            due_date="2026-04-20",
            priority=DeadlinePriority.HIGH,
            description="Important",
            date_type=DateType.PERIOD_DAY,
            start_date="2026-04-10",
        )
        assert record.priority == DeadlinePriority.HIGH
        assert record.date_type == DateType.PERIOD_DAY
        assert record.start_date == "2026-04-10"

    @pytest.mark.asyncio
    async def test_create_invalid_date_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineValidationError, match="due_date"):
            await svc.create(title="Bad", due_date="not-a-date")

    @pytest.mark.asyncio
    async def test_create_range_violation_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineValidationError, match="start_date"):
            await svc.create(
                title="Bad",
                due_date="2026-04-10",
                start_date="2026-04-15",
                date_type=DateType.PERIOD_DAY,
            )


class TestServiceCreateFromDict:
    """Tests for :meth:`DeadlineService.create_from_dict`."""

    @pytest.mark.asyncio
    async def test_basic(self, svc: DeadlineService) -> None:
        record, warnings = await svc.create_from_dict(
            {"title": "Read Book", "due_date": "2026-04-20"}
        )
        assert record.title == "Read Book"
        assert warnings == []

    @pytest.mark.asyncio
    async def test_invalid_date_sanitised(self, svc: DeadlineService) -> None:
        record, warnings = await svc.create_from_dict(
            {"title": "Test", "due_date": "undecided"}
        )
        assert record.due_date == ""
        assert record.date_type == DateType.NO_DATE
        assert len(warnings) >= 1


# ---------------------------------------------------------------------------
# Service — list / get
# ---------------------------------------------------------------------------


class TestServiceRead:
    """Tests for read operations."""

    @pytest.mark.asyncio
    async def test_list_empty(self, svc: DeadlineService) -> None:
        records = await svc.list_deadlines()
        assert records == []

    @pytest.mark.asyncio
    async def test_list_with_data(self, svc: DeadlineService) -> None:
        await svc.create(title="A", due_date="2026-04-10")
        await svc.create(title="B", due_date="2026-04-20")
        records = await svc.list_deadlines()
        assert len(records) == 2

    @pytest.mark.asyncio
    async def test_list_filter_course(self, svc: DeadlineService) -> None:
        await svc.create(title="A", course="CS302", due_date="2026-04-10")
        await svc.create(title="B", course="MATH201", due_date="2026-04-20")
        records = await svc.list_deadlines(course="CS302")
        assert len(records) == 1
        assert records[0].course == "CS302"

    @pytest.mark.asyncio
    async def test_get_existing(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="X", due_date="2026-04-10")
        fetched = await svc.get(created.id)
        assert fetched.title == "X"

    @pytest.mark.asyncio
    async def test_get_nonexistent_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineNotFoundError):
            await svc.get("no-such-id")


# ---------------------------------------------------------------------------
# Service — update
# ---------------------------------------------------------------------------


class TestServiceUpdate:
    """Tests for :meth:`DeadlineService.update`."""

    @pytest.mark.asyncio
    async def test_update_single_field(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="Old", due_date="2026-04-10")
        updated, warnings = await svc.update(created.id, {"title": "New"})
        assert updated.title == "New"
        assert updated.due_date == "2026-04-10"
        assert warnings == []

    @pytest.mark.asyncio
    async def test_update_empty_dict_returns_existing(
        self, svc: DeadlineService
    ) -> None:
        created, _ = await svc.create(title="Test", due_date="2026-04-10")
        updated, warnings = await svc.update(created.id, {})
        assert updated.title == "Test"
        assert warnings == []

    @pytest.mark.asyncio
    async def test_update_nonexistent_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineNotFoundError):
            await svc.update("no-such-id", {"title": "X"})

    @pytest.mark.asyncio
    async def test_update_invalid_date_raises(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="T", due_date="2026-04-15")
        with pytest.raises(DeadlineValidationError, match="due_date"):
            await svc.update(created.id, {"due_date": "not-a-date"})

    @pytest.mark.asyncio
    async def test_update_date_range_violation_raises(
        self, svc: DeadlineService
    ) -> None:
        created, _ = await svc.create(
            title="T",
            due_date="2026-04-15",
            start_date="2026-04-10",
            date_type=DateType.PERIOD_DAY,
        )
        with pytest.raises(DeadlineValidationError, match="start_date"):
            await svc.update(created.id, {"start_date": "2026-04-20"})


class TestServiceUpdateFromTool:
    """Tests for :meth:`DeadlineService.update_from_tool`."""

    @pytest.mark.asyncio
    async def test_update_title(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="Old", due_date="2026-04-15")
        updated, warnings = await svc.update_from_tool(created.id, title="New")
        assert updated.title == "New"
        assert warnings == []

    @pytest.mark.asyncio
    async def test_update_invalid_priority_raises(
        self, svc: DeadlineService
    ) -> None:
        created, _ = await svc.create(title="T", due_date="2026-04-15")
        with pytest.raises(DeadlineValidationError, match="priority"):
            await svc.update_from_tool(created.id, priority="urgent")

    @pytest.mark.asyncio
    async def test_update_nonexistent_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineNotFoundError):
            await svc.update_from_tool("no-such-id", title="X")

    @pytest.mark.asyncio
    async def test_update_date_with_sanitisation(
        self, svc: DeadlineService
    ) -> None:
        created, _ = await svc.create(
            title="T",
            due_date="2026-04-15",
            start_date="2026-04-10",
            date_type=DateType.PERIOD_DAY,
        )
        # start_date after due_date -> sanitised (cleared + warning)
        updated, warnings = await svc.update_from_tool(
            created.id, start_date="2026-04-20"
        )
        assert updated.start_date != "2026-04-20"
        assert len(warnings) >= 1

    @pytest.mark.asyncio
    async def test_update_no_fields(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="T", due_date="2026-04-15")
        updated, warnings = await svc.update_from_tool(created.id)
        assert updated.title == "T"
        assert warnings == []


# ---------------------------------------------------------------------------
# Service — delete
# ---------------------------------------------------------------------------


class TestServiceDelete:
    """Tests for :meth:`DeadlineService.delete`."""

    @pytest.mark.asyncio
    async def test_delete_existing(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="ToDelete", due_date="2026-04-10")
        result = await svc.delete(created.id)
        assert result is True
        # Verify gone
        records = await svc.list_deadlines()
        assert len(records) == 0

    @pytest.mark.asyncio
    async def test_delete_nonexistent_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineNotFoundError):
            await svc.delete("no-such-id")


# ---------------------------------------------------------------------------
# Service — toggle completed
# ---------------------------------------------------------------------------


class TestServiceToggleCompleted:
    """Tests for :meth:`DeadlineService.toggle_completed`."""

    @pytest.mark.asyncio
    async def test_toggle_on(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="T", due_date="2026-04-10")
        updated = await svc.toggle_completed(created.id, True)
        assert updated.completed is True

    @pytest.mark.asyncio
    async def test_toggle_off(self, svc: DeadlineService) -> None:
        created, _ = await svc.create(title="T", due_date="2026-04-10")
        await svc.toggle_completed(created.id, True)
        updated = await svc.toggle_completed(created.id, False)
        assert updated.completed is False

    @pytest.mark.asyncio
    async def test_toggle_nonexistent_raises(self, svc: DeadlineService) -> None:
        with pytest.raises(DeadlineNotFoundError):
            await svc.toggle_completed("no-such-id", True)


# ---------------------------------------------------------------------------
# Service — sync
# ---------------------------------------------------------------------------


class TestServiceSync:
    """Tests for sync_preview and sync_commit."""

    @pytest.mark.asyncio
    async def test_preview_all_new(self, svc: DeadlineService) -> None:
        candidates = [
            DeadlineRecord(title="A", due_date="2026-04-20"),
        ]
        new_tasks, duplicates = await svc.sync_preview(candidates)
        assert len(new_tasks) == 1
        assert len(duplicates) == 0

    @pytest.mark.asyncio
    async def test_preview_detects_duplicates(self, svc: DeadlineService) -> None:
        await svc.create(title="HW1", due_date="2026-04-15")
        candidates = [
            DeadlineRecord(title="HW1", due_date="2026-04-15"),
            DeadlineRecord(title="HW2", due_date="2026-04-20"),
        ]
        new_tasks, duplicates = await svc.sync_preview(candidates)
        assert len(new_tasks) == 1
        assert new_tasks[0].title == "HW2"
        assert len(duplicates) == 1

    @pytest.mark.asyncio
    async def test_commit(self, svc: DeadlineService) -> None:
        tasks = [
            DeadlineRecord(title="Task1", due_date="2026-04-25"),
            DeadlineRecord(title="Task2", due_date="2026-04-26"),
        ]
        added = await svc.sync_commit(tasks)
        assert len(added) == 2
        # Verify persistence
        all_items = await svc.list_deadlines()
        assert len(all_items) == 2


# ---------------------------------------------------------------------------
# Service — save_batch
# ---------------------------------------------------------------------------


class TestServiceSaveBatch:
    """Tests for :meth:`DeadlineService.save_batch`."""

    @pytest.mark.asyncio
    async def test_basic_batch(self, svc: DeadlineService) -> None:
        items = [
            {"title": "HW1", "due_date": "2026-04-15", "priority": "high"},
            {"title": "HW2", "due_date": "2026-04-20"},
        ]
        saved, warnings, skipped = await svc.save_batch(items)
        assert len(saved) == 2
        assert saved[0].priority == DeadlinePriority.HIGH
        assert saved[1].priority == DeadlinePriority.MEDIUM

    @pytest.mark.asyncio
    async def test_skips_non_dict(self, svc: DeadlineService) -> None:
        items = ["not-a-dict", {"title": "Valid", "due_date": "2026-04-10"}]
        saved, warnings, skipped = await svc.save_batch(items)
        assert len(saved) == 1
        assert len(skipped) == 1

    @pytest.mark.asyncio
    async def test_invalid_dates_produce_warnings(
        self, svc: DeadlineService
    ) -> None:
        items = [{"title": "T", "due_date": "TBD"}]
        saved, warnings, skipped = await svc.save_batch(items)
        assert len(saved) == 1
        assert saved[0].due_date == ""
        assert len(warnings) >= 1

    @pytest.mark.asyncio
    async def test_empty_batch(self, svc: DeadlineService) -> None:
        saved, warnings, skipped = await svc.save_batch([])
        assert saved == []
        assert warnings == []
        assert skipped == []
