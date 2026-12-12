"""SMTP backend: log in and send :class:`~vipermutt.models.Draft` objects."""

from __future__ import annotations

import smtplib
import ssl
from types import TracebackType
from typing import Self

from ..models import Account, Draft


class SmtpError(RuntimeError):
    """Raised when an SMTP operation fails."""


class SmtpClient:
    """A tiny wrapper around :mod:`smtplib`.

    The client connects and authenticates lazily. It can be used as a context
    manager::

        with SmtpClient(account) as smtp:
            smtp.send(draft)
    """

    def __init__(self, account: Account, timeout: float = 30.0) -> None:
        self.account = account
        self.timeout = timeout
        self.connection: smtplib.SMTP | None = None
        self._authenticated = False

    @property
    def connected(self) -> bool:
        return self.connection is not None

    def connect(self) -> smtplib.SMTP:
        """Open the SMTP connection (without authenticating)."""
        if self.connection is not None:
            return self.connection

        context = ssl.create_default_context()
        try:
            if self.account.smtp_security == "ssl":
                self.connection = smtplib.SMTP_SSL(
                    self.account.smtp_host,
                    self.account.smtp_port,
                    timeout=self.timeout,
                    context=context,
                )
            else:
                connection = smtplib.SMTP(
                    self.account.smtp_host,
                    self.account.smtp_port,
                    timeout=self.timeout,
                )
                if self.account.smtp_security == "starttls":
                    connection.starttls(context=context)
                self.connection = connection
        except (OSError, smtplib.SMTPException) as exc:
            raise SmtpError(
                f"Could not connect to {self.account.smtp_host}:"
                f"{self.account.smtp_port}: {exc}"
            ) from exc

        return self.connection

    def login(self) -> smtplib.SMTP:
        """Connect if needed and authenticate."""
        connection = self.connect()
        if self._authenticated:
            return connection

        try:
            connection.login(self.account.email, self.account.password)
        except (smtplib.SMTPException, OSError) as exc:
            self.close()
            raise SmtpError(f"SMTP login failed: {exc}") from exc
        self._authenticated = True
        return connection

    def send(self, draft: Draft) -> None:
        """Validate and send *draft*. Connects and logs in if necessary."""
        errors = draft.validate()
        if errors:
            raise ValueError(" ".join(errors))

        recipients = draft.all_recipients()
        message = draft.to_message(self.account)
        # The Bcc header is only used to build the envelope.
        if "Bcc" in message:
            del message["Bcc"]

        connection = self.login()
        try:
            connection.send_message(
                message,
                from_addr=self.account.email,
                to_addrs=recipients,
            )
        except (smtplib.SMTPException, OSError) as exc:
            raise SmtpError(f"Could not send message: {exc}") from exc

    def close(self) -> None:
        """Close the connection, ignoring errors."""
        if self.connection is None:
            return
        try:
            self.connection.quit()
        except (smtplib.SMTPException, OSError):
            pass
        finally:
            self.connection = None
            self._authenticated = False

    def __enter__(self) -> Self:
        self.login()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
