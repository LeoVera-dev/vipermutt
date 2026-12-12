"""Textual screens for composing mail and confirming risky actions."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import ClassVar

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static

from ..models import Account, Draft
from .editor import COMPOSE_TEMPLATE, VimTextArea, draft_from_buffer


class ConfirmScreen(ModalScreen[bool]):
    """A tiny yes/no dialog."""

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("n", "cancel", "No"),
        Binding("N", "cancel", "No"),
        Binding("y", "confirm", "Yes"),
        Binding("Y", "confirm", "Yes"),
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
    #confirm-hint {
        color: $text-muted;
        height: 1;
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
            yield Static("y/Enter confirm  ·  n/Esc cancel", id="confirm-hint")
            with Horizontal(id="confirm-buttons"):
                yield Button("Cancel", id="confirm-no")
                yield Button(self.confirm_label, variant="error", id="confirm-yes")

    def on_mount(self) -> None:
        # Keep the whole dialog keyboard-first: Enter confirms, Esc cancels.
        self.query_one("#confirm-yes", Button).focus()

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
    """Compose a message in a single vim-editable text buffer.

    Header lines (To, Cc, Bcc, Subject, Attachments) live above a blank line;
    everything after the blank line is the message body.
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("ctrl+s", "send", "Send"),
        Binding("ctrl+g", "cancel", "Cancel"),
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
    #compose-title-row {
        height: 1;
        margin-bottom: 1;
    }
    #compose-title {
        width: 1fr;
        text-style: bold;
    }
    #compose-mode {
        width: auto;
        color: $accent;
        text-style: bold;
    }
    #compose-buffer {
        height: 1fr;
        border: round $panel;
    }
    #compose-error {
        color: $error;
        height: auto;
        margin-top: 1;
    }
    #compose-hint {
        color: $text-muted;
        height: 1;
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
            with Horizontal(id="compose-title-row"):
                yield Label("New message", id="compose-title")
                yield Static("[INSERT]", id="compose-mode")
            yield VimTextArea(
                COMPOSE_TEMPLATE,
                id="compose-buffer",
                on_mode_change=self._mode_changed,
                on_escape=self.action_cancel,
            )
            yield Static("", id="compose-error")
            yield Static(
                "Esc normal · i insert · gg/G top/bottom · dd/dw delete · "
                "yy/p yank/paste · Ctrl-S send · Ctrl-G cancel",
                id="compose-hint",
            )
            with Horizontal(id="compose-buttons"):
                yield Button("Cancel", id="compose-cancel")
                yield Button("Send", variant="primary", id="compose-send")

    def on_mount(self) -> None:
        editor = self.query_one("#compose-buffer", VimTextArea)
        editor.move_cursor(editor.document.end)
        editor.focus()

    def _mode_changed(self, insert: bool) -> None:
        self.query_one("#compose-mode", Static).update(
            "[INSERT]" if insert else "[NORMAL]"
        )

    def _draft(self) -> Draft:
        editor = self.query_one("#compose-buffer", VimTextArea)
        return draft_from_buffer(editor.text)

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
