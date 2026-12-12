import os

import pytest

from vipermutt.config import ConfigError, load_account


def test_gmail_defaults() -> None:
    account = load_account(
        environ={"VMP_EMAIL": "me@gmail.com", "VMP_PASSWORD": "app-password"}
    )

    assert account.email == "me@gmail.com"
    assert account.password == "app-password"
    assert account.display_name == ""
    assert account.smtp_host == "smtp.gmail.com"
    assert account.smtp_port == 465
    assert account.smtp_security == "ssl"
    assert account.imap_host == "imap.gmail.com"
    assert account.imap_port == 993
    assert account.imap_security == "ssl"


def test_provider_defaults_and_overrides() -> None:
    account = load_account(
        environ={
            "VMP_EMAIL": "me@outlook.com",
            "VMP_PASSWORD": "secret",
            "VMP_DISPLAY_NAME": "Ada Lovelace",
            "VMP_SMTP_PORT": "2525",
            "VMP_IMAP_HOST": "mail.example.com",
        }
    )

    assert account.display_name == "Ada Lovelace"
    assert account.smtp_host == "smtp-mail.outlook.com"
    assert account.smtp_port == 2525
    assert account.smtp_security == "starttls"
    assert account.imap_host == "mail.example.com"
    assert account.imap_port == 993


def test_unknown_domain_falls_back_to_gmail_defaults() -> None:
    account = load_account(
        environ={"VMP_EMAIL": "me@school.edu", "VMP_PASSWORD": "secret"}
    )

    assert account.smtp_host == "smtp.gmail.com"
    assert account.imap_host == "imap.gmail.com"


def test_name_falls_back_to_vmp_name() -> None:
    account = load_account(
        environ={
            "VMP_EMAIL": "me@example.com",
            "VMP_PASSWORD": "secret",
            "VMP_NAME": "Old Variable",
        }
    )
    assert account.display_name == "Old Variable"


@pytest.mark.parametrize(
    "environ, message",
    [
        ({}, "VMP_EMAIL"),
        ({"VMP_EMAIL": "me@example.com"}, "VMP_PASSWORD"),
        ({"VMP_EMAIL": "not-an-email", "VMP_PASSWORD": "x"}, "not a valid address"),
        (
            {"VMP_EMAIL": "me@example.com", "VMP_PASSWORD": "x", "VMP_SMTP_PORT": "abc"},
            "VMP_SMTP_PORT",
        ),
        (
            {"VMP_EMAIL": "me@example.com", "VMP_PASSWORD": "x", "VMP_IMAP_PORT": "0"},
            "VMP_IMAP_PORT",
        ),
        (
            {
                "VMP_EMAIL": "me@example.com",
                "VMP_PASSWORD": "x",
                "VMP_SMTP_SECURITY": "carrier-pigeon",
            },
            "VMP_SMTP_SECURITY",
        ),
    ],
)
def test_invalid_configuration(environ: dict[str, str], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_account(environ=environ)


def test_env_file_is_loaded(tmp_path, monkeypatch) -> None:
    keys = [
        "VMP_EMAIL",
        "VMP_PASSWORD",
        "VMP_DISPLAY_NAME",
        "VMP_SMTP_HOST",
        "VMP_SMTP_PORT",
        "VMP_SMTP_SECURITY",
        "VMP_IMAP_HOST",
        "VMP_IMAP_PORT",
        "VMP_IMAP_SECURITY",
    ]
    for key in keys:
        monkeypatch.delenv(key, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "VMP_EMAIL=from-file@example.com\n"
        "VMP_PASSWORD=file-password\n"
        "VMP_DISPLAY_NAME=File User\n",
        encoding="utf-8",
    )

    try:
        account = load_account(env_file=env_file)
        assert account.email == "from-file@example.com"
        assert account.password == "file-password"
        assert account.display_name == "File User"
    finally:
        for key in keys:
            os.environ.pop(key, None)
