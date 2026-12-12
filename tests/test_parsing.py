from email.message import EmailMessage

from vipermutt.backend.parsing import (
    decode_header_value,
    html_to_text,
    parse_date,
    parse_flags,
    parse_message,
    summary_from_fetch,
)


def test_decode_header_value() -> None:
    assert decode_header_value(None) == ""
    assert decode_header_value("plain") == "plain"
    assert decode_header_value("=?utf-8?B?Q2Fmw6k=?=") == "Café"


def test_parse_date() -> None:
    parsed = parse_date("Tue, 17 Feb 2026 09:41:00 -0600")
    assert parsed is not None
    assert parsed.year == 2026
    assert parsed.hour == 9
    assert parse_date("not a date") is None
    assert parse_date(None) is None


def test_parse_flags() -> None:
    assert parse_flags(None) == frozenset()
    assert parse_flags(rb"\Seen \Flagged") == {"\\Seen", "\\Flagged"}
    assert parse_flags(r"\Seen") == {"\\Seen"}


def _raw_message(
    *,
    subject: str = "Hello",
    sender: str = "Ada Lovelace <ada@example.com>",
    body: str = "Plain body",
    html: str | None = None,
    attachment: tuple[str, bytes] | None = None,
) -> bytes:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = "Me <me@example.com>"
    message["Cc"] = "Bob <bob@example.com>"
    message["Date"] = "Tue, 17 Feb 2026 09:41:00 -0600"
    message.set_content(body)
    if html is not None:
        message.add_alternative(html, subtype="html")
    if attachment is not None:
        filename, payload = attachment
        message.add_attachment(
            payload,
            maintype="application",
            subtype="octet-stream",
            filename=filename,
        )
    return message.as_bytes()


def test_summary_from_fetch() -> None:
    raw = _raw_message(subject="A subject")
    meta = (
        b"1 (UID 42 FLAGS (\\Seen \\Flagged) RFC822.SIZE 1234 "
        b"BODY[HEADER.FIELDS (SUBJECT FROM TO DATE)] {999}"
    )

    summary = summary_from_fetch(meta, raw)

    assert summary.uid == "42"
    assert summary.subject == "A subject"
    assert summary.sender == "Ada Lovelace"
    assert summary.sender_email == "ada@example.com"
    assert summary.size == 1234
    assert summary.flags == {"\\Seen", "\\Flagged"}
    assert not summary.unread
    assert summary.date is not None


def test_summary_from_fetch_without_uid_uses_fallback() -> None:
    summary = summary_from_fetch(b"1 (FLAGS ())", _raw_message(), fallback_uid="7")
    assert summary.uid == "7"
    assert summary.unread


def test_summary_unknown_sender() -> None:
    summary = summary_from_fetch(b"1 (UID 1 FLAGS ())", b"Subject: X\r\n\r\n")
    assert summary.sender == "(unknown sender)"
    assert summary.sender_email == ""


def test_parse_message_multipart_with_attachment() -> None:
    raw = _raw_message(
        subject="Notes",
        html="<p>HTML body</p>",
        attachment=("notes.txt", b"attachment data"),
    )

    message = parse_message(raw, uid="9")

    assert message.uid == "9"
    assert message.subject == "Notes"
    assert message.sender == "Ada Lovelace"
    assert message.sender_email == "ada@example.com"
    assert message.recipients == ("me@example.com",)
    assert message.cc == ("bob@example.com",)
    assert "Plain body" in message.text
    assert message.html is not None and "HTML body" in message.html
    assert message.attachments == ("notes.txt",)
    assert message.date is not None


def test_parse_message_html_only_falls_back_to_text() -> None:
    raw = _raw_message(body="", html="<p>Hello <b>world</b></p><br>Second line")

    message = parse_message(raw)

    assert "Hello world" in message.text
    assert "Second line" in message.text


def test_html_to_text_removes_scripts_and_entities() -> None:
    text = html_to_text(
        "<style>p{color:red}</style><p>Fish &amp; chips</p>"
        "<script>alert('x')</script><p>Done</p>"
    )
    assert "color" not in text
    assert "alert" not in text
    assert "Fish & chips" in text
    assert "Done" in text


def test_parse_message_handles_missing_headers() -> None:
    message = parse_message(b"not really a message")
    assert message.subject == "(no subject)"
    assert message.sender == "(unknown sender)"
