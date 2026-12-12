"""ViperMutt's Textual UI."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime
from typing import ClassVar, Protocol

from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
)

from ..models import Account, MessageSummary, ParsedMessage
from .screens import ComposeScreen, ConfirmScreen

HELP_TEXT = """\
ViperMutt - a vim-flavoured terminal mail client

Moving around
  j / k           down / up
  g / G           first / last message
  Ctrl-d / Ctrl-u half page down / up
  Ctrl-f / Ctrl-b page down / up
  Ctrl-e / Ctrl-y scroll one line down / up
  Ctrl-w h        focus folders
  Ctrl-w j        focus reader
  Ctrl-w k/l/i    focus message list (inbox)
  Ctrl-w w        cycle panes
  Tab / Shift-Tab cycle panes
  Esc             return to the message list
  :               focus the command line

Reading mail
  o or Enter      open the selected message
  c               compose a new message
  r               refresh folders and messages
  d               delete (y or Enter confirms)
  q               quit

Searching all mail
  /text           search subject, headers and bodies in every folder
  :grep text      same thing (also :search text)
  n / N           next / previous search result

Compose buffer
  Esc             leave insert mode (press Esc again to cancel)
  i / a / I / A   insert here / after / line start / line end
  o / O           open a new line below / above
  h j k l         move left / down / up / right
  w / b / e       word forward / backward / end
  0 / ^ / $       line start / first text / line end
  gg / G          top / bottom
  x / X           delete character right / left
  dd / dw         delete line / word
  D / C           delete to line end / and insert
  s               delete character and insert
  yy / p / P      yank line / paste below / above
  u / Ctrl-r      undo / redo
  ~               toggle case
  Ctrl-S          send
  Ctrl-G          cancel

Commands
  :compose                 new message
  :folder <name>           switch folder
  :folders                 list folders and unread counts
  :grep <text>             search all folders
  :open <n>                open the nth message
  :delete                  delete the selected message
  :move <folder>           move the selected message
  :mark-read               mark the selected message read
  :mark-unread             mark the selected message unread
  :refresh                 reload folders and messages
  :connect                 reconnect to the mail server
  :account                 show account information
  :help                    show this help
  :quit                    exit

Demo
  Run `vipermutt demo` to explore the UI with sample mail, no account needed.
