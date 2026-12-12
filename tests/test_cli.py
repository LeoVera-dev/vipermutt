
from typing import ClassVar

from vipermutt import cli
from vipermutt.models import Account, Draft

ACCOUNT = Account(email="me@example.com", password="secret")


class FakeSmtp:
    sent: ClassVar[list[Draft]] = []
    closed = False

    def __init__(self, account: Account) -> None:
        self.account = account

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        FakeSmtp.closed = True

    def send(self, draft: Draft) -> None:
        self.sent.append(draft)


class FakeImap:
    def __init__(self, account: Account) -> None:
        self.account = account

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        pass

    def list_mailboxes(self) -> list[str]:
        return ["INBOX", "[Gmail]/Sent Mail"]

    def status(self, mailbox: str) -> tuple[int, int]:
        return 4, 1


def test_env_file_can_come_before_or_after_subcommand() -> None:
    parser = cli.build_parser()

    before = parser.parse_args(
        ["--env-file", "a.env", "send", "-t", "a@b.com", "-b", "x"]
    )
    after = parser.parse_args(
        ["send", "-t", "a@b.com", "-b", "x", "--env-file", "b.env"]
    )

    assert before.env_file == "a.env"
    assert after.env_file == "b.env"


def test_default_env_file() -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["check"])
    assert not hasattr(args, "env_file") or args.env_file == ".env"


def test_send_rejects_invalid_recipient(capsys) -> None:
    exit_code = cli.main(["send", "-t", "not-an-email", "-b", "hello"])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "invalid address" in captured.err


def test_send_success(monkeypatch, tmp_path, capsys) -> None:
    FakeSmtp.sent = []
    FakeSmtp.closed = False
    monkeypatch.setattr(cli, "load_account", lambda path: ACCOUNT)
    monkeypatch.setattr(cli, "SmtpClient", FakeSmtp)

    attachment = tmp_path / "notes.txt"
    attachment.write_text("hello", encoding="utf-8")

    exit_code = cli.main(
        [
            "send",
            "-t",
            "Ada <ada@example.com>",
            "--cc",
            "bob@example.com",
            "--bcc",
            "secret@example.com",
            "-s",
            "Hi",
            "-b",
            "Body text",
            "-a",
            str(attachment),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Sent to" in captured.out
    assert FakeSmtp.closed
    assert len(FakeSmtp.sent) == 1
    draft = FakeSmtp.sent[0]
    assert draft.subject == "Hi"
    assert draft.to == ["Ada <ada@example.com>"]
    assert draft.cc == ["bob@example.com"]
    assert draft.bcc == ["secret@example.com"]
    assert draft.attachments == [attachment]


def test_send_body_file(monkeypatch, tmp_path) -> None:
    FakeSmtp.sent = []
    monkeypatch.setattr(cli, "load_account", lambda path: ACCOUNT)
    monkeypatch.setattr(cli, "SmtpClient", FakeSmtp)

    body_file = tmp_path / "body.txt"
    body_file.write_text("Body from file", encoding="utf-8")

    exit_code = cli.main(
        ["send", "-t", "ada@example.com", "-f", str(body_file)]
    )

    assert exit_code == 0
    assert FakeSmtp.sent[0].body == "Body from file"


def test_check(monkeypatch) -> None:
    monkeypatch.setattr(cli, "load_account", lambda path: ACCOUNT)
    monkeypatch.setattr(cli, "ImapClient", FakeImap)
    monkeypatch.setattr(cli, "SmtpClient", FakeSmtp)

    assert cli.main(["check"]) == 0


def test_missing_configuration_returns_error(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(
        cli,
        "load_account",
        lambda path: (_ for _ in ()).throw(
            cli.ConfigError("Missing VMP_EMAIL and VMP_PASSWORD.")
        ),
    )

    exit_code = cli.main(["check", "--env-file", str(tmp_path / "missing.env")])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "Missing VMP_EMAIL" in captured.err


def test_version(capsys) -> None:
    try:
        cli.main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    out = capsys.readouterr().out
    assert "vipermutt" in out
