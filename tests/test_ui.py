import asyncio
import threading

from textual.widgets import DataTable, Input, Static, TextArea

from vipermutt.backend.demo import (
    DemoImapClient,
    DemoSmtpClient,
    DemoStore,
    demo_account,
)
from vipermutt.ui import ViperMuttApp
from vipermutt.ui.screens import ComposeScreen, ConfirmScreen


async def wait_for(pilot, predicate, timeout: float = 5.0) -> None:
    elapsed = 0.0
    while not predicate():
        await pilot.pause(0.05)
        elapsed += 0.05
        if elapsed > timeout:
            raise AssertionError("Timed out waiting for the UI.")
    await pilot.pause(0.05)


def _app() -> tuple[ViperMuttApp, DemoStore, DemoSmtpClient]:
    account = demo_account()
    store = DemoStore()
    sender = DemoSmtpClient(account, store)
    app = ViperMuttApp(
        account=account,
        reader=DemoImapClient(store),
        sender=sender,
    )
    return app, store, sender


def test_demo_ui_loads_and_opens_mail() -> None:
    app, _store, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            assert app.current_folder == "INBOX"
            assert len(app.messages) == 6
            assert app.folders == ["INBOX", "Drafts", "Sent", "Archive", "Trash"]

            table = app.query_one("#messages", DataTable)
            assert table.row_count == 6
            assert app.messages[0].unread

            await pilot.press("o")
            await wait_for(pilot, lambda: app.current_message is not None)

            assert app.current_message is not None
            assert app.current_message.subject == "Welcome to ViperMutt"
            assert not app.messages[0].unread
            assert app.query_one("#reader-content", Static).content is not None
            assert getattr(app.focused, "id", None) == "reader"

            # j / k move the cursor once the message list has focus.
            await pilot.press("ctrl+w")
            await pilot.press("k")
            await pilot.pause()
            await pilot.press("j")
            await pilot.pause()
            assert table.cursor_row == 1
            await pilot.press("k")
            await pilot.pause()
            assert table.cursor_row == 0

    asyncio.run(scenario())


def test_search_across_folders_and_next_previous() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("/")
            for character in "weekend":
                await pilot.press(character)
            await pilot.press("enter")
            await wait_for(pilot, lambda: app.view == "search")

            assert app.search_query == "weekend"
            assert len(app.messages) == 2
            assert {message.mailbox for message in app.messages} == {"INBOX", "Sent"}
            status = str(app.query_one("#status", Static).content)
            assert "2 matches across all folders" in status

            table = app.query_one("#messages", DataTable)
            await pilot.press("n")
            await pilot.pause()
            assert table.cursor_row == 1
            await pilot.press("n")
            await pilot.pause()
            assert table.cursor_row == 0
            await pilot.press("N")
            await pilot.pause()
            assert table.cursor_row == 1

            # Search results remember their folder, even when it is not the
            # folder that was open when the search ran.
            message = app.messages[table.cursor_row]
            await pilot.press("o")
            await wait_for(pilot, lambda: app.current_message is not None)
            assert app.current_message.subject == message.subject

    asyncio.run(scenario())


def test_ctrl_w_pane_switching_and_pager_motions() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("ctrl+w")
            await pilot.press("h")
            await pilot.pause()
            assert getattr(app.focused, "id", None) == "folders"

            await pilot.press("j")
            await pilot.pause()
            folders = app.query_one("#folders")
            assert folders.index == 1

            await pilot.press("ctrl+w")
            await pilot.press("k")
            await pilot.pause()
            assert getattr(app.focused, "id", None) == "messages"

            await pilot.press("tab")
            await pilot.pause()
            assert getattr(app.focused, "id", None) == "reader"
            await pilot.press("shift+tab")
            await pilot.pause()
            assert getattr(app.focused, "id", None) == "messages"

            # Opening a message focuses the reader so j/k scroll it.
            await pilot.press("o")
            await wait_for(pilot, lambda: app.current_message is not None)
            reader = app.query_one("#reader")
            assert getattr(app.focused, "id", None) == "reader"
            assert reader.max_scroll_y > 0
            await pilot.press("j")
            await pilot.pause()
            assert reader.scroll_y > 0
            await pilot.press("ctrl+b")
            await pilot.pause()
            assert reader.scroll_y == 0
            await pilot.press("ctrl+f")
            await pilot.pause()
            assert reader.scroll_y > 0

    asyncio.run(scenario())


