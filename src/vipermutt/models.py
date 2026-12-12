"""Core data types shared by the mail backends and the UI."""

from __future__ import annotations

import mimetypes
import re
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, parseaddr
from pathlib import Path

ADDRESS_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def split_addresses(value: str | list[str]) -> list[str]:
    """Split a comma separated address list into unique, formatted addresses.

    ``"Ada <ada@example.com>, bob@example.com"`` becomes
    ``["Ada <ada@example.com>", "bob@example.com"]``.
    """
    raw = value if isinstance(value, str) else ", ".join(value)
    addresses: list[str] = []
    for name, address in getaddresses([raw]):
        if not address:
            continue
        formatted = formataddr((name, address)) if name else address
        if formatted not in addresses:
            addresses.append(formatted)
    return addresses


def is_valid_address(value: str) -> bool:
    """Return True when *value* contains a plausible email address."""
    _, address = parseaddr(value)
    return bool(ADDRESS_RE.match(address))


def format_address_list(values: list[str] | str) -> str:
    """Format addresses for a mail header."""
    return ", ".join(split_addresses(values))


@dataclass(frozen=True, slots=True)
class Account:
    """Connection details for one mail account."""

    email: str
    password: str = field(repr=False)
    display_name: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_security: str = "ssl"  # ssl | starttls | plain
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_security: str = "ssl"  # ssl | starttls

    @property
    def from_header(self) -> str:
        """The value to use for the ``From`` header."""
        if self.display_name:
            return formataddr((self.display_name, self.email))
        return self.email


@dataclass(slots=True)
class Draft:
    """An outgoing message."""

    to: list[str] = field(default_factory=list)
    subject: str = ""
    body: str = ""
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    attachments: list[Path] = field(default_factory=list)

    def all_recipients(self) -> list[str]:
        """Every envelope recipient, including cc and bcc."""
        return split_addresses([*self.to, *self.cc, *self.bcc])

    def validate(self) -> list[str]:
        """Return a list of human readable problems with this draft."""
        errors: list[str] = []
        if not split_addresses(self.to):
            errors.append("Add at least one recipient in the To field.")

        for label, values in (
            ("To", self.to),
            ("Cc", self.cc),
            ("Bcc", self.bcc),
        ):
            for address in split_addresses(values):
                if not is_valid_address(address):
                    errors.append(f"{label}: invalid address {address!r}.")

        for attachment in self.attachments:
            if not Path(attachment).is_file():
                errors.append(f"Attachment not found: {attachment}.")

        return errors

    def to_message(self, account: Account) -> EmailMessage:
        """Build the :class:`~email.message.EmailMessage` for this draft."""
        message = EmailMessage()
        message.set_content(self.body or "")
        message["Subject"] = self.subject.strip() or "(no subject)"
        message["From"] = account.from_header

        to = format_address_list(self.to)
        if to:
            message["To"] = to
        cc = format_address_list(self.cc)
        if cc:
            message["Cc"] = cc
        bcc = format_address_list(self.bcc)
        if bcc:
            message["Bcc"] = bcc

        for attachment in self.attachments:
            path = Path(attachment)
            ctype, encoding = mimetypes.guess_type(path.name)
            if ctype is None or encoding is not None:
                ctype = "application/octet-stream"
            maintype, subtype = ctype.split("/", 1)
            message.add_attachment(
                path.read_bytes(),
                maintype=maintype,
                subtype=subtype,
                filename=path.name,
            )

        return message


@dataclass(frozen=True, slots=True)
class MessageSummary:
    """The headers of one message in a mailbox."""

    uid: str
    subject: str = "(no subject)"
    sender: str = "(unknown sender)"
    sender_email: str = ""
    date: datetime | None = None
    flags: frozenset[str] = frozenset()
    size: int = 0
    mailbox: str = ""

    @property
    def unread(self) -> bool:
        """True when the message has not been read yet."""
        return "\\Seen" not in self.flags


@dataclass(frozen=True, slots=True)
class ParsedMessage:
    """A fully fetched message."""

    uid: str
    subject: str = "(no subject)"
    sender: str = "(unknown sender)"
    sender_email: str = ""
    recipients: tuple[str, ...] = ()
    cc: tuple[str, ...] = ()
    date: datetime | None = None
    text: str = ""
    html: str | None = None
    attachments: tuple[str, ...] = ()
