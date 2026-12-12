"""Tests for the compose buffer parser."""

from pathlib import Path

from vipermutt.ui.editor import draft_from_buffer, parse_compose_buffer


def test_parse_compose_buffer_headers_and_body() -> None:
    headers, body = parse_compose_buffer(
        "To: Ada <ada@example.com>\n"
        "Cc: bob@example.com\n"
        "Subject: Hello\n"
        "\n"
        "First line.\n"
        "Second line.\n"
    )

    assert headers["to"] == "Ada <ada@example.com>"
    assert headers["cc"] == "bob@example.com"
    assert headers["subject"] == "Hello"
    assert body == "First line.\nSecond line."


def test_unrecognised_line_starts_the_body() -> None:
    headers, body = parse_compose_buffer("Subject: Hello\nThis is body text.\n")

    assert headers == {"subject": "Hello"}
    assert body == "This is body text."


def test_draft_from_buffer_accepts_continuations_and_attachments(tmp_path) -> None:
    attachment = tmp_path / "note.txt"
    attachment.write_text("hello")

    draft = draft_from_buffer(
        "To: ada@example.com\n"
        "To: bob@example.com\n"
        "attach: note.txt\n"
        "\n"
        "Body\n"
    )

    assert draft.to == ["ada@example.com", "bob@example.com"]
    assert draft.attachments == [Path("note.txt")]
    assert draft.body == "Body"


def test_draft_from_buffer_without_headers_treats_everything_as_body() -> None:
    draft = draft_from_buffer("Just a body, no headers.\n")

    assert draft.to == []
    assert draft.subject == ""
    assert draft.body == "Just a body, no headers."
