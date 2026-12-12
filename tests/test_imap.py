import imaplib
from email.message import EmailMessage
from typing import ClassVar

import pytest

from vipermutt.backend import imap_client as imap_module
from vipermutt.backend.imap_client import ImapClient, ImapError
from vipermutt.models import Account

ACCOUNT = Account(email="me@example.com", password="secret")

HEADERS = {
    "1": (
        b"Subject: Welcome\r\n"
        b"From: ViperMutt <hello@vipermutt.dev>\r\n"
        b"To: Me <me@example.com>\r\n"
        b"Date: Tue, 17 Feb 2026 08:00:00 -0600\r\n\r\n"
    ),
    "2": (
        b"Subject: Hello\r\n"
        b"From: Ada Lovelace <ada@example.com>\r\n"
        b"To: Me <me@example.com>\r\n"
        b"Date: Tue, 17 Feb 2026 09:41:00 -0600\r\n\r\n"
    ),
    "3": (
        b"Subject: Old news\r\n"
        b"From: bob@example.com\r\n"
        b"To: Me <me@example.com>\r\n"
        b"Date: Mon, 16 Feb 2026 18:00:00 -0600\r\n\r\n"
    ),
}

FLAGS = {"1": r"\Seen", "2": "", "3": r"\Seen"}


def _full_message() -> bytes:
    message = EmailMessage()
    message["Subject"] = "Full message"
    message["From"] = "Ada Lovelace <ada@example.com>"
    message["To"] = "Me <me@example.com>"
    message["Date"] = "Tue, 17 Feb 2026 09:41:00 -0600"
    message.set_content("Body text")
    message.add_alternative("<p>Body <b>html</b></p>", subtype="html")
    return message.as_bytes()


class FakeIMAP:
    instances: ClassVar[list["FakeIMAP"]] = []

    def __init__(self, host: str, port: int, ssl_context=None, timeout=None) -> None:
        self.host = host
        self.port = port
        self.ssl_context = ssl_context
        self.timeout = timeout
        self.calls: list[tuple] = []
        self.credentials: tuple[str, str] | None = None
        self.selected: str | None = None
        self.readonly: bool | None = None
        self.expunged = False
        self.logged_out = False
        self.search_result = b"1 2 3"
        self.full_message = _full_message()
        FakeIMAP.instances.append(self)

    def login(self, email: str, password: str):
        self.credentials = (email, password)
        return "OK", [b"logged in"]

    def list(self):
        return "OK", [
            b'(\\HasNoChildren) "/" "INBOX"',
            b'(\\HasNoChildren) "/" "[Gmail]/Sent Mail"',
            b'(\\Noselect) "/" "[Gmail]"',
        ]

    def status(self, mailbox: str, fields: str):
        self.calls.append(("status", mailbox, fields))
        if mailbox == '"Broken"':
            return "NO", [b"unsupported"]
        return "OK", [b'"INBOX" (MESSAGES 3 UNSEEN 1)']

    def select(self, mailbox: str, readonly: bool = False):
        self.selected = mailbox
        self.readonly = readonly
        return "OK", [b"3"]

    def uid(self, command: str, *args):
        self.calls.append(("uid", command, *args))
        if command == "search":
            return "OK", [self.search_result]
        if command == "fetch":
            selector, query = args
            if query == "(BODY.PEEK[])":
                return "OK", [(b"1 (UID 2 BODY[] {12}", self.full_message), b")"]
            data: list[object] = []
            for uid in selector.split(","):
                raw = HEADERS[uid]
                meta = (
                    f"1 (UID {uid} FLAGS ({FLAGS[uid]}) RFC822.SIZE 123 "
                    f"BODY[HEADER.FIELDS (SUBJECT FROM TO DATE)] {{{len(raw)}}}"
                ).encode()
                data.append((meta, raw))
                data.append(b")")
            return "OK", data
        if command in {"store", "copy"}:
            return "OK", [b"1"]
        return "OK", [b""]

    def response(self, key: str):
        return "OK", [b"2"]

    def expunge(self):
        self.expunged = True
        return "OK", [b"1"]

    def logout(self):
        self.logged_out = True
        return "BYE", [b"bye"]


class FailingIMAP(FakeIMAP):
    def login(self, email: str, password: str):
        raise imaplib.IMAP4.error("bad credentials")


@pytest.fixture(autouse=True)
def clear_instances() -> None:
    FakeIMAP.instances.clear()


def test_login_and_list_mailboxes(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)

    assert client.login() is client
    folders = client.list_mailboxes()

    connection = FakeIMAP.instances[0]
    assert (connection.host, connection.port) == ("imap.gmail.com", 993)
    assert connection.ssl_context is not None
    assert connection.credentials == ("me@example.com", "secret")
    assert folders == ["INBOX", "[Gmail]/Sent Mail"]
    assert client.connected


