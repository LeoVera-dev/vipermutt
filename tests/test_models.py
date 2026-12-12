from email import message_from_bytes, policy
from pathlib import Path

from vipermutt.models import (
    Account,
    Draft,
    format_address_list,
    is_valid_address,
    split_addresses,
)

ACCOUNT = Account(
    email="me@example.com",
    password="secret",
    display_name="Me",
)


def test_split_addresses_handles_names_and_duplicates() -> None:
    assert split_addresses(
        "Ada <ada@example.com>, bob@example.com, Ada <ada@example.com>"
    ) == ["Ada <ada@example.com>", "bob@example.com"]


def test_format_address_list_accepts_lists() -> None:
    assert format_address_list(["a@example.com", "B <b@example.com>"]) == (
        "a@example.com, B <b@example.com>"
    )


def test_address_validation() -> None:
    assert is_valid_address("ada@example.com")
    assert is_valid_address("Ada Lovelace <ada@example.com>")
    assert not is_valid_address("nope")
    assert not is_valid_address("nope@example")
    assert not is_valid_address("two words@example.com")


def test_account_repr_hides_password() -> None:
    assert "secret" not in repr(ACCOUNT)
    assert ACCOUNT.from_header == "Me <me@example.com>"


def test_draft_validation() -> None:
    assert Draft(to=["ada@example.com"]).validate() == []

    errors = Draft(to=[], cc=["bad"]).validate()
    assert len(errors) == 2
    assert "at least one recipient" in errors[0]
    assert "invalid address" in errors[1]

    missing = Draft(to=["ada@example.com"], attachments=[Path("/no/such/file")])
    assert "Attachment not found" in missing.validate()[0]


def test_draft_to_message_headers_and_body() -> None:
    message = Draft(
        to=["ada@example.com"],
        cc=["bob@example.com"],
        bcc=["secret@example.com"],
        subject="  Hello  ",
        body="Hi there",
    ).to_message(ACCOUNT)

    assert message["Subject"] == "Hello"
    assert message["From"] == "Me <me@example.com>"
    assert message["To"] == "ada@example.com"
    assert message["Cc"] == "bob@example.com"
    assert message["Bcc"] == "secret@example.com"
    assert message.get_content().strip() == "Hi there"


def test_draft_to_message_defaults_subject() -> None:
    message = Draft(to=["ada@example.com"], subject="   ").to_message(ACCOUNT)
    assert message["Subject"] == "(no subject)"


def test_draft_to_message_attaches_files(tmp_path) -> None:
    attachment = tmp_path / "notes.txt"
    attachment.write_text("hello attachment", encoding="utf-8")

    message = Draft(
        to=["ada@example.com"],
        subject="Files",
        body="See attached",
        attachments=[attachment],
    ).to_message(ACCOUNT)

    parsed = message_from_bytes(message.as_bytes(), policy=policy.default)
    attachments = list(parsed.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "notes.txt"
    assert attachments[0].get_content_type() == "text/plain"
    assert attachments[0].get_content().strip() == "hello attachment"