def test_command_help_and_folder_switch() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await app._run_command(":help")
            help_text = str(app.query_one("#reader-content", Static).content)
            assert "vim-flavoured terminal mail client" in help_text

            await app._run_command(":folder Sent")
            await wait_for(pilot, lambda: app.current_folder == "Sent")
            assert len(app.messages) == 2
            assert app.messages[0].subject == "Re: weekend plans"

            await app._run_command(":folders")
            folders_text = str(app.query_one("#reader-content", Static).content)
            assert "Inbox" in folders_text
            assert "6 messages" in folders_text

            await app._run_command(":bogus")
            await pilot.pause()
            assert app.current_folder == "Sent"

    asyncio.run(scenario())


def test_compose_sends_and_adds_to_sent() -> None:
    app, store, sender = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("c")
            await pilot.pause()
            assert isinstance(app.screen, ComposeScreen)

            buffer = app.screen.query_one("#compose-buffer", TextArea)
            buffer.text = (
                "To: ada@example.com\n"
                "Subject: Test from the UI\n"
                "\n"
                "Hello from a test."
            )

            await app.screen._send_message()
            await wait_for(pilot, lambda: bool(sender.sent))
            await wait_for(
                pilot,
                lambda: store.folders["Sent"][0].summary.subject == "Test from the UI",
            )

            assert not isinstance(app.screen, ComposeScreen)
            sent = sender.sent[0]
            assert sent["To"] == "ada@example.com"
            assert "Hello from a test." in sent.get_content()

    asyncio.run(scenario())


def test_compose_validates_recipients() -> None:
    app, _, sender = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("c")
            await pilot.pause()
            buffer = app.screen.query_one("#compose-buffer", TextArea)
            buffer.text = "Subject: No recipient\n\nBody"
            await app.screen._send_message()
            await pilot.pause()

            assert isinstance(app.screen, ComposeScreen)
            assert sender.sent == []
            error = str(app.screen.query_one("#compose-error", Static).content)
            assert "at least one recipient" in error

    asyncio.run(scenario())


def test_compose_normal_mode_and_cancel() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("c")
            await pilot.pause()
            buffer = app.screen.query_one("#compose-buffer", TextArea)
            buffer.text = "alpha beta\ngamma delta\n"
            buffer.move_cursor((0, 0))

            await pilot.press("escape")
            await pilot.pause()
            assert not buffer.insert_mode

            await pilot.press("w")
            await pilot.pause()
            assert buffer.cursor_location == (0, 5)
            await pilot.press("$")
            await pilot.pause()
            assert buffer.cursor_location == (0, 10)

            await pilot.press("d")
            await pilot.press("d")
            await pilot.pause()
            assert buffer.text == "gamma delta\n"
            await pilot.press("u")
            await pilot.pause()
            assert buffer.text == "alpha beta\ngamma delta\n"

            await pilot.press("ctrl+g")
            await pilot.pause()
            assert not isinstance(app.screen, ComposeScreen)

    asyncio.run(scenario())


def test_compose_ignores_word_delete_shortcuts() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("c")
            await pilot.pause()
            buffer = app.screen.query_one("#compose-buffer", TextArea)

            # These TextArea shortcuts delete a word or line at a time and are
            # easily hit by accident in a mail buffer. Only explicit normal-mode
            # commands (dd, dw, D) should make big deletions.
            for key in (
                "ctrl+w",
                "ctrl+u",
                "ctrl+k",
                "ctrl+backspace",
                "alt+backspace",
                "ctrl+x",
            ):
                buffer.text = "hello world"
                buffer.move_cursor((0, 11))
                await pilot.press(key)
                await pilot.pause()
                assert buffer.text == "hello world", key

            # Ordinary typing and deleting still work one character at a time.
            await pilot.press("backspace")
            await pilot.pause()
            assert buffer.text == "hello worl"
            buffer.move_cursor((0, 0))
            await pilot.press("delete")
            await pilot.pause()
            assert buffer.text == "ello worl"

    asyncio.run(scenario())


