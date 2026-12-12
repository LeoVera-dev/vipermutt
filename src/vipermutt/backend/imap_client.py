"""IMAP backend: list folders and messages, read and move mail."""

from __future__ import annotations

import imaplib
import re
import ssl
from dataclasses import replace
from types import TracebackType
from typing import Self

from ..models import Account, MessageSummary, ParsedMessage
from .parsing import parse_message, summary_from_fetch

_LIST_RE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.+)$')
_MESSAGES_RE = re.compile(r"MESSAGES (\d+)")
_UNSEEN_RE = re.compile(r"UNSEEN (\d+)")


class ImapError(RuntimeError):
    """Raised when an IMAP operation fails."""


def _quote(value: str) -> str:
    """Quote a mailbox name for an IMAP command."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _decode(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _iter_fetch(data: list[bytes | tuple[bytes, bytes] | None]):
    """Yield ``(metadata, payload)`` pairs from an IMAP FETCH response."""
    for item in data:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], (bytes, bytearray)):
            yield item[0], bytes(item[1])


def _parse_mailbox(line: str) -> tuple[str, set[str]] | None:
    """Return ``(name, flags)`` for one LIST response line."""
    match = _LIST_RE.match(line)
    if not match:
        return None
    name = match.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    flags = {flag.upper() for flag in match.group("flags").split()}
    return name, flags


class ImapClient:
    """A thin wrapper around :mod:`imaplib` tailored for the UI."""

    def __init__(self, account: Account, timeout: float = 30.0) -> None:
        self.account = account
        self.timeout = timeout
        self.connection: imaplib.IMAP4 | None = None
        self.mailbox: str | None = None

    @property
    def connected(self) -> bool:
        return self.connection is not None

    def connect(self) -> imaplib.IMAP4:
        """Open the IMAP connection (without authenticating)."""
        if self.connection is not None:
            return self.connection

        context = ssl.create_default_context()
        try:
            if self.account.imap_security == "ssl":
                self.connection = imaplib.IMAP4_SSL(
                    self.account.imap_host,
                    self.account.imap_port,
                    ssl_context=context,
                    timeout=self.timeout,
                )
            else:
                connection = imaplib.IMAP4(
                    self.account.imap_host,
                    self.account.imap_port,
                    timeout=self.timeout,
                )
                if self.account.imap_security == "starttls":
                    connection.starttls(ssl_context=context)
                self.connection = connection
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(
                f"Could not connect to {self.account.imap_host}:"
                f"{self.account.imap_port}: {exc}"
            ) from exc

        return self.connection

    def login(self) -> ImapClient:
        """Connect if needed and authenticate."""
        connection = self.connect()
        try:
            typ, data = connection.login(self.account.email, self.account.password)
        except (OSError, imaplib.IMAP4.error) as exc:
            self.close()
            raise ImapError(f"IMAP login failed: {exc}") from exc
        self._ok(typ, data, "IMAP login")
        return self

    def _ok(self, typ: str, data: list[bytes | None], action: str) -> list[bytes | None]:
        if typ != "OK":
            detail = "; ".join(_decode(item) for item in data if item)
            raise ImapError(f"{action} failed: {detail or typ}")
        return data

    def _connection(self) -> imaplib.IMAP4:
        if self.connection is None:
            raise ImapError("Not connected. Call login() first.")
        return self.connection

    def select(self, mailbox: str, readonly: bool = True) -> int:
        """Select *mailbox* and return its message count."""
        connection = self._connection()
        typ, data = connection.select(_quote(mailbox), readonly=readonly)
        self._ok(typ, data, f"Selecting {mailbox!r}")
        self.mailbox = mailbox
        try:
            return int(data[0]) if data and data[0] else 0
        except (TypeError, ValueError):
            return 0

    def list_mailboxes(self) -> list[str]:
        """Return all selectable mailbox names."""
        connection = self._connection()
        try:
            typ, data = connection.list()
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not list mailboxes: {exc}") from exc
        self._ok(typ, data, "Listing mailboxes")

        mailboxes: list[str] = []
        for raw in data:
            parsed = _parse_mailbox(_decode(raw))
            if parsed is None:
                continue
            name, flags = parsed
            if "\\NOSELECT" in flags:
                continue
            mailboxes.append(name)
        return mailboxes

    def status(self, mailbox: str) -> tuple[int, int]:
        """Return ``(messages, unread)`` for *mailbox*."""
        connection = self._connection()
        try:
            typ, data = connection.status(_quote(mailbox), "(MESSAGES UNSEEN)")
        except (OSError, imaplib.IMAP4.error):
            typ, data = "NO", []

        if typ == "OK" and data and data[0]:
            text = _decode(data[0])
            messages = _MESSAGES_RE.search(text)
            unseen = _UNSEEN_RE.search(text)
            return (
                int(messages.group(1)) if messages else 0,
                int(unseen.group(1)) if unseen else 0,
            )

        # Not every server implements STATUS. Fall back to SELECT.
        try:
            messages = self.select(mailbox, readonly=True)
            typ, unseen_data = connection.response("UNSEEN")
            unseen = int(unseen_data[0]) if typ == "OK" and unseen_data and unseen_data[0] else 0
            return messages, unseen
        except (ImapError, OSError, ValueError, imaplib.IMAP4.error):
            return 0, 0

    def list_messages(self, mailbox: str = "INBOX", limit: int = 100) -> list[MessageSummary]:
        """Return header summaries for *mailbox*, newest first."""
        connection = self._connection()
        self.select(mailbox, readonly=True)

        try:
            typ, data = connection.uid("search", None, "ALL")
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not search {mailbox!r}: {exc}") from exc
        self._ok(typ, data, f"Searching {mailbox!r}")

        uids = [uid.decode("ascii", "replace") for uid in (data[0] or b"").split()]
        if not uids:
            return []
        if limit > 0:
            uids = uids[-limit:]
        uids.reverse()

        return self._fetch_summaries(connection, mailbox, uids)

    def _fetch_summaries(
        self,
        connection: imaplib.IMAP4,
        mailbox: str,
        uids: list[str],
    ) -> list[MessageSummary]:
        summaries: list[MessageSummary] = []
        for start in range(0, len(uids), 25):
            chunk = uids[start : start + 25]
            query = "(UID FLAGS RFC822.SIZE BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO DATE)])"
            try:
                typ, fetch_data = connection.uid("fetch", ",".join(chunk), query)
            except (OSError, imaplib.IMAP4.error) as exc:
                raise ImapError(f"Could not fetch messages from {mailbox!r}: {exc}") from exc
            self._ok(typ, fetch_data, f"Fetching {mailbox!r}")
            for meta, raw in _iter_fetch(fetch_data):
                summary = summary_from_fetch(meta, raw)
                summaries.append(replace(summary, mailbox=mailbox))
        return summaries

    def search(
        self,
        query: str,
        mailboxes: list[str] | None = None,
        limit_per_folder: int = 100,
    ) -> list[MessageSummary]:
        """Search every mailbox for *query*, newest matches first.

        This uses the server's ``TEXT`` search, which covers headers and message
        bodies. Some servers implement it more slowly than others, so the result
        count is capped per folder and duplicate copies across labels are skipped.
        """
        query = query.strip()
        if not query:
            return []

        connection = self._connection()
        folders = list(mailboxes) if mailboxes is not None else self.list_mailboxes()
        results: list[MessageSummary] = []
        seen: set[tuple[object, ...]] = set()

        for mailbox in folders:
            try:
                self.select(mailbox, readonly=True)
                typ, data = self._search_uids(connection, query)
                if typ != "OK":
                    continue
                uids = [
                    uid.decode("ascii", "replace")
                    for uid in (data[0] or b"").split()
                ]
                if not uids:
                    continue
                if limit_per_folder > 0:
                    uids = uids[-limit_per_folder:]
                uids.reverse()
                summaries = self._fetch_summaries(connection, mailbox, uids)
            except (ImapError, OSError, imaplib.IMAP4.error, UnicodeError):
                # One awkward folder should not abort a search across the rest.
                continue

            for summary in summaries:
                key = (
                    summary.sender_email,
                    summary.subject,
                    summary.date,
                    summary.size,
                )
                if key in seen:
                    continue
                seen.add(key)
                results.append(summary)

        return results

    def _search_uids(
        self,
        connection: imaplib.IMAP4,
        query: str,
    ) -> tuple[str, list[bytes | None]]:
        try:
            if query.isascii():
                return connection.uid("search", None, "TEXT", _quote(query))
            return connection.uid(
                "search",
                "CHARSET",
                "UTF-8",
                "TEXT",
                _quote(query),
            )
        except imaplib.IMAP4.error:
            # Fall back for servers that do not advertise CHARSET support.
            return connection.uid("search", None, "TEXT", _quote(query))

    def fetch_message(
        self,
        mailbox: str,
        uid: str,
        mark_seen: bool = True,
    ) -> ParsedMessage:
        """Fetch and parse a full message."""
        connection = self._connection()
        self.select(mailbox, readonly=not mark_seen)

        try:
            typ, data = connection.uid("fetch", str(uid), "(BODY.PEEK[])")
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not fetch message {uid}: {exc}") from exc
        self._ok(typ, data, f"Fetching message {uid}")

        raw = b"".join(payload for _, payload in _iter_fetch(data))
        if not raw:
            raise ImapError(f"Message {uid} returned no data.")
        message = parse_message(raw, uid=str(uid))

        if mark_seen:
            self._store_flag(uid, "\\Seen", add=True)
            self.mailbox = mailbox
        return message

    def _store_flag(self, uid: str, flag: str, add: bool) -> None:
        connection = self._connection()
        op = "+FLAGS" if add else "-FLAGS"
        try:
            typ, data = connection.uid("store", str(uid), op, f"({flag})")
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not update flags for message {uid}: {exc}") from exc
        self._ok(typ, data, f"Updating flags for message {uid}")

    def mark_read(self, mailbox: str, uid: str, read: bool = True) -> None:
        """Mark a message as read or unread."""
        self.select(mailbox, readonly=False)
        self._store_flag(uid, "\\Seen", add=read)

    def delete(self, mailbox: str, uid: str) -> None:
        """Delete a message from *mailbox*."""
        connection = self._connection()
        self.select(mailbox, readonly=False)
        self._store_flag(uid, "\\Deleted", add=True)
        try:
            typ, data = connection.expunge()
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not delete message {uid}: {exc}") from exc
        self._ok(typ, data, f"Deleting message {uid}")

    def move(self, mailbox: str, uid: str, destination: str) -> None:
        """Move a message from *mailbox* to *destination*."""
        connection = self._connection()
        if mailbox == destination:
            return
        self.select(mailbox, readonly=False)
        try:
            typ, data = connection.uid("copy", str(uid), _quote(destination))
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not move message {uid}: {exc}") from exc
        self._ok(typ, data, f"Moving message {uid}")
        self._store_flag(uid, "\\Deleted", add=True)
        try:
            connection.expunge()
        except (OSError, imaplib.IMAP4.error) as exc:
            raise ImapError(f"Could not finish moving message {uid}: {exc}") from exc

    def close(self) -> None:
        """Log out, ignoring errors."""
        if self.connection is None:
            return
        try:
            self.connection.logout()
        except (OSError, imaplib.IMAP4.error):
            pass
        finally:
            self.connection = None
            self.mailbox = None

    def __enter__(self) -> Self:
        self.login()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
