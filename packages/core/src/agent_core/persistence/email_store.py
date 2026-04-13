"""SQLite-backed persistence for emails and attachments.

Stores email metadata in the ``emails`` table and attachment metadata
in the ``attachments`` table.  Actual attachment / HTML files live on
disk; this module only tracks their paths and sizes.

Usage::

    store = EmailStore(":memory:")
    await store.initialize()
    await store.upsert_email(record)
    emails = await store.list_emails()
    await store.close()
"""

from pathlib import Path

import aiosqlite

from agent_core.logging_utils import get_logger
from agent_core.models.email import AttachmentRecord, EmailRecord

logger = get_logger("persistence.email")

# ---------- Schema ----------

_EMAILS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS emails (
    uid              INTEGER PRIMARY KEY,
    message_id       TEXT NOT NULL DEFAULT '',
    subject          TEXT NOT NULL DEFAULT '',
    sender           TEXT NOT NULL DEFAULT '',
    sender_name      TEXT NOT NULL DEFAULT '',
    recipients       TEXT NOT NULL DEFAULT '',
    cc               TEXT NOT NULL DEFAULT '',
    date             TEXT NOT NULL DEFAULT '',
    body_text        TEXT NOT NULL DEFAULT '',
    html_local_path  TEXT NOT NULL DEFAULT '',
    is_seen          INTEGER NOT NULL DEFAULT 0,
    is_flagged       INTEGER NOT NULL DEFAULT 0,
    is_answered      INTEGER NOT NULL DEFAULT 0,
    has_attachments  INTEGER NOT NULL DEFAULT 0,
    synced_at        TEXT NOT NULL DEFAULT ''
);
"""

_ATTACHMENTS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS attachments (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    email_uid      INTEGER NOT NULL,
    filename       TEXT NOT NULL DEFAULT '',
    content_type   TEXT NOT NULL DEFAULT 'application/octet-stream',
    local_path     TEXT NOT NULL DEFAULT '',
    file_size      INTEGER NOT NULL DEFAULT 0,
    download_time  TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (email_uid) REFERENCES emails(uid) ON DELETE CASCADE
);
"""

