"""Textual screens for composing mail and confirming risky actions."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static, TextArea

from ..models import Account, Draft, split_addresses


class ConfirmScreen(ModalScreen[bool]):
    """A tiny yes/no dialog."""

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("n", "cancel", "No"),
        Binding("y", "confirm", "Yes"),
    ]

    CSS = """
    ConfirmScreen {
        align: center middle;
        background: $background 60%;
    }
    #confirm-dialog {
        width: 64;
        height: auto;
        padding: 1 2;
        border: thick $error;
        background: $surface;
    }
    #confirm-message {
        width: 1fr;
        margin-bottom: 1;
    }
    #confirm-buttons {
        height: auto;
        align-horizontal: right;
    }
    #confirm-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, message: str, confirm_label: str = "Confirm") -> None:
        super().__init__()
        self.message = message
        self.confirm_label = confirm_label

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-dialog"):
            yield Static(Text(self.message), id="confirm-message")
            with Horizontal(id="confirm-buttons"):
                yield Button("Cancel", id="confirm-no")
                yield Button(self.confirm_label, variant="error", id="confirm-yes")

    def on_mount(self) -> None:
        self.query_one("#confirm-no", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def action_confirm(self) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#confirm-no")
    def _no(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#confirm-yes")
    def _yes(self) -> None:
        self.dismiss(True)


class ComposeScreen(ModalScreen[bool]):
    """Compose a new message."""

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("ctrl+s", "send", "Send"),
    ]

    CSS = """
    ComposeScreen {
        align: center middle;
        background: $background 60%;
    }
    #compose-dialog {
        width: 90%;
        max-width: 120;
        height: 90%;
        padding: 1 2;
        border: thick $accent;
        background: $surface;
    }
    #compose-title {
        height: 1;
        text-style: bold;
        margin-bottom: 1;
    }
    .field-label {
        height: 1;
        color: $text-muted;
        margin-top: 1;
    }
    #compose-error {
        color: $error;
        height: auto;
        margin-top: 1;
    }
    #compose-body {
        height: 1fr;
        border: round $panel;
    }
    #compose-buttons {
        height: auto;
        align-horizontal: right;
        margin-top: 1;
    }
    #compose-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, account: Account, send: Callable[[Draft], None]) -> None:
        super().__init__()
        self.account = account
        self._send = send

    def compose(self) -> ComposeResult:
        with Vertical(id="compose-dialog"):
            yield Label("New message", id="compose-title")
            yield Label("To", classes="field-label")
            yield Input(placeholder="ada@example.com, bob@example.com", id="compose-to")
            yield Label("Cc", classes="field-label")
            yield Input(placeholder="optional", id="compose-cc")
            yield Label("Bcc", classes="field-label")
            yield Input(placeholder="optional", id="compose-bcc")
            yield Label("Subject", classes="field-label")
            yield Input(placeholder="Subject", id="compose-subject")
            yield Label("Attachments", classes="field-label")
            yield Input(placeholder="optional, comma separated paths", id="compose-attachments")
            yield Label("Message", classes="field-label")
            yield TextArea(id="compose-body")
            yield Static("", id="compose-error")
            with Horizontal(id="compose-buttons"):
                yield Button("Cancel", id="compose-cancel")
                yield Button("Send", variant="primary", id="compose-send")

    def on_mount(self) -> None:
        self.query_one("#compose-to", Input).focus()

    def _draft(self) -> Draft:
        attachments = [
            Path(part.strip())
            for part in self.query_one("#compose-attachments", Input).value.split(",")
            if part.strip()
        ]
        return Draft(
            to=split_addresses(self.query_one("#compose-to", Input).value),
            cc=split_addresses(self.query_one("#compose-cc", Input).value),
            bcc=split_addresses(self.query_one("#compose-bcc", Input).value),
            subject=self.query_one("#compose-subject", Input).value,
            body=self.query_one("#compose-body", TextArea).text,
            attachments=attachments,
        )

    def _show_error(self, message: str) -> None:
        self.query_one("#compose-error", Static).update(Text(message))

    def _set_busy(self, busy: bool) -> None:
        button = self.query_one("#compose-send", Button)
        button.disabled = busy
        button.label = "Sending…" if busy else "Send"

    async def _send_message(self) -> None:
        self._show_error("")
        draft = self._draft()
        errors = draft.validate()
        if errors:
            self._show_error("\n".join(errors))
            return

        self._set_busy(True)
        try:
            await asyncio.to_thread(self._send, draft)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self._set_busy(False)
            self._show_error(str(exc))
            return

        self.dismiss(True)

    def action_send(self) -> None:
        self.run_worker(self._send_message(), group="send", exclusive=True)

    def action_cancel(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#compose-cancel")
    def _cancel_pressed(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#compose-send")
    def _send_pressed(self) -> None:
        self.action_send()
