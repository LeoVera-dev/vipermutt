"""Opt-in tests that talk to a real mail server.

Enable with::

    VMP_RUN_INTEGRATION=1 VMP_TEST_EMAIL=you@example.com pytest -m integration
"""

from __future__ import annotations

import os

import pytest

from vipermutt.backend import SmtpClient
from vipermutt.config import load_account
from vipermutt.models import Draft

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("VMP_RUN_INTEGRATION") != "1",
        reason="set VMP_RUN_INTEGRATION=1 to send a real test email",
    ),
]


def test_login_and_send_email() -> None:
    receiver = os.getenv("VMP_TEST_EMAIL")
    assert receiver, "Missing VMP_TEST_EMAIL"

    account = load_account()
    draft = Draft(
        to=[receiver],
        subject="ViperMutt integration test",
        body="If you can read this, the SMTP backend works. meow meow meow",
    )

    with SmtpClient(account) as smtp:
        smtp.send(draft)
