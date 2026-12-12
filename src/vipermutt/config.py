"""Load account configuration from the environment or a ``.env`` file."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import load_dotenv

from .models import Account, is_valid_address

SECURITY_CHOICES = {"ssl", "starttls", "plain"}

# Sensible defaults for the most common providers. Anything else can be
# configured with the VMP_* variables.
PROVIDER_DEFAULTS: dict[str, dict[str, object]] = {
    "gmail.com": {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "smtp_security": "ssl",
        "imap_host": "imap.gmail.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
    "googlemail.com": {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "smtp_security": "ssl",
        "imap_host": "imap.gmail.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
    "outlook.com": {
        "smtp_host": "smtp-mail.outlook.com",
        "smtp_port": 587,
        "smtp_security": "starttls",
        "imap_host": "outlook.office365.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
    "hotmail.com": {
        "smtp_host": "smtp-mail.outlook.com",
        "smtp_port": 587,
        "smtp_security": "starttls",
        "imap_host": "outlook.office365.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
    "yahoo.com": {
        "smtp_host": "smtp.mail.yahoo.com",
        "smtp_port": 465,
        "smtp_security": "ssl",
        "imap_host": "imap.mail.yahoo.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
    "icloud.com": {
        "smtp_host": "smtp.mail.me.com",
        "smtp_port": 587,
        "smtp_security": "starttls",
        "imap_host": "imap.mail.me.com",
        "imap_port": 993,
        "imap_security": "ssl",
    },
}

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
DEFAULT_IMAP_HOST = "imap.gmail.com"
DEFAULT_IMAP_PORT = 993


class ConfigError(RuntimeError):
    """Raised when account configuration is missing or invalid."""


def _env(
    environ: Mapping[str, str],
    name: str,
    default: str | None = None,
) -> str | None:
    value = environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _port(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = _env(environ, name)
    if raw is None:
        return default
    try:
        port = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from exc
    if not 1 <= port <= 65535:
        raise ConfigError(f"{name} must be between 1 and 65535, got {port}.")
    return port


def _security(environ: Mapping[str, str], name: str, default: str) -> str:
    value = (_env(environ, name) or default).lower()
    if value not in SECURITY_CHOICES:
        choices = ", ".join(sorted(SECURITY_CHOICES))
        raise ConfigError(f"{name} must be one of: {choices}.")
    return value


def load_account(
    env_file: str | Path | None = ".env",
    environ: Mapping[str, str] | None = None,
) -> Account:
    """Build an :class:`Account` from environment variables.

    Required variables are ``VMP_EMAIL`` and ``VMP_PASSWORD``. Host and port
    settings fall back to known provider defaults (Gmail by default) and can
    be overridden with ``VMP_SMTP_HOST``, ``VMP_SMTP_PORT``,
    ``VMP_SMTP_SECURITY``, ``VMP_IMAP_HOST``, ``VMP_IMAP_PORT`` and
    ``VMP_IMAP_SECURITY``.

    When *environ* is passed it is used as-is and no ``.env`` file is read,
    which keeps this function easy to test.
    """
    if environ is None:
        if env_file is not None:
            path = Path(env_file)
            if path.is_file():
                load_dotenv(path, override=False)
        env = os.environ
    else:
        env = environ

    email = _env(env, "VMP_EMAIL") or ""
    password = env.get("VMP_PASSWORD") or ""
    missing = [
        name
        for name, value in (("VMP_EMAIL", email), ("VMP_PASSWORD", password))
        if not value
    ]
    if missing:
        raise ConfigError(
            "Missing " + " and ".join(missing) + ". "
            "Copy .env.example to .env and fill it in."
        )

    if not is_valid_address(email):
        raise ConfigError(f"VMP_EMAIL is not a valid address: {email!r}.")

    domain = email.rsplit("@", 1)[-1].lower()
    defaults = PROVIDER_DEFAULTS.get(domain, {})
    default_smtp_host = str(defaults.get("smtp_host", DEFAULT_SMTP_HOST))
    default_smtp_port = int(defaults.get("smtp_port", DEFAULT_SMTP_PORT))
    default_smtp_security = str(defaults.get("smtp_security", "ssl"))
    default_imap_host = str(defaults.get("imap_host", DEFAULT_IMAP_HOST))
    default_imap_port = int(defaults.get("imap_port", DEFAULT_IMAP_PORT))
    default_imap_security = str(defaults.get("imap_security", "ssl"))

    display_name = _env(env, "VMP_DISPLAY_NAME") or _env(env, "VMP_NAME") or ""

    return Account(
        email=email,
        password=password,
        display_name=display_name,
        smtp_host=_env(env, "VMP_SMTP_HOST", default_smtp_host) or default_smtp_host,
        smtp_port=_port(env, "VMP_SMTP_PORT", default_smtp_port),
        smtp_security=_security(env, "VMP_SMTP_SECURITY", default_smtp_security),
        imap_host=_env(env, "VMP_IMAP_HOST", default_imap_host) or default_imap_host,
        imap_port=_port(env, "VMP_IMAP_PORT", default_imap_port),
        imap_security=_security(env, "VMP_IMAP_SECURITY", default_imap_security),
    )
