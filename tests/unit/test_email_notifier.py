"""Unit tests for the portable SMTP / noop invite email notifier."""
from __future__ import annotations

import smtplib

from services.core.platform.email import (
    NoopEmailNotifier,
    SmtpConfig,
    SmtpEmailNotifier,
    build_invite_login_url,
    make_email_notifier,
)


def test_make_email_notifier_defaults_to_noop(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    notifier = make_email_notifier()
    assert isinstance(notifier, NoopEmailNotifier)
    assert (
        notifier.send_invite(
            to_email="tech@coolserv.in",
            name="Ravi",
            role="technician",
            login_url="http://localhost:5173/login",
        )
        is False
    )


def test_smtp_email_notifier_sends_and_fails_open(monkeypatch):
    sent_messages = []

    class FakeSmtp:
        def __init__(self, host, port, timeout=10):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, password):
            assert user == "chundurimanohar2509@gmail.com"
            assert password == "app-pw"

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    notifier = SmtpEmailNotifier(
        SmtpConfig(
            host="smtp.gmail.com",
            port=587,
            username="chundurimanohar2509@gmail.com",
            password="app-pw",
            sender="chundurimanohar2509@gmail.com",
        )
    )
    ok = notifier.send_invite(
        to_email="tech@coolserv.in",
        name="Ravi",
        role="technician",
        login_url=build_invite_login_url("tech@coolserv.in"),
    )
    assert ok is True
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "tech@coolserv.in"

    def broken_smtp(*args, **kwargs):
        raise OSError("network down")

    monkeypatch.setattr(smtplib, "SMTP", broken_smtp)
    assert (
        notifier.send_invite(
            to_email="tech@coolserv.in",
            name="Ravi",
            role="technician",
            login_url="http://localhost:5173/login",
        )
        is False
    )
