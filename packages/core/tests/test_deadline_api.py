"""Tests for the deadline REST API endpoints."""

import pytest
from fastapi.testclient import TestClient

from agent_core.api.server import create_app
from agent_core.config import AgentConfig
from agent_core.persistence.deadline_store import DeadlineStore
from agent_core.tools.deadline import set_deadline_store


@pytest.fixture
async def deadline_store():
    """Create an in-memory deadline store for testing."""
    store = DeadlineStore(":memory:")
    await store.initialize()
    await set_deadline_store(store)
    try:
        yield store
    finally:
        await store.close()
        await set_deadline_store(None)


@pytest.fixture
def client() -> TestClient:
    """Create a test client with lifespan context."""
    config = AgentConfig(
        openai_api_key="test-key",
        model_name="gpt-4o-mini",
    )
    app = create_app(config)
    with TestClient(app) as c:
        yield c


class TestDeadlineEndpoints:
    """Tests for /deadlines endpoints."""

    @pytest.mark.asyncio
    async def test_list_empty(self, client: TestClient, deadline_store) -> None:
        response = client.get("/deadlines")
        assert response.status_code == 200
        data = response.json()
        assert data["deadlines"] == []

    @pytest.mark.asyncio
    async def test_list_with_data(self, client: TestClient, deadline_store) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="HW1", course="CS302", due_date="2026-04-10")
        )
        response = client.get("/deadlines")
        assert response.status_code == 200
        deadlines = response.json()["deadlines"]
        assert len(deadlines) == 1
        assert deadlines[0]["title"] == "HW1"

    @pytest.mark.asyncio
    async def test_list_filter_course(self, client: TestClient, deadline_store) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="a", title="A", course="CS302", due_date="2026-04-10")
        )
        await deadline_store.add(
            DeadlineRecord(id="b", title="B", course="MATH201", due_date="2026-04-12")
        )
        response = client.get("/deadlines?course=CS302")
        deadlines = response.json()["deadlines"]
        assert len(deadlines) == 1
        assert deadlines[0]["course"] == "CS302"

    @pytest.mark.asyncio
    async def test_list_filter_priority(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlinePriority, DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(
                id="a",
                title="Exam",
                priority=DeadlinePriority.HIGH,
                due_date="2026-04-20",
            )
        )
        await deadline_store.add(
            DeadlineRecord(
                id="b",
                title="HW",
                priority=DeadlinePriority.LOW,
                due_date="2026-04-25",
            )
        )
        response = client.get("/deadlines?priority=high")
        deadlines = response.json()["deadlines"]
        assert len(deadlines) == 1
        assert deadlines[0]["title"] == "Exam"

    @pytest.mark.asyncio
    async def test_list_filter_priority_case_insensitive(
        self, client: TestClient, deadline_store
    ) -> None:
        """Priority filter should be case-insensitive (HIGH == high)."""
        from agent_core.models.deadline import DeadlinePriority, DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(
                id="a",
                title="Exam",
                priority=DeadlinePriority.HIGH,
                due_date="2026-04-20",
            )
        )
        response = client.get("/deadlines?priority=HIGH")
        assert response.status_code == 200
        deadlines = response.json()["deadlines"]
        assert len(deadlines) == 1

    @pytest.mark.asyncio
    async def test_list_filter_priority_invalid_returns_422(
        self, client: TestClient, deadline_store
    ) -> None:
        """Invalid priority value should return 422."""
        response = client.get("/deadlines?priority=urgent")
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_delete_existing(self, client: TestClient, deadline_store) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Test", due_date="2026-04-10")
        )
        response = client.delete("/deadlines/d1")
        assert response.status_code == 200
        assert response.json()["status"] == "deleted"

        # Verify it's gone
        list_response = client.get("/deadlines")
        assert list_response.json()["deadlines"] == []

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self, client: TestClient, deadline_store) -> None:
        response = client.delete("/deadlines/nonexistent")
        assert response.status_code == 404

    # ------------------------------------------------------------------
    # A006: New fields in list response
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_list_includes_new_fields(
        self, client: TestClient, deadline_store
    ) -> None:
        """GET /deadlines should return date_type, start_date, completed."""
        from agent_core.models.deadline import DateType, DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(
                id="p1",
                title="Sprint",
                date_type=DateType.PERIOD_DAY,
                start_date="2026-04-01",
                due_date="2026-04-15",
            )
        )
        response = client.get("/deadlines")
        d = response.json()["deadlines"][0]
        assert d["date_type"] == "period_day"
        assert d["start_date"] == "2026-04-01"
        assert d["completed"] is False

    # ------------------------------------------------------------------
    # A006: Toggle complete endpoint
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_toggle_complete(self, client: TestClient, deadline_store) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Test", due_date="2026-04-10")
        )
        response = client.patch(
            "/deadlines/d1/complete",
            json={"completed": True},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "d1"
        assert data["completed"] is True

    @pytest.mark.asyncio
    async def test_toggle_complete_nonexistent(
        self, client: TestClient, deadline_store
    ) -> None:
        response = client.patch(
            "/deadlines/nonexistent/complete",
            json={"completed": True},
        )
        assert response.status_code == 404

    # ------------------------------------------------------------------
    # A006: Sync preview endpoint
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_sync_preview_new_and_duplicate(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        # Existing record in store
        await deadline_store.add(
            DeadlineRecord(id="e1", title="HW1", due_date="2026-04-15")
        )
        # Candidates: one duplicate, one new
        candidates = [
            {"title": "HW1", "due_date": "2026-04-15", "course": ""},
            {"title": "HW2", "due_date": "2026-04-20", "course": ""},
        ]
        response = client.post(
            "/deadlines/sync-preview",
            json={"deadlines": candidates},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["new_tasks"]) == 1
        assert data["new_tasks"][0]["title"] == "HW2"
        assert len(data["duplicate_tasks"]) == 1
        assert data["duplicate_tasks"][0]["existing_id"] == "e1"

    @pytest.mark.asyncio
    async def test_sync_preview_all_new(
        self, client: TestClient, deadline_store
    ) -> None:
        candidates = [
            {"title": "Task A", "due_date": "2026-04-20", "course": ""},
        ]
        response = client.post(
            "/deadlines/sync-preview",
            json={"deadlines": candidates},
        )
        data = response.json()
        assert len(data["new_tasks"]) == 1
        assert len(data["duplicate_tasks"]) == 0

    # ------------------------------------------------------------------
    # A006: Sync commit endpoint
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_sync_commit(self, client: TestClient, deadline_store) -> None:
        tasks = [
            {"title": "New Task 1", "due_date": "2026-04-25", "course": "CS302"},
            {"title": "New Task 2", "due_date": "2026-04-26", "course": ""},
        ]
        response = client.post(
            "/deadlines/sync-commit",
            json={"tasks": tasks},
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["added"]) == 2
        # Verify they're persisted
        all_items = await deadline_store.list_all()
        assert len(all_items) == 2

    # ------------------------------------------------------------------
    # A007: Update deadline endpoint
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_update_single_field(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Old Title", due_date="2026-04-10")
        )
        response = client.patch("/deadlines/d1", json={"title": "New Title"})
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "New Title"
        assert data["due_date"] == "2026-04-10"  # unchanged

    @pytest.mark.asyncio
    async def test_update_multiple_fields(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(
                id="d1",
                title="Test",
                course="CS302",
                due_date="2026-04-10",
            )
        )
        response = client.patch(
            "/deadlines/d1",
            json={"title": "Updated", "course": "MATH201", "priority": "high"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Updated"
        assert data["course"] == "MATH201"
        assert data["priority"] == "high"

    @pytest.mark.asyncio
    async def test_update_nonexistent_returns_404(
        self, client: TestClient, deadline_store
    ) -> None:
        response = client.patch("/deadlines/nonexistent", json={"title": "X"})
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_update_invalid_priority_returns_422(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Test", due_date="2026-04-10")
        )
        response = client.patch("/deadlines/d1", json={"priority": "urgent"})
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_update_invalid_date_type_returns_422(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Test", due_date="2026-04-10")
        )
        response = client.patch("/deadlines/d1", json={"date_type": "invalid"})
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_update_date_type_valid(
        self, client: TestClient, deadline_store
    ) -> None:
        from agent_core.models.deadline import DeadlineRecord

        await deadline_store.add(
            DeadlineRecord(id="d1", title="Test", due_date="2026-04-10")
        )
        response = client.patch(
            "/deadlines/d1", json={"date_type": "no_date", "due_date": ""}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["date_type"] == "no_date"
        assert data["due_date"] == ""
