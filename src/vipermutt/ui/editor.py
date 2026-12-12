"""A small vim-flavoured text buffer used by the compose screen."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from textual import events
from textual.binding import Binding
from textual.widgets import TextArea

from ..models import Draft, split_addresses

COMPOSE_TEMPLATE = "To: \nCc: \nBcc: \nSubject: \nAttachments: \n\n"
MAX_HEADER_LINES = 100

# TextArea has several convenient word/line deletion shortcuts. In a mail
# buffer they are too easy to hit by accident, so larger edits go through the
# explicit normal-mode commands (dd, dw, D, ...) instead.
_GUARDED_DELETE_KEYS = {
    "ctrl+backspace",
    "alt+backspace",
    "ctrl+w",
    "ctrl+k",
    "ctrl+shift+k",
    "ctrl+x",
    "alt+delete",
}
_GUARDED_INSERT_KEYS = _GUARDED_DELETE_KEYS | {"ctrl+u"}

_HEADER_ALIASES = {
    "to": "to",
    "cc": "cc",
    "bcc": "bcc",
    "subject": "subject",
    "attach": "attachments",
    "attachment": "attachments",
    "attachments": "attachments",
}


def parse_compose_buffer(value: str) -> tuple[dict[str, str], str]:
    """Parse the compose buffer into header values and a message body.

    The first block of ``Name: value`` lines becomes headers. A blank line
    separates the headers from the body; a line that is not a recognised header
    starts the body too, so the buffer never silently loses text.
    """
    lines = value.splitlines()
    headers: dict[str, str] = {}
    body_start = len(lines)

    for index, line in enumerate(lines[:MAX_HEADER_LINES]):
        if not line.strip():
            body_start = index + 1
            break
        name, separator, raw_value = line.partition(":")
        header = _HEADER_ALIASES.get(name.strip().lower())
        if not separator or header is None:
            body_start = index
            break
        current = headers.get(header, "")
        joiner = ", " if header in {"to", "cc", "bcc"} else " "
        headers[header] = (
            f"{current}{joiner}{raw_value.strip()}" if current else raw_value.strip()
        )
    else:
        body_start = len(lines)

    body = "\n".join(lines[body_start:]).strip("\n")
    return headers, body


def draft_from_buffer(value: str) -> Draft:
    """Turn the compose buffer into a :class:`~vipermutt.models.Draft`."""
    headers, body = parse_compose_buffer(value)
    attachments = [
        Path(part.strip())
        for part in headers.get("attachments", "").split(",")
        if part.strip()
    ]
    return Draft(
        to=split_addresses(headers.get("to", "")),
        cc=split_addresses(headers.get("cc", "")),
        bcc=split_addresses(headers.get("bcc", "")),
        subject=headers.get("subject", ""),
        body=body,
        attachments=attachments,
    )


class VimTextArea(TextArea):
    """A TextArea with a lightweight normal/insert mode and vim motions.

    It is deliberately small: enough motions to edit mail without reaching for
    the mouse, not a full vim implementation.
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("ctrl+d", "delete_right_or_page_down", show=False),
        Binding("ctrl+u", "delete_to_start_or_page_up", show=False),
        Binding("ctrl+f", "cursor_page_down", show=False),
        Binding("ctrl+b", "cursor_page_up", show=False),
        Binding("ctrl+r", "redo", show=False),
        Binding("delete", "delete_right", show=False),
        *[
            binding
            for binding in TextArea.BINDINGS
            if binding.key not in {"delete,ctrl+d", "ctrl+u,super+backspace"}
        ],
    ]

    def __init__(
        self,
        text: str = "",
        *,
        on_mode_change: Callable[[bool], None] | None = None,
        on_escape: Callable[[], None] | None = None,
        **kwargs,
    ) -> None:
        kwargs.setdefault("tab_behavior", "indent")
        super().__init__(text, **kwargs)
        self.insert_mode = True
        self._pending = ""
        self._register = ""
        self._on_mode_change = on_mode_change
        self._on_escape = on_escape

    @property
    def mode_label(self) -> str:
        return "INSERT" if self.insert_mode else "NORMAL"

    def _set_insert_mode(self, insert: bool) -> None:
        self.insert_mode = insert
        self._pending = ""
        if self._on_mode_change is not None:
            self._on_mode_change(insert)

    async def _on_key(self, event: events.Key) -> None:
        if self.read_only:
            await super()._on_key(event)
            return

        if self.insert_mode:
            if event.key in _GUARDED_INSERT_KEYS:
                event.stop()
                event.prevent_default()
                return
            if event.key == "escape":
                event.stop()
                event.prevent_default()
                self._set_insert_mode(False)
                self.move_cursor_relative(columns=-1)
                return
            await super()._on_key(event)
            return

        # Normal mode.
        if event.key in _GUARDED_DELETE_KEYS:
            event.stop()
            event.prevent_default()
            return
        if event.key == "escape":
            event.stop()
            event.prevent_default()
            if self._on_escape is not None:
                self._on_escape()
            return

        if event.key == "enter":
            event.stop()
            event.prevent_default()
            self.move_cursor(self.get_cursor_down_location())
            return
        if event.key == "backspace":
            event.stop()
            event.prevent_default()
            self.move_cursor(self.get_cursor_left_location())
            return
        if event.key == "delete":
            event.stop()
            event.prevent_default()
            self._delete_right()
            return

        character = event.character
        if character is None or len(character) != 1:
            return

        event.stop()
        event.prevent_default()
        self._handle_normal_key(character)

    def _handle_normal_key(self, key: str) -> None:
        if self._pending:
            prefix = self._pending
            self._pending = ""
            if prefix == "g" and key == "g":
                self.move_cursor((0, 0))
            elif prefix == "d" and key == "d":
                self._delete_line()
            elif prefix == "d" and key == "w":
                self._delete_word()
            elif prefix == "y" and key == "y":
                self._yank_line()
            return

        if key in {"g", "d", "y"}:
            self._pending = key
            return

        if key == "h":
            self.move_cursor(self.get_cursor_left_location())
        elif key == "j":
            self.move_cursor(self.get_cursor_down_location())
        elif key == "k":
            self.move_cursor(self.get_cursor_up_location())
        elif key == "l":
            self.move_cursor(self.get_cursor_right_location())
        elif key == "w":
            self.move_cursor(self.get_cursor_word_right_location())
        elif key == "b":
            self.move_cursor(self.get_cursor_word_left_location())
        elif key == "e":
            self._move_word_end()
        elif key == "0":
            self.move_cursor(self.get_cursor_line_start_location())
        elif key == "^":
            self.move_cursor(self.get_cursor_line_start_location(smart_home=True))
        elif key == "$":
            self.move_cursor(self.get_cursor_line_end_location())
        elif key == "G":
            self.move_cursor((self.document.line_count - 1, 0))
        elif key == "i":
            self._set_insert_mode(True)
        elif key == "a":
            self.move_cursor(self.get_cursor_right_location())
            self._set_insert_mode(True)
        elif key == "I":
            self.move_cursor(self.get_cursor_line_start_location(smart_home=True))
            self._set_insert_mode(True)
        elif key == "A":
            self.move_cursor(self.get_cursor_line_end_location())
            self._set_insert_mode(True)
        elif key == "o":
            self._open_line(below=True)
        elif key == "O":
            self._open_line(below=False)
        elif key == "x":
            self._delete_right()
        elif key == "X":
            self._delete_left()
        elif key == "s":
            self._delete_right()
            self._set_insert_mode(True)
        elif key == "D":
            self.delete(self.cursor_location, self.get_cursor_line_end_location())
        elif key == "C":
            self.delete(self.cursor_location, self.get_cursor_line_end_location())
            self._set_insert_mode(True)
        elif key == "u":
            self.action_undo()
        elif key == "p":
            self._paste_register(above=False)
        elif key == "P":
            self._paste_register(above=True)
        elif key == "~":
            self._toggle_case()

    def _delete_right(self) -> None:
        start = self.cursor_location
        end = self.get_cursor_right_location()
        if start != end:
            self.delete(start, end)

    def _delete_left(self) -> None:
        start = self.get_cursor_left_location()
        end = self.cursor_location
        if start != end:
            self.delete(start, end)

    def _delete_line(self) -> None:
        row, _ = self.cursor_location
        start = (row, 0)
        if row < self.document.line_count - 1:
            end = (row + 1, 0)
        else:
            end = (row, len(self.document[row]))
        self.delete(start, end)
        self.move_cursor((min(row, self.document.line_count - 1), 0))

    def _delete_word(self) -> None:
        start = self.cursor_location
        end = self.get_cursor_word_right_location()
        if start == end:
            end = self.get_cursor_right_location()
        if start != end:
            self.delete(start, end)

    def _move_word_end(self) -> None:
        location = self.get_cursor_word_right_location()
        if location == self.cursor_location:
            return
        row, column = location
        line = self.document[row]
        while column < len(line) and (line[column].isalnum() or line[column] == "_"):
            column += 1
        self.move_cursor((row, column))

    def _open_line(self, *, below: bool) -> None:
        row, _ = self.cursor_location
        if below:
            location = (row, len(self.document[row]))
            self.insert("\n", location)
            self.move_cursor((row + 1, 0))
        else:
            self.insert("\n", (row, 0))
            self.move_cursor((row, 0))
        self._set_insert_mode(True)

    def _yank_line(self) -> None:
        row, _ = self.cursor_location
        self._register = self.document[row]

    def _paste_register(self, *, above: bool) -> None:
        if not self._register:
            return
        row, _ = self.cursor_location
        if above:
            self.insert(self._register + "\n", (row, 0))
            self.move_cursor((row, 0))
            return
        if row < self.document.line_count - 1:
            self.insert(self._register + "\n", (row + 1, 0))
            self.move_cursor((row + 1, 0))
        else:
            location = (row, len(self.document[row]))
            self.insert("\n" + self._register, location)
            self.move_cursor((row + 1, 0))

    def _toggle_case(self) -> None:
        row, column = self.cursor_location
        line = self.document[row]
        if column >= len(line):
            return
        replacement = line[column].swapcase()
        self.replace(replacement, (row, column), (row, column + 1))
        self.move_cursor((row, column + 1))

    def action_delete_right_or_page_down(self) -> None:
        if self.insert_mode:
            self.action_delete_right()
        else:
            self.action_cursor_page_down()

    def action_delete_to_start_or_page_up(self) -> None:
        if self.insert_mode:
            self.action_delete_to_start_of_line()
        else:
            self.action_cursor_page_up()