def test_delete_asks_for_confirmation() -> None:
    app, store, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))
            assert len(app.messages) == 6

            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)

            # Confirmation is fully keyboard driven: Enter accepts the
            # focused Yes button, and y also works.
            await pilot.press("enter")
            await wait_for(pilot, lambda: len(app.messages) == 5)
            assert len(store.folders["INBOX"]) == 5
            assert not isinstance(app.screen, ConfirmScreen)
            status = str(app.query_one("#status", Static).content)
            assert "5 messages" in status

    asyncio.run(scenario())


def test_delete_confirmation_cancel_is_keyboard_only() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            assert getattr(app.focused, "id", None) == "confirm-yes"

            await pilot.press("n")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmScreen)
            assert len(app.messages) == 6

            # y confirms too, with no mouse involved.
            await pilot.press("d")
            await pilot.pause()
            await pilot.press("y")
            await wait_for(pilot, lambda: len(app.messages) == 5)

    asyncio.run(scenario())


def test_every_folder_opens_with_the_keyboard() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))
            folders = app.query_one("#folders")

            for target in list(app.folders):
                await pilot.press("ctrl+w")
                await pilot.press("h")
                await pilot.pause()
                index = app.folders.index(target)
                while folders.index != index:
                    key = "j" if folders.index < index else "k"
                    await pilot.press(key)
                    await pilot.pause()
                await pilot.press("enter")
                await wait_for(
                    pilot,
                    lambda target=target: app.current_folder == target
                    and app.view == "folder",
                )
                assert folders.index == index
                assert app.query_one("#messages", DataTable).row_count == len(
                    app.messages
                )

    asyncio.run(scenario())


def test_slow_folder_load_cannot_overwrite_a_newer_selection() -> None:
    account = demo_account()
    store = DemoStore()
    started = threading.Event()
    release = threading.Event()

    class SlowReader(DemoImapClient):
        def list_messages(self, mailbox="INBOX", limit=100):
            if mailbox == "Archive":
                started.set()
                release.wait(timeout=10)
            return super().list_messages(mailbox, limit)

    app = ViperMuttApp(account, SlowReader(store), DemoSmtpClient(account, store))

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            slow = asyncio.create_task(app._load_folder("Archive"))
            try:
                assert await asyncio.to_thread(started.wait, 5)
                await app._load_folder("Trash")
                assert app.current_folder == "Trash"
                trash_subjects = [message.subject for message in app.messages]

                release.set()
                await slow
                await pilot.pause()

                # The slow Archive load finished last, but must not replace the
                # folder the user actually chose.
                assert app.current_folder == "Trash"
                assert app.view == "folder"
                assert [message.subject for message in app.messages] == trash_subjects
            finally:
                release.set()

    asyncio.run(scenario())


def test_mark_unread_and_move_commands() -> None:
    app, store, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            # Read the first message, then mark it unread again.
            await app._run_command(":open 1")
            await wait_for(pilot, lambda: app.current_message is not None)
            assert not app.messages[0].unread

            await app._run_command(":mark-unread")
            await wait_for(pilot, lambda: app.messages[0].unread)

            # Move the first message to Archive.
            subject = app.messages[0].subject
            await app._run_command(":move Archive")
            await wait_for(pilot, lambda: len(app.messages) == 5)
            assert any(
                item.summary.subject == subject
                for item in store.folders["Archive"]
            )
            status = str(app.query_one("#status", Static).content)
            assert "5 messages" in status

    asyncio.run(scenario())


def test_colon_opens_the_command_line() -> None:
    app, _, _ = _app()

    async def scenario() -> None:
        async with app.run_test(size=(120, 40)) as pilot:
            await wait_for(pilot, lambda: bool(app.messages))

            await pilot.press(":")
            await pilot.pause()
            command = app.query_one("#command", Input)
            assert app.focused is command

            for key in "help":
                await pilot.press(key)
            await pilot.press("enter")
            await pilot.pause()

            help_text = str(app.query_one("#reader-content", Static).content)
            assert "vim-flavoured terminal mail client" in help_text
            assert command.value == ""

    asyncio.run(scenario())


def test_render_helpers() -> None:
    from datetime import datetime, timedelta

    from vipermutt.ui.app import _date_label, _full_date

    now = datetime.now().astimezone()
    assert len(_date_label(now)) == 5
    assert _date_label(now - timedelta(days=1)).count(" ") >= 1
    assert _date_label(None) == ""
    assert _date_label(datetime(2020, 1, 2, 3, 4).replace(tzinfo=now.tzinfo)) == "2020-01-02"
    assert _full_date(None) == "unknown date"
