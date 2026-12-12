"""Email parsing helpers used by the IMAP backend."""

from __future__ import annotations

import html as html_module
import re
from datetime import datetime
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

from ..models import MessageSummary, ParsedMessage

_UID_RE = re.compile(rb"\bUID (\d+)")
_FLAGS_RE = re.compile(rb"FLAGS \(([^)]*)\)")
_SIZE_RE = re.compile(rb"RFC822\.SIZE (\d+)")
_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_BREAK_RE = re.compile(r"<\s*(br|/p|/div|/tr|/li|/h[1-6])\s*/?\s*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def decode_header_value(value: str | None) -> str:
    """Decode an RFC 2047 header value."""
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except (LookupError, ValueError):
        return str(value)


def parse_date(value: str | None) -> datetime | None:
    """Parse a ``Date`` header, returning ``None`` when it is malformed."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed


def parse_flags(value: bytes | str | None) -> frozenset[str]:
    """Parse an IMAP ``FLAGS`` value into a set."""
    if value is None:
        return frozenset()
    if isinstance(value, bytes):
        value = value.decode("ascii", "replace")
    return frozenset(flag for flag in value.split() if flag)


def _sender(headers: Message) -> tuple[str, str]:
    name, address = parseaddr(decode_header_value(headers.get("From")))
    if name and address:
        return name, address
    return address or name or "(unknown sender)", address


def _headers_summary(uid: str, raw: bytes, flags: frozenset[str], size: int = 0) -> MessageSummary:
    headers = message_from_bytes(raw, policy=policy.default)
    sender, sender_email = _sender(headers)
    subject = decode_header_value(headers.get("Subject")) or "(no subject)"
    return MessageSummary(
        uid=uid,
        subject=subject,
        sender=sender,
        sender_email=sender_email,
        date=parse_date(headers.get("Date")),
        flags=flags,
        size=size,
    )


def summary_from_fetch(
    meta: bytes | str,
    raw: bytes,
    fallback_uid: str = "",
) -> MessageSummary:
    """Build a :class:`MessageSummary` from an IMAP FETCH response."""
    meta_bytes = meta.encode("latin-1", "replace") if isinstance(meta, str) else meta

    uid_match = _UID_RE.search(meta_bytes)
    uid = uid_match.group(1).decode("ascii") if uid_match else fallback_uid

    flags_match = _FLAGS_RE.search(meta_bytes)
    flags = parse_flags(flags_match.group(1) if flags_match else None)

    size_match = _SIZE_RE.search(meta_bytes)
    size = int(size_match.group(1)) if size_match else 0

    return _headers_summary(uid, raw, flags, size)


def _part_text(part: Message) -> str:
    try:
        content = part.get_content()
    except (LookupError, UnicodeDecodeError, ValueError):
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        try:
            content = payload.decode(charset, "replace")
        except LookupError:
            content = payload.decode("utf-8", "replace")
    return content if isinstance(content, str) else str(content)


def html_to_text(value: str) -> str:
    """Very small HTML to text conversion for HTML-only messages."""
    text = _SCRIPT_RE.sub("", value)
    text = _BREAK_RE.sub("\n", text)
    text = _TAG_RE.sub("", text)
    text = html_module.unescape(text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return _BLANK_LINES_RE.sub("\n\n", text).strip()


def parse_message(raw: bytes, uid: str = "") -> ParsedMessage:
    """Parse a full RFC 822 message into the shape the UI displays."""
    message = message_from_bytes(raw, policy=policy.default)

    texts: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []

    for part in message.walk():
        if part.is_multipart():
            continue

        filename = part.get_filename()
        if filename:
            attachments.append(decode_header_value(filename))
            continue

        content_type = part.get_content_type()
        if content_type == "text/plain":
            texts.append(_part_text(part))
        elif content_type == "text/html":
            html_parts.append(_part_text(part))

    text = "\n\n".join(part.strip() for part in texts if part.strip())
    html = html_parts[0] if html_parts else None
    if not text and html is not None:
        text = html_to_text(html)

    sender, sender_email = _sender(message)
    to = tuple(
        address
        for _, address in parseaddr_list(message.get_all("To", []))
    )
    cc = tuple(
        address
        for _, address in parseaddr_list(message.get_all("Cc", []))
    )

    return ParsedMessage(
        uid=uid,
        subject=decode_header_value(message.get("Subject")) or "(no subject)",
        sender=sender,
        sender_email=sender_email,
        recipients=to,
        cc=cc,
        date=parse_date(message.get("Date")),
        text=text,
        html=html,
        attachments=tuple(attachments),
    )


def parseaddr_list(values: list[str]) -> list[tuple[str, str]]:
    """Parse multiple address headers into ``(name, address)`` pairs."""
    return [(name, address) for name, address in getaddresses(values) if address]