def test_status(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    assert client.status("INBOX") == (3, 1)


def test_status_falls_back_to_select(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    assert client.status("Broken") == (3, 2)
    assert FakeIMAP.instances[0].selected == '"Broken"'


def test_select_quotes_gmail_folder(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    assert client.select("[Gmail]/Sent Mail") == 3

    connection = FakeIMAP.instances[0]
    assert connection.selected == '"[Gmail]/Sent Mail"'
    assert connection.readonly is True


def test_list_messages_newest_first(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    summaries = client.list_messages("INBOX")

    assert [summary.uid for summary in summaries] == ["3", "2", "1"]
    assert [summary.subject for summary in summaries] == [
        "Old news",
        "Hello",
        "Welcome",
    ]
    assert summaries[1].sender == "Ada Lovelace"
    assert summaries[1].sender_email == "ada@example.com"
    assert summaries[1].unread
    assert not summaries[0].unread

    connection = FakeIMAP.instances[0]
    assert connection.selected == '"INBOX"'
    assert connection.readonly is True


def test_list_messages_limit(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    summaries = client.list_messages("INBOX", limit=2)

    assert [summary.uid for summary in summaries] == ["3", "2"]
    fetch_calls = [
        call for call in FakeIMAP.instances[0].calls if call[:2] == ("uid", "fetch")
    ]
    assert fetch_calls[0][2] == "3,2"


def test_list_messages_empty(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()
    FakeIMAP.instances[0].search_result = b""

    assert client.list_messages("INBOX") == []


def test_search_uses_text_and_spans_folders(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    summaries = client.search("welcome")

    assert [summary.uid for summary in summaries] == ["3", "2", "1"]
    assert all(summary.mailbox == "INBOX" for summary in summaries)

    search_calls = [
        call
        for call in FakeIMAP.instances[0].calls
        if call[:2] == ("uid", "search") and "TEXT" in call
    ]
    assert len(search_calls) >= 1
    assert "welcome" in str(search_calls[0])


def test_search_ignores_blank_queries(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    assert client.search("   ") == []
    assert not any(
        call[:2] == ("uid", "search")
        for call in FakeIMAP.instances[0].calls
    )


def test_fetch_message_marks_seen(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    message = client.fetch_message("INBOX", "2")

    assert message.uid == "2"
    assert message.subject == "Full message"
    assert "Body text" in message.text
    assert message.html is not None and "Body" in message.html

    connection = FakeIMAP.instances[0]
    assert connection.readonly is False
    assert ("uid", "store", "2", "+FLAGS", "(\\Seen)") in connection.calls


def test_fetch_message_without_marking_seen(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    client.fetch_message("INBOX", "2", mark_seen=False)

    connection = FakeIMAP.instances[0]
    assert connection.readonly is True
    assert not any(call[:2] == ("uid", "store") for call in connection.calls)


def test_fetch_missing_message(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()
    FakeIMAP.instances[0].full_message = b""

    with pytest.raises(ImapError, match="returned no data"):
        client.fetch_message("INBOX", "2")


def test_mark_read_and_unread(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    client.mark_read("INBOX", "2")
    client.mark_read("INBOX", "2", read=False)

    calls = FakeIMAP.instances[0].calls
    assert ("uid", "store", "2", "+FLAGS", "(\\Seen)") in calls
    assert ("uid", "store", "2", "-FLAGS", "(\\Seen)") in calls


def test_delete(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    client.delete("INBOX", "2")

    connection = FakeIMAP.instances[0]
    assert ("uid", "store", "2", "+FLAGS", "(\\Deleted)") in connection.calls
    assert connection.expunged


def test_move(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    client.move("INBOX", "2", "Archive")

    connection = FakeIMAP.instances[0]
    assert ("uid", "copy", "2", '"Archive"') in connection.calls
    assert ("uid", "store", "2", "+FLAGS", "(\\Deleted)") in connection.calls
    assert connection.expunged


def test_move_to_same_folder_is_noop(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()
    FakeIMAP.instances[0].calls.clear()

    client.move("INBOX", "2", "INBOX")

    assert FakeIMAP.instances[0].calls == []


def test_close_logs_out(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FakeIMAP)
    client = ImapClient(ACCOUNT)
    client.login()

    client.close()

    assert FakeIMAP.instances[0].logged_out
    assert not client.connected


def test_login_failure(monkeypatch) -> None:
    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", FailingIMAP)

    with pytest.raises(ImapError, match="IMAP login failed"):
        ImapClient(ACCOUNT).login()


def test_connect_failure(monkeypatch) -> None:
    def explode(*args, **kwargs):
        raise OSError("no route to host")

    monkeypatch.setattr(imap_module.imaplib, "IMAP4_SSL", explode)

    with pytest.raises(ImapError, match="Could not connect"):
        ImapClient(ACCOUNT).login()


def test_operations_require_connection() -> None:
    client = ImapClient(ACCOUNT)
    with pytest.raises(ImapError, match="Not connected"):
        client.list_mailboxes()
