import smtplib
from dataclasses import replace
from typing import ClassVar

import pytest

from vipermutt.backend import smtp_client as smtp_module
from vipermutt.backend.smtp_client import SmtpClient, SmtpError
from vipermutt.models import Account, Draft

ACCOUNT = Account(email="me@gmail.com", password="app-password", display_name="Me")
DRAFT = Draft(
    to=["ada@example.com"],
    cc=["bob@example.com"],
    bcc=["secret@example.com"],
    subject="Hello",
    body="Hi there",
)


class FakeSMTP:
    instances: ClassVar[list["FakeSMTP"]] = []

    def __init__(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        context=None,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.credentials: tuple[str, str] | None = None
        self.sent: list[tuple[object, str | None, list[str] | None]] = []
        self.starttls_context = None
        self.quit_called = False
        FakeSMTP.instances.append(self)

    def login(self, email: str, password: str):
        self.credentials = (email, password)
        return "OK", [b"logged in"]

    def starttls(self, context=None):
        self.starttls_context = context
        return "OK", [b"ready"]

    def send_message(self, message, from_addr=None, to_addrs=None):
        self.sent.append((message, from_addr, to_addrs))
        return {}

    def quit(self) -> None:
        self.quit_called = True


class FailingSMTP(FakeSMTP):
    def login(self, email: str, password: str):
        raise smtplib.SMTPAuthenticationError(535, b"bad credentials")


@pytest.fixture(autouse=True)
def clear_instances() -> None:
    FakeSMTP.instances.clear()


def test_send_uses_ssl_and_all_recipients(monkeypatch) -> None:
    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", FakeSMTP)
    client = SmtpClient(ACCOUNT)

    client.send(DRAFT)

    connection = FakeSMTP.instances[0]
    assert (connection.host, connection.port) == ("smtp.gmail.com", 465)
    assert connection.timeout == 30.0
    assert connection.context is not None
    assert connection.credentials == ("me@gmail.com", "app-password")

    message, from_addr, recipients = connection.sent[0]
    assert from_addr == "me@gmail.com"
    assert set(recipients) == {
        "ada@example.com",
        "bob@example.com",
        "secret@example.com",
    }
    assert message["From"] == "Me <me@gmail.com>"
    assert message["To"] == "ada@example.com"
    assert message["Cc"] == "bob@example.com"
    assert message["Bcc"] is None
    assert "Hi there" in message.get_content()


def test_send_with_starttls(monkeypatch) -> None:
    monkeypatch.setattr(smtp_module.smtplib, "SMTP", FakeSMTP)
    account = replace(ACCOUNT, smtp_port=587, smtp_security="starttls")
    client = SmtpClient(account)

    client.send(DRAFT)

    connection = FakeSMTP.instances[0]
    assert (connection.host, connection.port) == ("smtp.gmail.com", 587)
    assert connection.starttls_context is not None


def test_send_validates_before_connecting(monkeypatch) -> None:
    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", FakeSMTP)
    client = SmtpClient(ACCOUNT)

    with pytest.raises(ValueError, match="at least one recipient"):
        client.send(Draft(body="no recipients"))

    assert FakeSMTP.instances == []


def test_login_failure_raises_smtp_error(monkeypatch) -> None:
    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", FailingSMTP)
    client = SmtpClient(ACCOUNT)

    with pytest.raises(SmtpError, match="SMTP login failed"):
        client.send(DRAFT)


def test_connect_failure_raises_smtp_error(monkeypatch) -> None:
    def explode(*args, **kwargs):
        raise OSError("no route to host")

    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", explode)
    client = SmtpClient(ACCOUNT)

    with pytest.raises(SmtpError, match="Could not connect"):
        client.send(DRAFT)


def test_send_failure_raises_smtp_error(monkeypatch) -> None:
    class BrokenSMTP(FakeSMTP):
        def send_message(self, *args, **kwargs):
            raise smtplib.SMTPServerDisconnected("gone")

    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", BrokenSMTP)
    client = SmtpClient(ACCOUNT)

    with pytest.raises(SmtpError, match="Could not send message"):
        client.send(DRAFT)


def test_context_manager_logs_in_once_and_closes(monkeypatch) -> None:
    monkeypatch.setattr(smtp_module.smtplib, "SMTP_SSL", FakeSMTP)
    client = SmtpClient(ACCOUNT)

    with client as smtp:
        assert smtp is client
        assert client.connected
        smtp.send(DRAFT)
        assert smtp.connected

    connection = FakeSMTP.instances[0]
    assert connection.quit_called
    assert not client.connected


def test_close_without_connection_is_safe() -> None:
    client = SmtpClient(ACCOUNT)
    client.close()
    assert not client.connected
