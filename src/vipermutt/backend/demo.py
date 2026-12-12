"""In-memory mail backends used by ``vipermutt demo`` and the test suite."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from email.message import EmailMessage
from types import TracebackType
from typing import Self

from ..models import Account, Draft, MessageSummary, ParsedMessage
from .imap_client import ImapError


@dataclass
class _DemoMessage:
    summary: MessageSummary
    message: ParsedMessage


def demo_account() -> Account:
    """A fake account used by demo mode."""
    return Account(
        email="you@example.com",
        password="demo",
        display_name="Demo User",
        smtp_host="smtp.example.com",
        imap_host="imap.example.com",
    )


class DemoStore:
    """Shared in-memory mail store for the demo IMAP/SMTP clients."""

    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime.now().astimezone()
        self.folders: dict[str, list[_DemoMessage]] = {}
        self._next_uid = 100
        self._seed()

    def new_uid(self) -> str:
        self._next_uid += 1
        return str(self._next_uid)

    def add(self, mailbox: str, item: _DemoMessage) -> None:
        self.folders.setdefault(mailbox, []).append(item)

    def add_sent(self, draft: Draft, account: Account, message: EmailMessage) -> None:
        uid = self.new_uid()
        recipients = tuple(draft.all_recipients())
        summary = MessageSummary(
            uid=uid,
            subject=draft.subject.strip() or "(no subject)",
            sender=account.display_name or account.email,
            sender_email=account.email,
            date=datetime.now().astimezone(),
            flags=frozenset({"\\Seen"}),
            size=len(message.as_bytes()),
        )
        parsed = ParsedMessage(
            uid=uid,
            subject=summary.subject,
            sender=summary.sender,
            sender_email=account.email,
            recipients=recipients,
            date=summary.date,
            text=draft.body,
            attachments=tuple(path.name for path in draft.attachments),
        )
        self.folders.setdefault("Sent", []).insert(0, _DemoMessage(summary, parsed))

    def _seed(self) -> None:
        now = self.now

        def message(
            folder: str,
            sender: str,
            email: str,
            subject: str,
            body: str,
            *,
            days: float = 1,
            unread: bool = False,
            attachments: tuple[str, ...] = (),
        ) -> None:
            uid = self.new_uid()
            date = now - timedelta(days=days)
            summary = MessageSummary(
                uid=uid,
                subject=subject,
                sender=sender,
                sender_email=email,
                date=date,
                flags=frozenset() if unread else frozenset({"\\Seen"}),
                size=len(body.encode()),
            )
            parsed = ParsedMessage(
                uid=uid,
                subject=subject,
                sender=sender,
                sender_email=email,
                recipients=("you@example.com",),
                date=date,
                text=body,
                attachments=attachments,
            )
            self.add(folder, _DemoMessage(summary, parsed))

        self.folders["INBOX"] = []
        self.folders["Drafts"] = []
        self.folders["Sent"] = []
        self.folders["Archive"] = []
        self.folders["Trash"] = []

        message(
            "INBOX",
            "ViperMutt",
            "hello@vipermutt.dev",
            "Welcome to ViperMutt",
            "ViperMutt is a small, vim-flavoured terminal mail client.\n\n"
            "This is demo mode: mail lives in memory and nothing is sent over "
            "the network.\n\n"
            "Try these:\n"
            "  j / k        move between messages\n"
            "  Enter        open a message\n"
            "  c            compose a message\n"
            "  :folder Sent switch folders\n"
            "  :help        see every command\n",
            days=0.02,
            unread=True,
        )
        message(
            "INBOX",
            "GitHub",
            "noreply@github.com",
            "[vipermutt] Security alert for your account",
            "Hi Demo User,\n\n"
            "A new sign-in was detected for your account.\n\n"
            "If this was you, no action is needed. If not, review your active "
            "sessions and change your password.\n\n"
            "The GitHub Team",
            days=0.3,
            unread=True,
        )
        message(
            "INBOX",
            "Lindze Parker",
            "Lindze@example.com",
            "Re: weekend plans",
            "Saturday works for me. There is a new ramen place near the park - "
            "want to meet there around seven?\n\nLindze",
            days=1.2,
            unread=True,
        )
        message(
            "INBOX",
            "The Pragmatic Engineer",
            "newsletter@example.com",
            "What is actually changing in software hiring",
            "This week: hiring freezes are easing, but the bar is different. "
            "Also inside: a postmortem of a nasty outage, and why small teams "
            "keep winning.\n\nRead online | Unsubscribe",
            days=2.4,
        )
        message(
            "INBOX",
            "Ada Lovelace",
            "ada@example.com",
            "Notes on the analytical engine",
            "I have attached the notes we discussed. Section three still needs "
            "a worked example, but the shape of the argument is there.\n\n"
            "- Ada\n\nP.S. The diagram is worth a look.",
            days=4.5,
            attachments=("analytical-engine-notes.md", "diagram.png"),
        )
        message(
            "INBOX",
            "Example Bank",
            "statements@example.com",
            "Your monthly statement is ready",
            "Your statement for last month is now available in online banking.\n\n"
            "This message is automated; please do not reply.",
            days=6.1,
        )

        message(
            "Sent",
            "Demo User",
            "you@example.com",
            "Re: weekend plans",
            "Seven works. I have heard good things about their spicy miso.\n\n"
            "See you Saturday!",
            days=1.1,
        )
        message(
            "Sent",
            "Demo User",
            "you@example.com",
            "Project update",
            "Quick update: the backend is wired up and the UI is coming "
            "together. I should have something to show by Friday.",
            days=3.2,
        )
        message(
            "Drafts",
            "Demo User",
            "you@example.com",
            "Ideas for the README",
            "Things to cover:\n\n"
            "- what ViperMutt is\n"
            "- Gmail app passwords\n"
            "- keybindings and commands\n"
            "- running the tests\n",
            days=0.7,
        )
        message(
            "Archive",
            "Old Mailing List",
            "list@example.com",
            "The archive is a good place to be",
            "This conversation has been archived. That is all.",
            days=45,
        )
        message(
            "Archive",
            "Ada Lovelace",
            "ada@example.com",
            "Earlier correspondence",
            "Keeping this for reference.\n\n- Ada",
            days=80,
        )
        message(
            "Trash",
            "Too Good To Be True",
            "winner@example.com",
            "You have won a prize!",
            "Congratulations! Reply with your bank details to claim.",
            days=10,
        )


class DemoImapClient:
    """An :class:`ImapClient` lookalike backed by :class:`DemoStore`."""

    def __init__(self, store: DemoStore | None = None) -> None:
        self.store = store or DemoStore()
        self.mailbox: str | None = None

    @property
    def connected(self) -> bool:
        return True

    def login(self) -> DemoImapClient:
        return self

    def list_mailboxes(self) -> list[str]:
        return list(self.store.folders)

    def status(self, mailbox: str) -> tuple[int, int]:
        messages = self.store.folders.get(mailbox, [])
        return len(messages), sum(item.summary.unread for item in messages)

    def list_messages(self, mailbox: str = "INBOX", limit: int = 100) -> list[MessageSummary]:
        self.mailbox = mailbox
        messages = self.store.folders.get(mailbox, [])
        return [
            replace(item.summary, mailbox=mailbox)
            for item in messages[:limit]
        ]

    def search(
        self,
        query: str,
        mailboxes: list[str] | None = None,
        limit_per_folder: int = 100,
    ) -> list[MessageSummary]:
        needle = query.strip().casefold()
        if not needle:
            return []

        results: list[MessageSummary] = []
        for mailbox in mailboxes or list(self.store.folders):
            matches: list[MessageSummary] = []
            for item in self.store.folders.get(mailbox, []):
                haystacks = (
                    item.summary.subject,
                    item.summary.sender,
                    item.summary.sender_email,
                    item.message.text,
                )
                if any(needle in value.casefold() for value in haystacks):
                    matches.append(replace(item.summary, mailbox=mailbox))
            if limit_per_folder > 0:
                matches = matches[:limit_per_folder]
            results.extend(matches)
        return results

    def _find(self, mailbox: str, uid: str) -> tuple[int, _DemoMessage]:
        for index, item in enumerate(self.store.folders.get(mailbox, [])):
            if item.summary.uid == uid:
                return index, item
        raise ImapError(f"Message {uid} not found in {mailbox}.")

    def fetch_message(
        self,
        mailbox: str,
        uid: str,
        mark_seen: bool = True,
    ) -> ParsedMessage:
        self.mailbox = mailbox
        index, item = self._find(mailbox, uid)
        if mark_seen and item.summary.unread:
            item.summary = replace(
                item.summary,
                flags=item.summary.flags | {"\\Seen"},
            )
            self.store.folders[mailbox][index] = item
        return item.message

    def mark_read(self, mailbox: str, uid: str, read: bool = True) -> None:
        index, item = self._find(mailbox, uid)
        flags = set(item.summary.flags)
        if read:
            flags.add("\\Seen")
        else:
            flags.discard("\\Seen")
        item.summary = replace(item.summary, flags=frozenset(flags))
        self.store.folders[mailbox][index] = item

    def delete(self, mailbox: str, uid: str) -> None:
        index, _ = self._find(mailbox, uid)
        del self.store.folders[mailbox][index]

    def move(self, mailbox: str, uid: str, destination: str) -> None:
        if mailbox == destination:
            return
        index, item = self._find(mailbox, uid)
        del self.store.folders[mailbox][index]
        self.store.add(destination, item)

    def close(self) -> None:
        self.mailbox = None

    def __enter__(self) -> Self:
        return self.login()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class DemoSmtpClient:
    """An :class:`SmtpClient` lookalike that keeps sent mail in memory."""

    def __init__(self, account: Account, store: DemoStore | None = None) -> None:
        self.account = account
        self.store = store or DemoStore()
        self.sent: list[EmailMessage] = []
        self._logged_in = False

    @property
    def connected(self) -> bool:
        return self._logged_in

    def login(self) -> DemoSmtpClient:
        self._logged_in = True
        return self

    def send(self, draft: Draft) -> None:
        errors = draft.validate()
        if errors:
            raise ValueError(" ".join(errors))
        message = draft.to_message(self.account)
        if "Bcc" in message:
            del message["Bcc"]
        self.sent.append(message)
        self.store.add_sent(draft, self.account, message)

    def close(self) -> None:
        self._logged_in = False

    def __enter__(self) -> Self:
        return self.login()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
