"""Low-level IMAP / SMTP client for Tencent Enterprise Mail.

This module wraps Python's :mod:`imaplib` and :mod:`smtplib` behind an
async-friendly interface (blocking I/O is offloaded to a thread executor).
It is consumed exclusively by :class:`~agent_core.services.email_service.EmailService`;
no other layer should import it directly.

Design decisions
~~~~~~~~~~~~~~~~
* **readonly by default** – IMAP connections used for fetching are opened
  with ``readonly=True`` so that the ``\\Seen`` flag is not altered.
* **Separate writable connection** – Flag mutations (``STORE``) open a
  short-lived non-readonly connection, perform the change, and close.
* **Thread executor** – ``imaplib`` / ``smtplib`` are synchronous; every
  call is wrapped in :func:`asyncio.to_thread` so the FastAPI event loop
  is never blocked.
"""

from __future__ import annotations

import asyncio
import email
import email.header
import email.utils
import imaplib
import mimetypes
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import Message
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import NamedTuple

from agent_core.logging_utils import get_logger
from agent_core.models.email import (
    ATTACHMENT_CACHE_DIR,
    HTML_CACHE_DIR,
    AttachmentRecord,
    EmailConnectionTestResult,
    EmailFlag,
    EmailRecord,
    ImapDefaults,
    now_iso,
)

logger = get_logger("services.email_client")

# ---------------------------------------------------------------------------
# IMAP flag ↔ model mapping
# ---------------------------------------------------------------------------

_IMAP_FLAG_MAP: dict[EmailFlag, str] = {
    EmailFlag.SEEN: "\\Seen",
    EmailFlag.FLAGGED: "\\Flagged",
    EmailFlag.ANSWERED: "\\Answered",
}


# ---------------------------------------------------------------------------
# Lightweight parse result
# ---------------------------------------------------------------------------


class _ParsedEmail(NamedTuple):
    """Result of parsing a single MIME message from IMAP."""

    uid: int
    message_id: str
    subject: str
    sender: str
    sender_name: str
    recipients: str
    cc: str
    date_iso: str
    body_text: str
    body_html: str
    is_seen: bool
    is_flagged: bool
    is_answered: bool
    attachments: list[tuple[str, str, bytes]]  # (filename, content_type, data)


# ---------------------------------------------------------------------------
# Header decoding helpers
# ---------------------------------------------------------------------------


def _decode_header(raw: str | None) -> str:
    """Decode an RFC 2047 encoded header into a plain string."""
    if not raw:
        return ""
    parts: list[str] = []
    for fragment, charset in email.header.decode_header(raw):
        if isinstance(fragment, bytes):
            parts.append(fragment.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(fragment)
    return " ".join(parts)


def _parse_address(raw: str | None) -> tuple[str, str]:
    """Return ``(display_name, email_address)`` from a raw header value."""
    if not raw:
        return ("", "")
    decoded = _decode_header(raw)
    name, addr = email.utils.parseaddr(decoded)
    return (name, addr)


def _parse_address_list(raw: str | None) -> str:
    """Parse a comma-separated address header into ``addr1, addr2, …``."""
    if not raw:
        return ""
    decoded = _decode_header(raw)
    pairs = email.utils.getaddresses([decoded])
    return ", ".join(addr for _, addr in pairs if addr)


def _parse_date(raw: str | None) -> str:
    """Parse an RFC 2822 date into an ISO-8601 string."""
    if not raw:
        return ""
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        return dt.isoformat()
    except Exception:
        return raw


# ---------------------------------------------------------------------------
# MIME parsing
# ---------------------------------------------------------------------------


def _extract_body_and_attachments(
    msg: Message,
) -> tuple[str, str, list[tuple[str, str, bytes]]]:
    """Walk a MIME message and extract text, HTML, and attachments.

    Returns:
        ``(plain_text, html_text, [(filename, content_type, data), …])``
    """
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[tuple[str, str, bytes]] = []

    for part in msg.walk():
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))

        # Skip multipart containers
        if part.get_content_maintype() == "multipart":
            continue

        # Attachment (explicit disposition OR non-text with a filename)
        filename = part.get_filename()
        if filename:
            filename = _decode_header(filename)
        if "attachment" in disposition or (
            filename and content_type not in ("text/plain", "text/html")
        ):
            payload = part.get_payload(decode=True)
            if payload and filename:
                attachments.append((filename, content_type, payload))
            continue

        # Inline text
        payload_bytes = part.get_payload(decode=True)
        if payload_bytes is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload_bytes.decode(charset, errors="replace")
        except (LookupError, UnicodeDecodeError):
            text = payload_bytes.decode("utf-8", errors="replace")

        if content_type == "text/plain":
            plain_parts.append(text)
        elif content_type == "text/html":
            html_parts.append(text)

    return "\n".join(plain_parts), "\n".join(html_parts), attachments