_EMAIL_SETTINGS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS email_settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL DEFAULT ''
);
"""


class _EmailSettingsKey:
    """Internal key names for the ``email_settings`` table."""

    FETCH_DAYS = "email_fetch_days"
    AUTO_SYNC = "auto_sync"


class EmailStore:
    """Async SQLite store for email records and attachment metadata.

    Attributes:
        db_path: Path to the SQLite file (may be ``':memory:'`` for tests).
    """

    def __init__(self, db_path: str = "sessions.db") -> None:
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        """Open the database and create tables if needed."""
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(
            _EMAILS_SCHEMA_SQL + _ATTACHMENTS_SCHEMA_SQL + _EMAIL_SETTINGS_SCHEMA_SQL
        )
        await self._db.commit()
        logger.info("Email store initialized at %s", self.db_path)

    async def close(self) -> None:
        """Close the database connection."""
        if self._db:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError(
                "EmailStore not initialized — call initialize() first"
            )
        return self._db

    # ------------------------------------------------------------------
    # Email CRUD
    # ------------------------------------------------------------------

    async def upsert_email(self, record: EmailRecord) -> None:
        """Insert or update an email record (keyed on UID)."""
        await self.db.execute(
            """
            INSERT INTO emails (
                uid, message_id, subject, sender, sender_name, recipients,
                cc, date, body_text, html_local_path,
                is_seen, is_flagged, is_answered, has_attachments, synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(uid) DO UPDATE SET
                message_id      = excluded.message_id,
                subject         = excluded.subject,
                sender          = excluded.sender,
                sender_name     = excluded.sender_name,
                recipients      = excluded.recipients,
                cc              = excluded.cc,
                date            = excluded.date,
                body_text       = excluded.body_text,
                html_local_path = excluded.html_local_path,
                is_seen         = excluded.is_seen,
                is_flagged      = excluded.is_flagged,
                is_answered     = excluded.is_answered,
                has_attachments = excluded.has_attachments,
                synced_at       = excluded.synced_at
            """,
            (
                record.uid,
                record.message_id,
                record.subject,
                record.sender,
                record.sender_name,
                record.recipients,
                record.cc,
                record.date,
                record.body_text,
                record.html_local_path,
                int(record.is_seen),
                int(record.is_flagged),
                int(record.is_answered),
                int(record.has_attachments),
                record.synced_at,
            ),
        )
        await self.db.commit()

    async def get_email(self, uid: int) -> EmailRecord | None:
        """Fetch a single email by UID, or ``None`` if not found."""
        async with self.db.execute(
            "SELECT * FROM emails WHERE uid = ?", (uid,)
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            return self._row_to_record(row)

    async def list_emails(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        flagged_only: bool = False,
        unseen_only: bool = False,
    ) -> list[EmailRecord]:
        """List emails ordered by date descending.

        Args:
            limit: Maximum number of results.
            offset: Pagination offset.
            flagged_only: If True, only return flagged (starred) emails.
            unseen_only: If True, only return unseen emails.

        Returns:
            List of :class:`EmailRecord` instances.
        """
        conditions: list[str] = []
        params: list[int] = []
        if flagged_only:
            conditions.append("is_flagged = 1")
        if unseen_only:
            conditions.append("is_seen = 0")
        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)
        sql = f"SELECT * FROM emails {where} ORDER BY date DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        async with self.db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_record(r) for r in rows]

    async def count_emails(self) -> int:
        """Return the total number of emails stored."""
        async with self.db.execute("SELECT COUNT(*) FROM emails") as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def get_max_uid(self) -> int:
        """Return the largest UID in the local store, or 0 if empty."""
        async with self.db.execute(
            "SELECT MAX(uid) FROM emails"
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] if row and row[0] is not None else 0

    async def get_all_uids(self) -> set[int]:
        """Return a set of all UIDs currently stored."""
        async with self.db.execute("SELECT uid FROM emails") as cursor:
            rows = await cursor.fetchall()
            return {r[0] for r in rows}

    async def update_flags(
        self, uid: int, *, is_seen: bool | None = None,
        is_flagged: bool | None = None, is_answered: bool | None = None,
    ) -> bool:
        """Update flag columns for a single email.

        Only non-``None`` arguments are changed.

        Returns:
            True if the row was found and updated.
        """
        updates: list[str] = []
        params: list[int] = []
        if is_seen is not None:
            updates.append("is_seen = ?")
            params.append(int(is_seen))
        if is_flagged is not None:
            updates.append("is_flagged = ?")
            params.append(int(is_flagged))
        if is_answered is not None:
            updates.append("is_answered = ?")
            params.append(int(is_answered))
        if not updates:
            return False
        params.append(uid)
        sql = f"UPDATE emails SET {', '.join(updates)} WHERE uid = ?"
        cursor = await self.db.execute(sql, params)
        await self.db.commit()
        return cursor.rowcount > 0

    async def delete_email(self, uid: int) -> bool:
        """Delete an email and its attachments from the database.

        Returns:
            True if the row was found and deleted.
        """
        await self.db.execute(
            "DELETE FROM attachments WHERE email_uid = ?", (uid,)
        )
        cursor = await self.db.execute(
            "DELETE FROM emails WHERE uid = ?", (uid,)
        )
        await self.db.commit()
        return cursor.rowcount > 0

    async def delete_all_emails(self) -> int:
        """Delete all emails and attachments. Returns the count deleted."""
        async with self.db.execute("SELECT COUNT(*) FROM emails") as cur:
            row = await cur.fetchone()
            count = row[0] if row else 0
        await self.db.execute("DELETE FROM attachments")
        await self.db.execute("DELETE FROM emails")
        await self.db.commit()
        return count

    # ------------------------------------------------------------------
    # Attachments
    # ------------------------------------------------------------------

    async def upsert_attachment(self, att: AttachmentRecord) -> None:
        """Insert or replace an attachment record."""
        await self.db.execute(
            """
            INSERT INTO attachments (email_uid, filename, content_type,
                                     local_path, file_size, download_time)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                att.email_uid,
                att.filename,
                att.content_type,
                att.local_path,
                att.file_size,
                att.download_time,
            ),
        )
        await self.db.commit()

    async def get_attachments(self, email_uid: int) -> list[AttachmentRecord]:
        """Get all attachment records for a given email UID."""
        async with self.db.execute(
            "SELECT * FROM attachments WHERE email_uid = ?", (email_uid,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_attachment(r) for r in rows]

    async def delete_attachments_for_email(self, email_uid: int) -> int:
        """Delete attachment records for a specific email. Returns count."""
        cursor = await self.db.execute(
            "DELETE FROM attachments WHERE email_uid = ?", (email_uid,)
        )
        await self.db.commit()
        return cursor.rowcount

    async def delete_all_attachments(self) -> int:
        """Delete all attachment records. Returns count."""
        async with self.db.execute(
            "SELECT COUNT(*) FROM attachments"
        ) as cur:
            row = await cur.fetchone()
            count = row[0] if row else 0
        await self.db.execute("DELETE FROM attachments")
        await self.db.commit()
        return count

    # ------------------------------------------------------------------
    # Email settings (fetch_days, auto_sync)
    # ------------------------------------------------------------------

    async def get_setting(self, key: str, default: str = "") -> str:
        """Read a single email setting."""
        async with self.db.execute(
            "SELECT value FROM email_settings WHERE key = ?", (key,)
        ) as cursor:
            row = await cursor.fetchone()
            return row["value"] if row else default

    async def set_setting(self, key: str, value: str) -> None:
        """Upsert a single email setting."""
        await self.db.execute(
            "INSERT INTO email_settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.db.commit()

    async def get_fetch_days(self) -> int:
        """Return the configured fetch-days setting, default 30."""
        from agent_core.models.email import DEFAULT_FETCH_DAYS

        raw = await self.get_setting(
            _EmailSettingsKey.FETCH_DAYS, str(DEFAULT_FETCH_DAYS)
        )
        try:
            return int(raw)
        except ValueError:
            return DEFAULT_FETCH_DAYS

    async def set_fetch_days(self, days: int) -> None:
        """Persist the fetch-days setting."""
        await self.set_setting(_EmailSettingsKey.FETCH_DAYS, str(days))

    async def get_auto_sync(self) -> bool:
        """Return the auto-sync setting, default True."""
        raw = await self.get_setting(_EmailSettingsKey.AUTO_SYNC, "1")
        return raw == "1"

    async def set_auto_sync(self, enabled: bool) -> None:
        """Persist the auto-sync setting."""
        await self.set_setting(
            _EmailSettingsKey.AUTO_SYNC, "1" if enabled else "0"
        )

    # ------------------------------------------------------------------
    # Row → model converters
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_record(row: aiosqlite.Row) -> EmailRecord:
        return EmailRecord(
            uid=row["uid"],
            message_id=row["message_id"],
            subject=row["subject"],
            sender=row["sender"],
            sender_name=row["sender_name"],
            recipients=row["recipients"],
            cc=row["cc"],
            date=row["date"],
            body_text=row["body_text"],
            html_local_path=row["html_local_path"],
            is_seen=bool(row["is_seen"]),
            is_flagged=bool(row["is_flagged"]),
            is_answered=bool(row["is_answered"]),
            has_attachments=bool(row["has_attachments"]),
            synced_at=row["synced_at"],
        )

    @staticmethod
    def _row_to_attachment(row: aiosqlite.Row) -> AttachmentRecord:
        return AttachmentRecord(
            id=row["id"],
            email_uid=row["email_uid"],
            filename=row["filename"],
            content_type=row["content_type"],
            local_path=row["local_path"],
            file_size=row["file_size"],
            download_time=row["download_time"],
        )
