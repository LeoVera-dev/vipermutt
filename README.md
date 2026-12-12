# ViperMutt

A small, vim-flavoured terminal mail client. Read your inbox over IMAP, compose
and send over SMTP, and never leave the keyboard.

```
┌ ViperMutt ─────────────────────────────── you@example.com ─┐
│ FOLDERS        │  ●  Feb 18   Ada Lovelace   Notes on ...  │
│ Inbox      (3) │     Feb 17   GitHub         Security ...  │
│ Drafts         │     Feb 16   Maya Chen      Re: weekend ...│
│ Sent           │                                           │
│ Archive        │  Notes on the analytical engine           │
│ Trash          │  From: Ada Lovelace <ada@example.com>     │
│                │  Date: Tue, 17 Feb 2026 at 09:41          │
│                │  ─────────────────────────────────────    │
│                │  I have attached the notes we discussed.  │
│                │                                           │
│ :command  (try :help)                                     │
└ q Quit   c Compose   r Refresh   d Delete   o Open   : Cmd┘
```

## Features

- **Vim-style keys** - `j`/`k`, `g`/`G`, `:` commands, and a quiet, focused UI.
- **Real IMAP folders** - browse INBOX, Sent, Drafts, Trash, labels, and more.
- **Read and send** - multipart messages, attachments, Cc, and Bcc.
- **HTML fallback** - HTML-only mail is converted to readable text.
- **Provider defaults** - Gmail, Outlook/Hotmail, Yahoo, and iCloud are detected
  from your address; anything else can be configured by hand.
- **TLS everywhere** - implicit TLS or STARTTLS for both IMAP and SMTP.
- **Demo mode** - try the whole UI with in-memory sample mail, no account needed.
- **No network in tests** - the test suite uses fakes; live mail is opt-in.

## Install

ViperMutt needs Python 3.11 or newer. The quickest route is
[uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/LeoVera-dev/vipermutt.git
cd vipermutt
uv sync
```

Or with plain pip:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Try it without an account

```bash
vipermutt demo
```

Demo mode loads a handful of sample messages into memory. Compose and send
work too - sent mail appears in the Sent folder - but nothing touches the
network.

## Configure an account

Copy the example file and fill it in:

```bash
cp .env.example .env
$EDITOR .env
```

| Variable | Required | Description |
| --- | --- | --- |
| `VMP_EMAIL` | yes | Your full email address. |
| `VMP_PASSWORD` | yes | Your password or app password. |
| `VMP_DISPLAY_NAME` | no | Name used in the `From` header. |
| `VMP_SMTP_HOST` | no | SMTP server (guessed from the domain). |
| `VMP_SMTP_PORT` | no | Default: `465` (SSL), or `587` for STARTTLS. |
| `VMP_SMTP_SECURITY` | no | `ssl`, `starttls`, or `plain`. Default: `ssl`. |
| `VMP_IMAP_HOST` | no | IMAP server (guessed from the domain). |
| `VMP_IMAP_PORT` | no | Default: `993`. |
| `VMP_IMAP_SECURITY` | no | `ssl`, `starttls`, or `plain`. Default: `ssl`. |

Any other domain falls back to Gmail's servers; set the host variables
explicitly if that is not right for your provider.

`VMP_PASSWORD` is never written to logs or shown in the UI.

### Gmail

Gmail will not accept your normal account password over IMAP/SMTP. Create an
**App Password** at <https://myaccount.google.com/apppasswords> and use that.
Two-factor authentication must be enabled on the account first. If you use a
school or work Google account, the administrator may have disabled app
passwords or IMAP entirely.

### Other providers

The defaults cover the common cases, but check your provider's help pages if
login fails. For a self-hosted server, set both the IMAP and SMTP hosts, ports,
and security modes explicitly.

## Usage

```bash
vipermutt          # open the mail UI (same as `vipermutt run`)
vipermutt demo     # open the UI with sample mail
vipermutt check    # connect to IMAP and SMTP, then print a summary
vipermutt send -t ada@example.com -s "Hello" -b "Hi there"
```

The default command is `run`, so `vipermutt` and `vipermutt run` are the same.

### Keys

| Key | Action |
| --- | --- |
| `j` / `k` | Move down / up |
| `g` / `G` | First / last message |
| `o` or `Enter` | Open the selected message |
| `c` | Compose |
| `r` | Refresh folders and messages |
| `d` | Delete (with confirmation) |
| `:` | Focus the command line |
| `Esc` | Return to the message list |
| `q` | Quit |

### Commands

| Command | Action |
| --- | --- |
| `:compose` | Compose a new message |
| `:folder <name>` | Switch folder (partial names work) |
| `:folders` | List folders and unread counts |
| `:open <n>` | Open the nth message |
| `:delete` | Delete the selected message |
| `:move <folder>` | Move the selected message |
| `:mark-read` | Mark the selected message read |
| `:mark-unread` | Mark the selected message unread |
| `:refresh` | Reload the current folder |
| `:connect` | Reconnect to the mail server |
| `:account` | Show account and server details |
| `:help` | Show help in the reader pane |
| `:quit` | Exit |

### Send from the shell

```bash
vipermutt send \
  --to "Ada Lovelace <ada@example.com>" \
  --cc bob@example.com \
  --subject "Notes" \
  --body-file notes.txt \
  --attach notes.txt
```

Recipients can be repeated or given as comma-separated lists. Both `-t/--to`
and one of `-b/--body` or `-f/--body-file` are required.

## Development

```bash
uv sync
uv run ruff check src tests
uv run pytest
```

The tests replace `smtplib` and `imaplib` with fakes, so they never connect to
a mail server. To run the one live integration test (it sends a real email):

```bash
VMP_RUN_INTEGRATION=1 VMP_TEST_EMAIL=you@example.com uv run pytest -m integration
```

### Layout

```
src/vipermutt/
  cli.py               argparse entry point: run, demo, check, send
  config.py            .env loading and provider defaults
  models.py            Account, Draft, MessageSummary, ParsedMessage
  backend/
    imap_client.py     IMAP: folders, summaries, bodies, flags, move/delete
    smtp_client.py     SMTP: TLS connection, login, send
    parsing.py         RFC 822 / MIME header and body parsing
    demo.py            in-memory clients used by `vipermutt demo`
  ui/
    app.py             main Textual screen and commands
    screens.py         compose and confirmation dialogs
tests/                 unit tests and a Textual UI smoke test
```

## Limitations

- Single account, no OAuth (app passwords only).
- HTML mail is converted to text rather than rendered.
- No threading or search yet.
- Deleting uses IMAP `\Deleted` + `EXPUNGE` immediately.

## License

MIT - see [LICENSE](LICENSE).