# ---------------------------------------------------------------------------
# Synchronous IMAP helpers (run in thread)
# ---------------------------------------------------------------------------


def _imap_connect(
    host: str, port: int, account: str, password: str, *, readonly: bool = True
) -> imaplib.IMAP4_SSL:
    """Connect, login, and select INBOX."""
    conn = imaplib.IMAP4_SSL(host, port)
    conn.login(account, password)
    conn.select("INBOX", readonly=readonly)
    return conn


def _imap_fetch_uids_since(
    conn: imaplib.IMAP4_SSL, days: int
) -> list[int]:
    """Search INBOX for UIDs of messages received in the last *days* days."""
    since_date = (datetime.now(tz=timezone.utc) - timedelta(days=days)).strftime(
        "%d-%b-%Y"
    )
    status, data = conn.uid("SEARCH", None, f"(SINCE {since_date})")  # type: ignore[arg-type]
    if status != "OK" or not data or not data[0]:
        return []
    return [int(uid) for uid in data[0].split()]


def _imap_fetch_message(
    conn: imaplib.IMAP4_SSL, uid: int
) -> _ParsedEmail | None:
    """Fetch a single message by UID and parse it."""
    status, data = conn.uid("FETCH", str(uid), "(RFC822 FLAGS)")
    if status != "OK" or not data or data[0] is None:
        return None

    # data is a list; the actual message is in a tuple element
    raw_message: bytes | None = None
    raw_flags: bytes = b""
    for item in data:
        if isinstance(item, tuple):
            raw_message = item[1]
            # flags are in the first element of the tuple, e.g. b'5 (FLAGS (...)...'
            raw_flags = item[0]
            break

    if raw_message is None:
        return None

    msg = email.message_from_bytes(raw_message)

    # Parse flags from the FETCH response
    flags_str = raw_flags.decode("utf-8", errors="replace")
    is_seen = "\\Seen" in flags_str
    is_flagged = "\\Flagged" in flags_str
    is_answered = "\\Answered" in flags_str

    # Headers
    subject = _decode_header(msg.get("Subject"))
    sender_name, sender_addr = _parse_address(msg.get("From"))
    recipients = _parse_address_list(msg.get("To"))
    cc = _parse_address_list(msg.get("Cc"))
    message_id = msg.get("Message-ID", "")
    date_iso = _parse_date(msg.get("Date"))

    body_text, body_html, attachments = _extract_body_and_attachments(msg)

    return _ParsedEmail(
        uid=uid,
        message_id=message_id,
        subject=subject,
        sender=sender_addr,
        sender_name=sender_name,
        recipients=recipients,
        cc=cc,
        date_iso=date_iso,
        body_text=body_text,
        body_html=body_html,
        is_seen=is_seen,
        is_flagged=is_flagged,
        is_answered=is_answered,
        attachments=attachments,
    )


def _imap_set_flag(
    host: str,
    port: int,
    account: str,
    password: str,
    uid: int,
    imap_flag: str,
    *,
    add: bool,
) -> bool:
    """Open a writable connection, set/clear one flag, close.

    Returns True on success.
    """
    conn = _imap_connect(host, port, account, password, readonly=False)
    try:
        cmd = "+FLAGS" if add else "-FLAGS"
        status, _ = conn.uid("STORE", str(uid), cmd, f"({imap_flag})")
        return status == "OK"
    finally:
        try:
            conn.close()
            conn.logout()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Synchronous SMTP helpers (run in thread)
# ---------------------------------------------------------------------------


def _smtp_send(
    host: str,
    port: int,
    account: str,
    password: str,
    mime_msg: MIMEMultipart,
) -> None:
    """Connect via SMTP_SSL and send a pre-built MIME message."""
    with smtplib.SMTP_SSL(host, port) as smtp:
        smtp.login(account, password)
        smtp.send_message(mime_msg)


def _smtp_test(host: str, port: int, account: str, password: str) -> bool:
    """Verify SMTP credentials. Returns True on success."""
    try:
        with smtplib.SMTP_SSL(host, port, timeout=15) as smtp:
            smtp.login(account, password)
        return True
    except Exception:
        return False


def _imap_test(host: str, port: int, account: str, password: str) -> bool:
    """Verify IMAP credentials. Returns True on success."""
    try:
        conn = imaplib.IMAP4_SSL(host, port)
        conn.login(account, password)
        conn.logout()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Public async client class
# ---------------------------------------------------------------------------


