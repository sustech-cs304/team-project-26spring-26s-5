"""SQLite-backed deadline persistence.

Provides async CRUD for academic deadline records.  Designed as a
lightweight module that can share the same database file as the
session store or use its own.
"""

import uuid

import aiosqlite

from agent_core.logging_utils import get_logger
from agent_core.models.deadline import (
    DateType,
    DeadlinePriority,
    DeadlineRecord,
    DeadlineSource,
)

logger = get_logger("persistence.deadline")

_DEADLINE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS deadlines (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    course      TEXT NOT NULL DEFAULT '',
    due_date    TEXT NOT NULL DEFAULT '',
    priority    TEXT NOT NULL DEFAULT 'medium',
    source      TEXT NOT NULL DEFAULT 'manual',
    description TEXT NOT NULL DEFAULT '',
    date_type   TEXT NOT NULL DEFAULT 'moment_day',
    start_date  TEXT NOT NULL DEFAULT '',
    completed   INTEGER NOT NULL DEFAULT 0
);
"""

# Columns added in A006 panel upgrade — applied via ALTER TABLE for
# databases created before this migration.
_MIGRATION_COLUMNS: list[tuple[str, str]] = [
    ("date_type", "TEXT NOT NULL DEFAULT 'moment_day'"),
    ("start_date", "TEXT NOT NULL DEFAULT ''"),
    ("completed", "INTEGER NOT NULL DEFAULT 0"),
]


class DeadlineStore:
    """Async SQLite store for academic deadlines.

    Usage::

        store = DeadlineStore(":memory:")
        await store.initialize()
        await store.add(DeadlineRecord(id="...", title="HW1", ...))
        items = await store.list_all()
        await store.close()
    """

    def __init__(self, db_path: str = "deadlines.db") -> None:
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    @property
    def is_connected(self) -> bool:
        """Return *True* if the underlying database connection is open."""
        return self._db is not None

    async def initialize(self) -> None:
        """Open DB connection, ensure schema exists, and run migrations."""
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(_DEADLINE_SCHEMA_SQL)
        await self._db.commit()
        await self._run_migrations()
        logger.info(f"Deadline store initialized at {self.db_path}")

    async def close(self) -> None:
        """Close the database connection."""
        if self._db:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        """Active database connection."""
        if self._db is None:
            raise RuntimeError(
                "DeadlineStore not initialized — call initialize() first"
            )
        return self._db

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    async def add(self, record: DeadlineRecord) -> DeadlineRecord:
        """Insert a new deadline.  Generates an id if empty."""
        if not record.id:
            record = record.model_copy(update={"id": str(uuid.uuid4())})
        await self.db.execute(
            "INSERT INTO deadlines"
            " (id, title, course, due_date,"
            " priority, source, description,"
            " date_type, start_date, completed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record.id,
                record.title,
                record.course,
                record.due_date,
                record.priority.value,
                record.source.value,
                record.description,
                record.date_type.value,
                record.start_date,
                int(record.completed),
            ),
        )
        await self.db.commit()
        return record

    async def list_all(
        self,
        course: str | None = None,
        priority: str | None = None,
    ) -> list[DeadlineRecord]:
        """Return deadlines, optionally filtered.

        Args:
            course: Filter by course name
                (case-insensitive).
            priority: If given, only return deadlines matching this priority level.
        """
        query = "SELECT * FROM deadlines"
        params: list[str] = []
        clauses: list[str] = []

        if course:
            clauses.append("LOWER(course) = LOWER(?)")
            params.append(course)
        if priority:
            clauses.append("priority = ?")
            params.append(priority)

        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY due_date ASC"

        async with self.db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_record(r) for r in rows]

    async def get(self, deadline_id: str) -> DeadlineRecord | None:
        """Fetch a single deadline by ID."""
        async with self.db.execute(
            "SELECT * FROM deadlines WHERE id = ?", (deadline_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return self._row_to_record(row) if row else None

    async def delete(self, deadline_id: str) -> bool:
        """Delete a deadline.  Returns True if a row was removed."""
        cursor = await self.db.execute(
            "DELETE FROM deadlines WHERE id = ?", (deadline_id,)
        )
        await self.db.commit()
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _run_migrations(self) -> None:
        """Add columns introduced after initial schema (idempotent)."""
        async with self.db.execute("PRAGMA table_info(deadlines)") as cur:
            existing = {row["name"] for row in await cur.fetchall()}
        for col_name, col_def in _MIGRATION_COLUMNS:
            if col_name not in existing:
                await self.db.execute(
                    f"ALTER TABLE deadlines ADD COLUMN {col_name} {col_def}"
                )
                logger.info(f"Migrated: added column {col_name}")
        await self.db.commit()

    async def toggle_completed(
        self, deadline_id: str, completed: bool
    ) -> DeadlineRecord | None:
        """Set the completed status of a deadline.

        Returns the updated record, or ``None`` if the id does not exist.
        """
        record = await self.get(deadline_id)
        if record is None:
            return None
        await self.db.execute(
            "UPDATE deadlines SET completed = ? WHERE id = ?",
            (int(completed), deadline_id),
        )
        await self.db.commit()
        return record.model_copy(update={"completed": completed})

    async def update(
        self, deadline_id: str, fields: dict[str, object]
    ) -> DeadlineRecord | None:
        """Update specific columns of an existing deadline.

        *fields* maps column names to new values.  Only whitelisted
        columns are accepted; unknown keys are silently ignored.

        Returns the updated record, or ``None`` if the id does not exist.
        """
        _ALLOWED_COLUMNS = {
            "title",
            "course",
            "due_date",
            "priority",
            "source",
            "description",
            "date_type",
            "start_date",
            "completed",
        }
        to_update = {k: v for k, v in fields.items() if k in _ALLOWED_COLUMNS}
        if not to_update:
            return await self.get(deadline_id)

        record = await self.get(deadline_id)
        if record is None:
            return None

        set_clause = ", ".join(f"{col} = ?" for col in to_update)
        values = list(to_update.values())
        values.append(deadline_id)

        await self.db.execute(
            f"UPDATE deadlines SET {set_clause} WHERE id = ?",  # noqa: S608
            values,
        )
        await self.db.commit()
        return await self.get(deadline_id)

    async def find_duplicate(self, title: str, due_date: str) -> DeadlineRecord | None:
        """Find an existing deadline with the same title and due_date.

        Comparison is case-insensitive on title. Returns the first match
        or ``None``.
        """
        async with self.db.execute(
            "SELECT * FROM deadlines WHERE LOWER(title) = LOWER(?) AND due_date = ?",
            (title, due_date),
        ) as cursor:
            row = await cursor.fetchone()
        return self._row_to_record(row) if row else None

    @staticmethod
    def _row_to_record(row: aiosqlite.Row) -> DeadlineRecord:
        return DeadlineRecord(
            id=row["id"],
            title=row["title"],
            course=row["course"],
            due_date=row["due_date"],
            priority=DeadlinePriority(row["priority"]),
            source=DeadlineSource(row["source"]),
            description=row["description"],
            date_type=DateType(row["date_type"]),
            start_date=row["start_date"],
            completed=bool(row["completed"]),
        )