"""


class MailReader(Protocol):
    """The IMAP surface the UI needs (real and demo clients implement it)."""

    def login(self) -> object: ...
    def list_mailboxes(self) -> list[str]: ...
    def status(self, mailbox: str) -> tuple[int, int]: ...
    def list_messages(self, mailbox: str = "INBOX", limit: int = 100) -> list[MessageSummary]: ...
    def search(
        self,
        query: str,
        mailboxes: list[str] | None = None,
        limit_per_folder: int = 100,
    ) -> list[MessageSummary]: ...
    def fetch_message(self, mailbox: str, uid: str, mark_seen: bool = True) -> ParsedMessage: ...
    def mark_read(self, mailbox: str, uid: str, read: bool = True) -> None: ...
    def delete(self, mailbox: str, uid: str) -> None: ...
    def move(self, mailbox: str, uid: str, destination: str) -> None: ...
    def close(self) -> None: ...


class MailSender(Protocol):
    """The SMTP surface the UI needs."""

    def send(self, draft) -> None: ...


def _date_label(value: datetime | None) -> str:
    if value is None:
        return ""
    try:
        local = value.astimezone()
    except (OverflowError, OSError, ValueError):
        local = value
    now = datetime.now(local.tzinfo) if local.tzinfo else datetime.now()
    if local.date() == now.date():
        return local.strftime("%H:%M")
    if local.year == now.year:
        return local.strftime("%b %d")
    return local.strftime("%Y-%m-%d")


def _full_date(value: datetime | None) -> str:
    if value is None:
        return "unknown date"
    try:
        local = value.astimezone()
    except (OverflowError, OSError, ValueError):
        local = value
    return local.strftime("%a, %d %b %Y at %H:%M")


def _date_sort_key(value: datetime | None) -> float:
    """A comparison-safe key for messages that may have no date."""
    if value is None:
        return float("-inf")
    try:
        return value.timestamp()
    except (OverflowError, OSError, ValueError):
        return float("-inf")


class ViperMuttApp(App[None]):
    """The main mail screen."""

    TITLE = "ViperMutt"
    SUB_TITLE = "terminal mail"

    CSS = """
    Screen {
        background: $background;
    }
    #status {
        height: 1;
        background: $accent;
        color: $text;
        padding: 0 1;
    }
    #workspace {
        height: 1fr;
    }
    #sidebar {
        width: 24;
        border-right: solid $panel;
        padding: 0 1;
    }
    #sidebar-title {
        height: 1;
        color: $text-muted;
        text-style: bold;
        margin-bottom: 1;
    }
    #folders {
        height: 1fr;
        background: transparent;
    }
    #folders:focus {
        background: $boost;
    }
    #content {
        width: 1fr;
    }
    #messages {
        height: 45%;
        border: round $panel;
    }
    #messages:focus {
        border: round $accent;
    }
    #reader {
        height: 1fr;
        border: round $panel;
        padding: 0 1;
    }
    #reader:focus {
        border: round $accent;
    }
    #reader-content {
        width: 1fr;
    }
    #command {
        height: 3;
        border: round $accent;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q", "quit", "Quit"),
        Binding("c", "compose", "Compose"),
        Binding("r", "refresh", "Refresh"),
        Binding("d", "delete", "Delete"),
        Binding("o", "open_selected", "Open"),
        Binding("/", "search", "Search"),
        Binding("n", "search_next", "Next match", show=False),
        Binding("N", "search_previous", "Previous match", show=False),
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("g", "cursor_top", "Top", show=False),
        Binding("G", "cursor_bottom", "Bottom", show=False),
        Binding("ctrl+d", "page_down", "Page down", show=False),
        Binding("ctrl+u", "page_up", "Page up", show=False),
        Binding("ctrl+f", "page_down", "Page down", show=False),
        Binding("ctrl+b", "page_up", "Page up", show=False),
        Binding("ctrl+e", "line_down", "Line down", show=False),
        Binding("ctrl+y", "line_up", "Line up", show=False),
        Binding("ctrl+w", "window_prefix", "Panes", show=True),
        Binding("tab", "focus_next_pane", "Next pane", show=False),
        Binding("shift+tab", "focus_previous_pane", "Previous pane", show=False),
        Binding(":", "command", "Command"),
        Binding("colon", "command", "Command", show=False),
        Binding("escape", "focus_messages", "Messages", show=False),
    ]

    def __init__(
        self,
        account: Account,
        reader: MailReader | None = None,
        sender: MailSender | None = None,
    ) -> None:
        super().__init__()
        self.account = account
        self.reader = reader
        self.sender = sender
        self.folders: list[str] = []
        self.folder_status: dict[str, tuple[int, int]] = {}
        self.messages: list[MessageSummary] = []
        self.current_folder = "INBOX"
        self.current_message: ParsedMessage | None = None
        self.view = "folder"
        self.search_query = ""
        self._window_pending = False
        self._search_prompt = False
        self._request_id = 0
        self._panes = ("folders", "messages", "reader")

    # ------------------------------------------------------------------
    # layout

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("", id="status")
        with Horizontal(id="workspace"):
            with Vertical(id="sidebar"):
                yield Label("FOLDERS", id="sidebar-title")
                yield ListView(id="folders")
            with Vertical(id="content"):
                yield DataTable(
                    id="messages",
                    cursor_type="row",
                    zebra_stripes=True,
                )
                with VerticalScroll(id="reader"):
                    yield Static("", id="reader-content")
        yield Input(placeholder=":command  (try :help)", id="command")
        yield Footer()

    async def on_mount(self) -> None:
        self.sub_title = self.account.email
        self._set_status(f"{self.account.email}  │  connecting…")
        self._show_text(HELP_TEXT)
        await self._bootstrap()

    # ------------------------------------------------------------------
    # connection and loading

    async def _bootstrap(self) -> None:
        if self.reader is None:
            self._set_status("No mail reader configured.")
            return

        try:
            await asyncio.to_thread(self.reader.login)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self._set_status("Not connected")
            self.notify(str(exc), title="Connection failed", severity="error", timeout=10)
            self._show_text(
                "Could not connect to the mail server.\n\n"
                f"{exc}\n\n"
                "Check your .env settings, then run :connect to try again."
            )
            return

        await self._refresh_folders()
        await self._load_folder(self.current_folder)

    def _fetch_folders(self) -> tuple[list[str], dict[str, tuple[int, int]]]:
        assert self.reader is not None
        folders = self.reader.list_mailboxes()
        statuses: dict[str, tuple[int, int]] = {}
        for folder in folders:
            try:
                statuses[folder] = self.reader.status(folder)
            except Exception:  # noqa: BLE001 - one bad folder should not break the rest
                statuses[folder] = (0, 0)
        return folders, statuses

    async def _refresh_folders(self) -> None:
        if self.reader is None:
            return
        try:
            folders, statuses = await asyncio.to_thread(self._fetch_folders)
        except Exception as exc:  # noqa: BLE001
            self.notify(str(exc), title="Could not load folders", severity="error")
            return

        self.folders = folders
        self.folder_status = statuses
        await self._populate_folders()

    async def _populate_folders(self) -> None:
        list_view = self.query_one("#folders", ListView)
        current = self.current_folder
        items = []
        for folder in self.folders:
            _, unread = self.folder_status.get(folder, (0, 0))
            name = self._display_folder(folder)
            label = f"{name}  ({unread})" if unread else name
            items.append(ListItem(Label(label, markup=False)))

        await list_view.clear()
        await list_view.extend(items)

        if self.folders:
            try:
                list_view.index = self.folders.index(current)
            except ValueError:
                list_view.index = 0

    async def _load_folder(self, folder: str) -> None:
        if self.reader is None:
            return
        self._request_id += 1
        request_id = self._request_id
        self.current_folder = folder
        self.view = "folder"
        self._set_status(f"{self.account.email}  │  loading {self._display_folder(folder)}…")

        try:
            summaries = await asyncio.to_thread(self.reader.list_messages, folder, 200)
        except Exception as exc:  # noqa: BLE001
            if request_id == self._request_id:
                self._set_status(
                    f"{self.account.email}  │  {self._display_folder(folder)}"
                )
                self.notify(str(exc), title="Could not load folder", severity="error")
            return

        # A fast second folder switch can finish before the first one; only the
        # newest request is allowed to replace the table.
        if request_id != self._request_id:
            return

        self.messages = summaries
        self.current_message = None
        self._populate_messages()
        self._show_text(
            f"{self._display_folder(folder)}\n\n"
            f"{len(summaries)} message{'s' if len(summaries) != 1 else ''}. "
            "Use j/k to move and o or Enter to open."
        )
        self._update_status()

        try:
            list_view = self.query_one("#folders", ListView)
            list_view.index = self.folders.index(folder)
        except ValueError:
            pass

        self.query_one("#messages", DataTable).focus()

    def _populate_messages(self) -> None:
        table = self.query_one("#messages", DataTable)
        previous_row = table.cursor_row if table.row_count else 0
        table.clear(columns=True)
        table.add_column("", key="unread", width=2)
        table.add_column("Date", key="date", width=10)
        table.add_column("From", key="from", width=22)
        table.add_column("Subject", key="subject")
        if self.view == "search":
            table.add_column("Folder", key="folder", width=14)

        for message in self.messages:
            marker = Text("●", style="bold cyan") if message.unread else Text(" ")
            date = Text(_date_label(message.date), style="dim")
            sender = Text(message.sender, style="bold" if message.unread else "")
            subject = Text(message.subject, style="bold" if message.unread else "")
            row = [marker, date, sender, subject]
            if self.view == "search":
                folder = message.mailbox or self.current_folder
                row.append(Text(self._display_folder(folder), style="dim"))
            table.add_row(*row, key=self._row_key(message))

        if self.messages:
            table.move_cursor(row=min(previous_row, len(self.messages) - 1))

    def _row_key(self, message: MessageSummary) -> str:
        """A row key that is unique across search results from many folders."""
        return f"{message.mailbox or self.current_folder}\0{message.uid}"

    # ------------------------------------------------------------------
    # rendering helpers

    def _set_status(self, message: str) -> None:
        self.query_one("#status", Static).update(Text(message))

    def _show_text(self, value: str) -> None:
        self.query_one("#reader-content", Static).update(Text(value))

    def _show_message(self, message: ParsedMessage) -> None:
        text = Text()
        text.append(message.subject or "(no subject)", style="bold underline")
        text.append("\n\n")

        sender = message.sender
        if message.sender_email and message.sender_email != message.sender:
            sender = f"{message.sender} <{message.sender_email}>"
        text.append("From: ", style="bold")
        text.append(sender + "\n")
        if message.recipients:
            text.append("To: ", style="bold")
            text.append(", ".join(message.recipients) + "\n")
        if message.cc:
            text.append("Cc: ", style="bold")
            text.append(", ".join(message.cc) + "\n")
        text.append("Date: ", style="bold")
        text.append(_full_date(message.date) + "\n")
        if message.attachments:
            text.append("Attachments: ", style="bold")
            text.append(", ".join(message.attachments) + "\n")

        text.append("\n" + "─" * 40 + "\n\n", style="dim")
        text.append(message.text or "(This message has no text body.)")
        self.query_one("#reader-content", Static).update(text)
        self.query_one("#reader", VerticalScroll).scroll_home(animate=False)

    def _display_folder(self, folder: str) -> str:
        name = folder
        if name.startswith("[") and "]/" in name:
            name = name.split("]/", 1)[1]
        known = {
            "INBOX": "Inbox",
            "SENT": "Sent",
            "SENT MAIL": "Sent",
            "DRAFTS": "Drafts",
            "TRASH": "Trash",
            "ARCHIVE": "Archive",
            "ALL MAIL": "All Mail",
            "SPAM": "Spam",
            "JUNK": "Junk",
        }
        return known.get(name.upper(), name) or folder

    def _resolve_folder(self, value: str) -> str | None:
        needle = value.strip().lower()
        if not needle:
            return None
        for folder in self.folders:
            if folder.lower() == needle or self._display_folder(folder).lower() == needle:
                return folder
        for folder in self.folders:
            if needle in folder.lower() or needle in self._display_folder(folder).lower():
                return folder
        return None

    def _selected_summary(self) -> MessageSummary | None:
        table = self.query_one("#messages", DataTable)
        if not self.messages or not table.row_count:
            return None
        row = table.cursor_row
        if 0 <= row < len(self.messages):
            return self.messages[row]
        return None

    # ------------------------------------------------------------------
    # actions

    def _message_mailbox(self, message: MessageSummary) -> str:
        """The folder a summary came from (search results span folders)."""
        return message.mailbox or self.current_folder

    def _focused_pane(self) -> str:
        node = self.focused
        while node is not None:
            node_id = getattr(node, "id", None)
            if node_id in self._panes:
                return node_id
            node = getattr(node, "parent", None)
        return "messages"

    def _focus_pane(self, pane: str) -> None:
        self.query_one(f"#{pane}").focus()
        self._update_status()

    def action_focus_folders(self) -> None:
        self._focus_pane("folders")

    def action_focus_messages(self) -> None:
        self._focus_pane("messages")

    def action_focus_reader(self) -> None:
        self._focus_pane("reader")

    def _cycle_pane(self, delta: int) -> None:
        pane = self._focused_pane()
        index = (self._panes.index(pane) + delta) % len(self._panes)
        self._focus_pane(self._panes[index])

    def action_focus_next_pane(self) -> None:
        self._cycle_pane(1)

    def action_focus_previous_pane(self) -> None:
        self._cycle_pane(-1)

    def action_window_prefix(self) -> None:
        self._window_pending = True
        self._set_status(
            "Ctrl-W: h folders  ·  j reader  ·  k/l/i messages  ·  w cycle"
        )

    async def on_key(self, event: events.Key) -> None:
        # Ctrl-W is a prefix. Handle the next key before App's binding layer
        # so that ``j``/``k`` mean "pane" rather than "move selection".
        if not self._window_pending:
            return

        event.stop()
        event.prevent_default()
        self._window_pending = False
        key = event.key
        if key == "h":
            self._focus_pane("folders")
        elif key == "j":
            self._focus_pane("reader")
        elif key in {"k", "l", "i"}:
            self._focus_pane("messages")
        elif key == "w":
            self._cycle_pane(1)
        elif key == "q":
            self.exit()
            return
        self._update_status()

    def action_command(self) -> None:
        command = self.query_one("#command", Input)
        self._reset_command_prompt()
        command.focus()
        command.cursor_position = len(command.value)

    def action_escape(self) -> None:
        command = self.query_one("#command", Input)
        if self.focused is command:
            command.value = ""
            self._reset_command_prompt()
        self._focus_pane("messages")

    def _reset_command_prompt(self) -> None:
        self._search_prompt = False
        self.query_one("#command", Input).placeholder = ":command  (try :help)"

    def action_search(self) -> None:
        command = self.query_one("#command", Input)
        self._search_prompt = True
        command.placeholder = "Search every folder for text"
        command.value = ""
        command.focus()
        command.cursor_position = 0
        self._set_status("Search all mail: type text, then Enter (Esc cancels)")

    def _move_cursor(self, delta: int) -> None:
        table = self.query_one("#messages", DataTable)
        table.focus()
        if not table.row_count:
            return
        row = min(max(table.cursor_row + delta, 0), table.row_count - 1)
        table.move_cursor(row=row)

    def action_cursor_down(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            self.query_one("#folders", ListView).action_cursor_down()
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_down(animate=False)
        else:
            self._move_cursor(1)

    def action_cursor_up(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            self.query_one("#folders", ListView).action_cursor_up()
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_up(animate=False)
        else:
            self._move_cursor(-1)

    def action_cursor_top(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            folders = self.query_one("#folders", ListView)
            if self.folders:
                folders.index = 0
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_home(animate=False)
        else:
            table = self.query_one("#messages", DataTable)
            table.focus()
            if table.row_count:
                table.move_cursor(row=0)

    def action_cursor_bottom(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            folders = self.query_one("#folders", ListView)
            if self.folders:
                folders.index = len(self.folders) - 1
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_end(animate=False)
        else:
            table = self.query_one("#messages", DataTable)
            table.focus()
            if table.row_count:
                table.move_cursor(row=table.row_count - 1)

    def action_page_down(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            self.query_one("#folders", ListView).action_page_down()
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_page_down(animate=False)
        else:
            table = self.query_one("#messages", DataTable)
            table.focus()
            table.action_page_down()

    def action_page_up(self) -> None:
        pane = self._focused_pane()
        if pane == "folders":
            self.query_one("#folders", ListView).action_page_up()
        elif pane == "reader":
            self.query_one("#reader", VerticalScroll).scroll_page_up(animate=False)
        else:
            table = self.query_one("#messages", DataTable)
            table.focus()
            table.action_page_up()

    def action_line_down(self) -> None:
        self.action_cursor_down()

    def action_line_up(self) -> None:
        self.action_cursor_up()

    def action_search_next(self) -> None:
        self._jump_search(1)

    def action_search_previous(self) -> None:
        self._jump_search(-1)

    def _jump_search(self, delta: int) -> None:
        if self.view != "search" or not self.messages:
            self.notify(
                "No active search. Use /text or :grep text.",
                severity="warning",
            )
            return
        table = self.query_one("#messages", DataTable)
        table.focus()
        row = (table.cursor_row + delta) % len(self.messages)
        table.move_cursor(row=row)
        self._update_status()

    def action_open_selected(self) -> None:
        if self._focused_pane() == "folders":
            folders = self.query_one("#folders", ListView)
            if self.folders and folders.index is not None:
                self.run_worker(
                    self._load_folder(self.folders[folders.index]),
                    group="folder",
                    exclusive=True,
                )
            return

        message = self._selected_summary()
        if message is None:
            self.notify("No message selected.", severity="warning")
            return
        self.run_worker(
            self._open_message(message.uid, self._message_mailbox(message)),
            group="mail",
            exclusive=True,
        )

    def action_compose(self) -> None:
        self.push_screen(
            ComposeScreen(self.account, self.send_draft),
            callback=self._compose_finished,
        )

    def action_refresh(self) -> None:
        self.run_worker(self._refresh(), group="folder", exclusive=True)

    def action_delete(self) -> None:
        message = self._selected_summary()
        if message is None:
            self.notify("No message selected.", severity="warning")
            return
        self.push_screen(
            ConfirmScreen(f'Delete "{message.subject}"?', confirm_label="Delete"),
            callback=lambda confirmed: self._delete_confirmed(message, bool(confirmed)),
        )

    # ------------------------------------------------------------------
    # async operations

    async def _refresh(self) -> None:
        await self._refresh_folders()
        await self._load_folder(self.current_folder)

    async def _run_search(self, query: str) -> None:
        query = query.strip()
        if not query:
            self.notify("Search text is empty.", severity="warning")
            return
        if self.reader is None:
            self.notify("No mail reader configured.", severity="error")
            return

        self._request_id += 1
        request_id = self._request_id
        self.search_query = query
        self._set_status(
            f"{self.account.email}  │  searching all mail for {query!r}…"
        )
        try:
            results = await asyncio.to_thread(self.reader.search, query)
        except Exception as exc:  # noqa: BLE001
            if request_id == self._request_id:
                self._update_status()
                self.notify(str(exc), title="Search failed", severity="error")
            return

        if request_id != self._request_id:
            return

        # Different folders can contain the same UID; de-duplicate the exact
        # copies that servers sometimes expose through multiple labels.
        unique: dict[tuple[str, str], MessageSummary] = {}
        for summary in results:
            unique[(self._message_mailbox(summary), summary.uid)] = summary
        matches = sorted(
            unique.values(),
            key=lambda item: _date_sort_key(item.date),
            reverse=True,
        )

        self.view = "search"
        self.current_message = None
        self.messages = matches
        self._populate_messages()

        if matches:
            self.query_one("#messages", DataTable).focus()
            self._show_text(
                f"{len(matches)} match{'es' if len(matches) != 1 else ''} "
                f"for {query!r}\n\n"
                "Use j/k, Ctrl-d/Ctrl-u or n/N to move through the results, "
                "then o or Enter to open one."
            )
        else:
            self._show_text(
                f"No messages matched {query!r}.\n\n"
                "Search covers subjects, senders, headers and message bodies."
            )
        self._update_status()

    async def _open_message(self, uid: str, mailbox: str | None = None) -> None:
        if self.reader is None:
            return
        mailbox = mailbox or self.current_folder
        self._set_status(
            f"{self.account.email}  │  {self._display_folder(mailbox)}"
            "  │  opening message…"
        )
        try:
            message = await asyncio.to_thread(
                self.reader.fetch_message,
                mailbox,
                uid,
                True,
            )
        except Exception as exc:  # noqa: BLE001
            self._update_status()
            self.notify(str(exc), title="Could not open message", severity="error")
            return

        self.current_message = message
        self._show_message(message)
        await self._mark_seen_locally(uid, mailbox)
        self._focus_pane("reader")

    def _adjust_folder_status(
        self,
        folder: str,
        *,
        message_delta: int = 0,
        unread_delta: int = 0,
    ) -> None:
        messages, unread = self.folder_status.get(folder, (0, 0))
        self.folder_status[folder] = (
            max(0, messages + message_delta),
            max(0, unread + unread_delta),
        )

    def _update_status(self) -> None:
        """Show the current folder's message and unread counts."""
        if self.view == "search":
            count = len(self.messages)
            match_word = "match" if count == 1 else "matches"
            self._set_status(
                f"{self.account.email}  │  search {self.search_query!r}"
                f"  │  {count} {match_word} across all folders"
                f"  │  [{self._focused_pane()}]"
            )
            return

        unread = sum(message.unread for message in self.messages)
        suffix = f"  │  {unread} unread" if unread else ""
        message_word = "message" if len(self.messages) == 1 else "messages"
        self._set_status(
            f"{self.account.email}  │  {self._display_folder(self.current_folder)}"
            f"  │  {len(self.messages)} {message_word}{suffix}"
            f"  │  [{self._focused_pane()}]"
        )

    async def _mark_seen_locally(self, uid: str, mailbox: str) -> None:
        table = self.query_one("#messages", DataTable)
        changed = False
        for index, message in enumerate(self.messages):
            if message.uid == uid and self._message_mailbox(message) == mailbox:
                if not message.unread:
                    break
                self.messages[index] = replace(
                    message,
                    flags=message.flags | {"\\Seen"},
                )
                try:
                    table.update_cell(
                        self._row_key(message),
                        "unread",
                        Text(" "),
                    )
                except Exception:
                    self.log.debug("Could not update unread marker", exc_info=True)
                changed = True
                break

        if changed:
            self._adjust_folder_status(mailbox, unread_delta=-1)
            await self._populate_folders()

        self._update_status()

    def _delete_confirmed(self, message: MessageSummary, confirmed: bool) -> None:
        if not confirmed or self.reader is None:
            return
        self.run_worker(self._delete_message(message), group="mail", exclusive=True)

    async def _delete_message(self, message: MessageSummary) -> None:
        assert self.reader is not None
        mailbox = self._message_mailbox(message)
        try:
            await asyncio.to_thread(
                self.reader.delete,
                mailbox,
                message.uid,
            )
        except Exception as exc:  # noqa: BLE001
            self.notify(str(exc), title="Could not delete message", severity="error")
            return

        self.messages = [
            item
            for item in self.messages
            if not (
                item.uid == message.uid
                and self._message_mailbox(item) == mailbox
            )
        ]
        if self.current_message and self.current_message.uid == message.uid:
            self.current_message = None
        self._populate_messages()
        self._adjust_folder_status(
            mailbox,
            message_delta=-1,
            unread_delta=-1 if message.unread else 0,
        )
        await self._populate_folders()
        self._update_status()
        self._show_text("Message deleted.")
        self.notify("Message deleted.")

    async def _set_read(self, read: bool) -> None:
        message = self._selected_summary()
        if message is None or self.reader is None:
            self.notify("No message selected.", severity="warning")
            return

        mailbox = self._message_mailbox(message)
        try:
            await asyncio.to_thread(
                self.reader.mark_read,
                mailbox,
                message.uid,
                read,
            )
        except Exception as exc:  # noqa: BLE001
            self.notify(str(exc), title="Could not update message", severity="error")
            return

        for index, item in enumerate(self.messages):
            if item.uid != message.uid or self._message_mailbox(item) != mailbox:
                continue
            flags = set(item.flags)
            if read:
                flags.add("\\Seen")
            else:
                flags.discard("\\Seen")
            self.messages[index] = replace(item, flags=frozenset(flags))
            table = self.query_one("#messages", DataTable)
            marker = Text(" ") if read else Text("●", style="bold cyan")
            try:
                table.update_cell(self._row_key(item), "unread", marker)
            except Exception:
                self.log.debug("Could not update unread marker", exc_info=True)
            break

        if read and message.unread:
            self._adjust_folder_status(mailbox, unread_delta=-1)
        elif not read and not message.unread:
            self._adjust_folder_status(mailbox, unread_delta=1)
        await self._populate_folders()
        self._update_status()
        self.notify("Marked read." if read else "Marked unread.")

    async def _move_selected(self, destination: str) -> None:
        message = self._selected_summary()
        if message is None or self.reader is None:
            self.notify("No message selected.", severity="warning")
            return
        mailbox = self._message_mailbox(message)
        if destination == mailbox:
            self.notify("Message is already in that folder.", severity="warning")
            return

        try:
            await asyncio.to_thread(
                self.reader.move,
                mailbox,
                message.uid,
                destination,
            )
        except Exception as exc:  # noqa: BLE001
            self.notify(str(exc), title="Could not move message", severity="error")
            return

        self.messages = [
            item
            for item in self.messages
            if not (
                item.uid == message.uid
                and self._message_mailbox(item) == mailbox
            )
        ]
        if self.current_message and self.current_message.uid == message.uid:
            self.current_message = None
        self._populate_messages()
        self._adjust_folder_status(
            mailbox,
            message_delta=-1,
            unread_delta=-1 if message.unread else 0,
        )
        self._adjust_folder_status(
            destination,
            message_delta=1,
            unread_delta=1 if message.unread else 0,
        )
        await self._populate_folders()
        self._update_status()
        self._show_text(f"Moved to {self._display_folder(destination)}.")
        self.notify(f"Moved to {self._display_folder(destination)}.")

    def send_draft(self, draft) -> None:
        """Send a draft (called in a worker thread by the compose screen)."""
        if self.sender is None:
            raise RuntimeError("No SMTP client configured.")
        self.sender.send(draft)

    def _compose_finished(self, sent: bool | None) -> None:
        if not sent:
            return
        self.notify("Message sent.")
        self.run_worker(self._after_send(), group="folder", exclusive=True)

    async def _after_send(self) -> None:
        sent_folder = next(
            (
                folder
                for folder in self.folders
                if self._display_folder(folder).lower() == "sent"
            ),
            None,
        )
        if sent_folder is not None and self.reader is not None:
            try:
                self.folder_status[sent_folder] = await asyncio.to_thread(
                    self.reader.status,
                    sent_folder,
                )
            except Exception:
                self.log.debug("Could not refresh the Sent folder", exc_info=True)

        await self._populate_folders()
        if sent_folder is not None and self.current_folder == sent_folder:
            await self._load_folder(sent_folder)

    # ------------------------------------------------------------------
    # events and commands

    @on(Input.Submitted, "#command")
    async def _command_submitted(self, event: Input.Submitted) -> None:
        command = event.value.strip()
        search_prompt = self._search_prompt
        event.input.value = ""
        self._reset_command_prompt()
        self.query_one("#messages", DataTable).focus()
        if search_prompt:
            if command:
                await self._run_search(command)
            return
        if command:
            await self._run_command(command)

    @on(DataTable.RowSelected)
    def _row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        message = self._selected_summary()
        if message is None:
            return
        self.run_worker(
            self._open_message(message.uid, self._message_mailbox(message)),
            group="mail",
            exclusive=True,
        )

    @on(ListView.Selected)
    def _folder_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "folders":
            return
        if 0 <= event.index < len(self.folders):
            event.stop()
            self.run_worker(
                self._load_folder(self.folders[event.index]),
                group="folder",
                exclusive=True,
            )

    async def _run_command(self, raw: str) -> None:
        command = raw.strip()
        if command.startswith(":"):
            command = command[1:].strip()
        if not command:
            return
        if command.startswith("/"):
            await self._run_search(command[1:])
            return

        name, _, argument = command.partition(" ")
        name = name.lower()
        argument = argument.strip()

        if name in {"q", "quit", "exit"}:
            self.exit()
        elif name in {"h", "help", "keys"}:
            self._show_text(HELP_TEXT)
        elif name in {"grep", "search", "find"}:
            if not argument:
                self.notify("Usage: :grep <text>", severity="warning")
                return
            await self._run_search(argument)
        elif name in {"n", "next"}:
            self.action_search_next()
        elif name in {"prev", "previous"}:
            self.action_search_previous()
        elif name in {"c", "compose", "new", "send"}:
            self.action_compose()
        elif name in {"r", "refresh", "reload"}:
            await self._refresh()
        elif name in {"folder", "f"}:
            if not argument:
                self._show_text(self._folder_overview())
                return
            folder = self._resolve_folder(argument)
            if folder is None:
                self.notify(f"No folder matches {argument!r}.", severity="warning")
                self._show_text(self._folder_overview())
                return
            await self._load_folder(folder)
        elif name in {"folders", "ls"}:
            self._show_text(self._folder_overview())
        elif name in {"o", "open", "read"}:
            if argument:
                try:
                    index = int(argument) - 1
                except ValueError:
                    self.notify("Usage: :open <number>", severity="warning")
                    return
                if not 0 <= index < len(self.messages):
                    self.notify("No message with that number.", severity="warning")
                    return
                selected = self.messages[index]
                self.query_one("#messages", DataTable).move_cursor(row=index)
                await self._open_message(
                    selected.uid,
                    self._message_mailbox(selected),
                )
            else:
                self.action_open_selected()
        elif name in {"d", "delete"}:
            self.action_delete()
        elif name in {"mark-read", "seen"}:
            await self._set_read(True)
        elif name in {"mark-unread", "unread"}:
            await self._set_read(False)
        elif name in {"move", "mv"}:
            if not argument:
                self.notify("Usage: :move <folder>", severity="warning")
                return
            destination = self._resolve_folder(argument)
            if destination is None:
                self.notify(f"No folder matches {argument!r}.", severity="warning")
                return
            await self._move_selected(destination)
        elif name in {"connect", "login"}:
            await self._bootstrap()
        elif name in {"account", "whoami"}:
            self._show_text(
                f"Account\n\nEmail: {self.account.email}\n"
                f"Display name: {self.account.display_name or '(none)'}\n"
                f"SMTP: {self.account.smtp_host}:{self.account.smtp_port} "
                f"({self.account.smtp_security})\n"
                f"IMAP: {self.account.imap_host}:{self.account.imap_port} "
                f"({self.account.imap_security})"
            )
        elif name in {"version"}:
            from .. import __version__

            self._show_text(f"ViperMutt {__version__}")
        else:
            self.notify(f"Unknown command: {name}. Try :help.", severity="warning")

    def _folder_overview(self) -> str:
        lines = ["Folders", ""]
        for folder in self.folders:
            messages, unread = self.folder_status.get(folder, (0, 0))
            message_word = "message" if messages == 1 else "messages"
            suffix = f", {unread} unread" if unread else ""
            lines.append(
                f"  {self._display_folder(folder):<20} {messages} {message_word}{suffix}"
            )
        if not self.folders:
            lines.append("  (no folders loaded yet)")
        return "\n".join(lines)