class EmailClient:
    """Async wrapper around IMAP4_SSL / SMTP_SSL for Tencent Enterprise Mail.

    All heavy I/O is delegated to :func:`asyncio.to_thread` so the
    FastAPI event loop is never blocked.

    Args:
        imap_host: IMAP server hostname.
        imap_port: IMAP server port (SSL).
        smtp_host: SMTP server hostname.
        smtp_port: SMTP server port (SSL).
        data_root: Project data root for cache directories.
    """

    def __init__(
        self,
        *,
        imap_host: str = ImapDefaults.IMAP_HOST,
        imap_port: int = int(ImapDefaults.IMAP_PORT),
        smtp_host: str = ImapDefaults.SMTP_HOST,
        smtp_port: int = int(ImapDefaults.SMTP_PORT),
        data_root: str = ".",
    ) -> None:
        self.imap_host = imap_host
        self.imap_port = imap_port
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.data_root = Path(data_root)

    # ------------------------------------------------------------------
    # Directories
    # ------------------------------------------------------------------

    @property
    def _attachment_dir(self) -> Path:
        return self.data_root / ATTACHMENT_CACHE_DIR

    @property
    def _html_dir(self) -> Path:
        return self.data_root / HTML_CACHE_DIR

    # ------------------------------------------------------------------
    # IMAP — fetch emails
    # ------------------------------------------------------------------

    async def fetch_emails(
        self, account: str, password: str, *, days: int = 30
    ) -> list[EmailRecord]:
        """Fetch emails from the last *days* days via IMAP.

        Opens a **readonly** IMAP connection, searches for UIDs since
        the cutoff date, and fetches + parses each message.

        Returns:
            A list of :class:`EmailRecord` ready for upserting into the
            store.  Attachments are saved to disk and their metadata
            recorded in the returned records' ``has_attachments`` flag.
        """
        records: list[EmailRecord] = []
        attachments_to_write: list[tuple[int, str, str, bytes]] = []

        def _do_fetch() -> tuple[list[_ParsedEmail], list[int]]:
            conn = _imap_connect(
                self.imap_host, self.imap_port, account, password
            )
            try:
                uids = _imap_fetch_uids_since(conn, days)
                parsed: list[_ParsedEmail] = []
                for uid in uids:
                    try:
                        result = _imap_fetch_message(conn, uid)
                        if result is not None:
                            parsed.append(result)
                    except Exception:
                        logger.warning("Failed to fetch UID %s", uid, exc_info=True)
                return parsed, uids
            finally:
                try:
                    conn.close()
                    conn.logout()
                except Exception:
                    pass

        parsed_list, _ = await asyncio.to_thread(_do_fetch)

        synced = now_iso()
        for p in parsed_list:
            # Save HTML body to cache
            html_path = ""
            if p.body_html:
                html_path = self._save_html(p.uid, p.body_html)

            # Collect attachments
            has_att = bool(p.attachments)
            for filename, ctype, data in p.attachments:
                attachments_to_write.append((p.uid, filename, ctype, data))

            records.append(
                EmailRecord(
                    uid=p.uid,
                    message_id=p.message_id,
                    subject=p.subject,
                    sender=p.sender,
                    sender_name=p.sender_name,
                    recipients=p.recipients,
                    cc=p.cc,
                    date=p.date_iso,
                    body_text=p.body_text,
                    html_local_path=html_path,
                    is_seen=p.is_seen,
                    is_flagged=p.is_flagged,
                    is_answered=p.is_answered,
                    has_attachments=has_att,
                    synced_at=synced,
                )
            )

        # Write attachment files to disk
        att_records = self._save_attachments(attachments_to_write)
        # Return records; the caller (EmailService) will upsert attachments
        # We stash them as an attribute so the service can retrieve them.
        self._last_attachment_records = att_records

        logger.info("Fetched %d emails via IMAP", len(records))
        return records

    def get_last_attachment_records(self) -> list[AttachmentRecord]:
        """Return attachment records from the most recent fetch call."""
        return getattr(self, "_last_attachment_records", [])

    # ------------------------------------------------------------------
    # IMAP — set / clear flags
    # ------------------------------------------------------------------

    async def set_flag(
        self,
        account: str,
        password: str,
        uid: int,
        flag: EmailFlag,
        value: bool,
    ) -> bool:
        """Set or clear an IMAP flag on a single message.

        Opens a **writable** connection, performs the STORE, and closes.

        Returns:
            True on success, False on failure.
        """
        imap_flag = _IMAP_FLAG_MAP.get(flag)
        if imap_flag is None:
            logger.error("Unknown flag: %s", flag)
            return False

        success = await asyncio.to_thread(
            _imap_set_flag,
            self.imap_host,
            self.imap_port,
            account,
            password,
            uid,
            imap_flag,
            add=value,
        )
        if success:
            logger.info("Flag %s %s on UID %d", flag, "set" if value else "cleared", uid)
        else:
            logger.error("Failed to %s flag %s on UID %d", "set" if value else "clear", flag, uid)
        return success

    # ------------------------------------------------------------------
    # SMTP — send email
    # ------------------------------------------------------------------

    async def send_email(
        self,
        account: str,
        password: str,
        *,
        to: str,
        cc: str = "",
        subject: str = "",
        html_body: str = "",
        plain_body: str = "",
        in_reply_to: str = "",
        references: str = "",
        attachment_paths: list[str] | None = None,
    ) -> None:
        """Send an email via SMTP.

        Builds a ``multipart/mixed`` MIME message with both HTML and
        plain-text alternatives, then attaches any local files.

        Args:
            account: Sender email address (also the SMTP login).
            password: SMTP password (plaintext).
            to: Comma-separated recipient addresses.
            cc: Comma-separated CC addresses.
            subject: Email subject.
            html_body: Rich-text HTML body.
            plain_body: Plain-text fallback.
            in_reply_to: ``Message-ID`` of the original (for replies).
            references: ``References`` header value (for threading).
            attachment_paths: Local file paths to attach.
        """
        msg = MIMEMultipart("mixed")
        msg["From"] = account
        msg["To"] = to
        if cc:
            msg["Cc"] = cc
        msg["Subject"] = subject
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references

        # Body: multipart/alternative with text + html
        alt = MIMEMultipart("alternative")
        if plain_body:
            alt.attach(MIMEText(plain_body, "plain", "utf-8"))
        if html_body:
            alt.attach(MIMEText(html_body, "html", "utf-8"))
        elif plain_body:
            # already added above
            pass
        else:
            alt.attach(MIMEText("", "plain", "utf-8"))
        msg.attach(alt)

        # Attachments
        for fpath in attachment_paths or []:
            p = Path(fpath)
            if not p.is_file():
                logger.warning("Attachment not found, skipping: %s", fpath)
                continue
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            maintype, subtype = ctype.split("/", 1)
            with open(p, "rb") as fp:
                att = MIMEApplication(fp.read(), _subtype=subtype)
            att.add_header(
                "Content-Disposition", "attachment", filename=p.name
            )
            msg.attach(att)

        await asyncio.to_thread(
            _smtp_send,
            self.smtp_host,
            self.smtp_port,
            account,
            password,
            msg,
        )
        logger.info("Email sent to %s (subject: %s)", to, subject)

    # ------------------------------------------------------------------
    # Connection test
    # ------------------------------------------------------------------

    async def test_connection(
        self, account: str, password: str
    ) -> EmailConnectionTestResult:
        """Test both IMAP and SMTP credentials.

        Returns:
            An :class:`EmailConnectionTestResult` indicating which
            protocols succeeded.
        """
        imap_ok = await asyncio.to_thread(
            _imap_test, self.imap_host, self.imap_port, account, password
        )
        smtp_ok = await asyncio.to_thread(
            _smtp_test, self.smtp_host, self.smtp_port, account, password
        )

        success = imap_ok and smtp_ok
        parts: list[str] = []
        if imap_ok:
            parts.append("IMAP OK")
        else:
            parts.append("IMAP FAILED")
        if smtp_ok:
            parts.append("SMTP OK")
        else:
            parts.append("SMTP FAILED")
        message = "; ".join(parts)

        return EmailConnectionTestResult(
            success=success,
            message=message,
            imap_ok=imap_ok,
            smtp_ok=smtp_ok,
        )

    # ------------------------------------------------------------------
    # File I/O helpers
    # ------------------------------------------------------------------

    def _save_html(self, uid: int, html: str) -> str:
        """Write HTML body to the cache directory.

        Returns:
            The path relative to ``data_root``.
        """
        rel = os.path.join(HTML_CACHE_DIR, f"{uid}.html")
        full = self.data_root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(html, encoding="utf-8")
        return rel

    def _save_attachments(
        self, items: list[tuple[int, str, str, bytes]]
    ) -> list[AttachmentRecord]:
        """Write attachment files and return metadata records.

        Args:
            items: List of ``(email_uid, filename, content_type, data)``
                tuples collected during IMAP fetch.

        Returns:
            A list of :class:`AttachmentRecord` with ``local_path``
            set to the relative path under ``data_root``.
        """
        records: list[AttachmentRecord] = []
        ts = now_iso()
        for email_uid, filename, content_type, data in items:
            # Sanitise filename
            safe_name = filename.replace("/", "_").replace("\\", "_")
            rel = os.path.join(
                ATTACHMENT_CACHE_DIR, f"uid_{email_uid}", safe_name
            )
            full = self.data_root / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(data)
            records.append(
                AttachmentRecord(
                    email_uid=email_uid,
                    filename=filename,
                    content_type=content_type,
                    local_path=rel,
                    file_size=len(data),
                    download_time=ts,
                )
            )
        if records:
            logger.info("Saved %d attachment files to disk", len(records))
        return records
