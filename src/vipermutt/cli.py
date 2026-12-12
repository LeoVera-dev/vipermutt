"""Command line entry point for ViperMutt."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .backend import ImapClient, ImapError, SmtpClient, SmtpError
from .config import ConfigError, load_account
from .models import Draft


def _common_parser() -> argparse.ArgumentParser:
    # ``SUPPRESS`` keeps a subcommand from overwriting a --env-file given
    # before the subcommand.
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--env-file",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="read account settings from PATH (default: .env)",
    )
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(
        prog="vipermutt",
        description="A small, vim-flavoured terminal mail client.",
        parents=[common],
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    run = subparsers.add_parser(
        "run",
        parents=[common],
        help="launch the mail UI (the default command)",
    )
    run.add_argument(
        "--demo",
        action="store_true",
        help="use in-memory sample mail instead of a real account",
    )

    subparsers.add_parser(
        "demo",
        parents=[common],
        help="launch the UI with in-memory sample mail",
    )

    subparsers.add_parser(
        "check",
        parents=[common],
        help="verify your settings by connecting to IMAP and SMTP",
    )

    send = subparsers.add_parser(
        "send",
        parents=[common],
        help="send a single message without opening the UI",
    )
    send.add_argument(
        "-t",
        "--to",
        action="append",
        required=True,
        metavar="ADDRESS",
        help="recipient (repeat, or use a comma separated list)",
    )
    send.add_argument("--cc", action="append", default=[], metavar="ADDRESS")
    send.add_argument("--bcc", action="append", default=[], metavar="ADDRESS")
    send.add_argument("-s", "--subject", default="", help="message subject")
    body = send.add_mutually_exclusive_group(required=True)
    body.add_argument("-b", "--body", help="message body")
    body.add_argument(
        "-f",
        "--body-file",
        type=Path,
        metavar="PATH",
        help="read the message body from PATH",
    )
    send.add_argument(
        "-a",
        "--attach",
        action="append",
        type=Path,
        default=[],
        metavar="PATH",
        help="attach a file (repeatable)",
    )
    return parser


def _env_file(args: argparse.Namespace) -> str:
    return getattr(args, "env_file", ".env")


def _run(args: argparse.Namespace) -> int:
    if getattr(args, "demo", False):
        return _run_demo()

    from .ui import ViperMuttApp

    account = load_account(_env_file(args))
    app = ViperMuttApp(
        account=account,
        reader=ImapClient(account),
        sender=SmtpClient(account),
    )
    app.run()
    return 0


def _run_demo() -> int:
    from .backend.demo import DemoImapClient, DemoSmtpClient, DemoStore, demo_account
    from .ui import ViperMuttApp

    account = demo_account()
    store = DemoStore()
    app = ViperMuttApp(
        account=account,
        reader=DemoImapClient(store),
        sender=DemoSmtpClient(account, store),
    )
    app.run()
    return 0


def _check(args: argparse.Namespace) -> int:
    account = load_account(_env_file(args))
    print(f"Account: {account.email}")
    print(
        f"SMTP:    {account.smtp_host}:{account.smtp_port} "
        f"({account.smtp_security})"
    )
    print(
        f"IMAP:    {account.imap_host}:{account.imap_port} "
        f"({account.imap_security})"
    )

    with ImapClient(account) as imap:
        folders = imap.list_mailboxes()
        print(f"IMAP:    connected, {len(folders)} selectable folders")
        inbox = next((folder for folder in folders if folder.upper() == "INBOX"), None)
        if inbox:
            messages, unread = imap.status(inbox)
            print(f"INBOX:   {messages} messages, {unread} unread")

    with SmtpClient(account):
        print("SMTP:    connected and authenticated")

    print("Everything looks good.")
    return 0


def _send(args: argparse.Namespace) -> int:
    if args.body is not None:
        body = args.body
    else:
        body = args.body_file.read_text(encoding="utf-8")

    draft = Draft(
        to=args.to,
        cc=args.cc,
        bcc=args.bcc,
        subject=args.subject,
        body=body,
        attachments=list(args.attach),
    )
    errors = draft.validate()
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 2

    account = load_account(_env_file(args))
    with SmtpClient(account) as smtp:
        smtp.send(draft)

    print(f"Sent to {', '.join(draft.all_recipients())}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "run"

    handlers = {
        "run": _run,
        "demo": lambda _args: _run_demo(),
        "check": _check,
        "send": _send,
    }

    try:
        return handlers[command](args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ImapError, SmtpError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
