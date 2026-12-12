import asyncio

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

            # j / k move the cursor.
            await pilot.press("j")
            await pilot.pause()
            assert table.cursor_row == 1
            await pilot.press("k")
            await pilot.pause()
            assert table.cursor_row == 0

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

            app.screen.query_one("#compose-to", Input).value = "ada@example.com"
            app.screen.query_one("#compose-subject", Input).value = "Test from the UI"
            app.screen.query_one("#compose-body", TextArea).text = "Hello from a test."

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
            app.screen.query_one("#compose-subject", Input).value = "No recipient"
            await app.screen._send_message()
            await pilot.pause()

            assert isinstance(app.screen, ComposeScreen)
            assert sender.sent == []
            error = str(app.screen.query_one("#compose-error", Static).content)
            assert "at least one recipient" in error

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

            await pilot.click("#confirm-yes")
            await wait_for(pilot, lambda: len(app.messages) == 5)
            assert len(store.folders["INBOX"]) == 5
            assert not isinstance(app.screen, ConfirmScreen)
            status = str(app.query_one("#status", Static).content)
            assert "5 messages" in status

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
