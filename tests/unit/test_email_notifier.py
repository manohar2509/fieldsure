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

        def starttls(self, *, context):
            pass

        def login(self, user, password):
            assert user == "ops.owner@example.com"
            assert password == "app-pw"

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    notifier = SmtpEmailNotifier(
        SmtpConfig(
            host="smtp.gmail.com",
            port=587,
            username="ops.owner@example.com",
            password="app-pw",
            sender="ops.owner@example.com",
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


class FakeSmtp:
    failure = None
    refused = {}
    tls = False
    ssl = False

    def __init__(self, host, port, timeout=10, context=None):
        self.__class__.ssl = context is not None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def ehlo(self):
        pass

    def starttls(self, *, context):
        assert context.check_hostname
        self.__class__.tls = True

    def login(self, user, password):
        if self.failure == "auth":
            raise smtplib.SMTPAuthenticationError(535, b"sensitive password")

    def send_message(self, msg):
        if self.failure == "timeout":
            raise TimeoutError("sensitive message")
        if self.failure == "reject":
            raise smtplib.SMTPRecipientsRefused({"private@example.com": "sensitive reply"})
        return self.refused


def _status(monkeypatch, *, failure=None, refused=None, port=587):
    from services.core.domain.vocab import InviteEmailStatus
    monkeypatch.setattr(FakeSmtp, "failure", failure)
    monkeypatch.setattr(FakeSmtp, "refused", refused or {})
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    sender = SmtpEmailNotifier(SmtpConfig("smtp.example.com", port, "user", "password", "a@b.com"))
    result = sender.send_invite_status(to_email="b@c.com", name="Ravi", role="technician",
                                      login_url="https://app.example.com/login")
    assert isinstance(result, InviteEmailStatus)
    return result.value


def test_transport_outcomes_and_sanitized_logs(monkeypatch, caplog):
    assert _status(monkeypatch) == "accepted"
    assert FakeSmtp.tls
    assert _status(monkeypatch, port=465) == "accepted"
    assert FakeSmtp.ssl
    assert _status(monkeypatch, failure="auth") == "failed"
    assert _status(monkeypatch, failure="reject") == "failed"
    assert _status(monkeypatch, refused={"b@c.com": (550, "no")}) == "failed"
    assert _status(monkeypatch, failure="timeout") == "unknown"
    assert "sensitive" not in caplog.text
    assert "private@example.com" not in caplog.text


def test_timeout_before_message_send_is_failed(monkeypatch):
    def timeout(*args, **kwargs):
        raise TimeoutError("connect timeout")
    monkeypatch.setattr(smtplib, "SMTP", timeout)
    sender = SmtpEmailNotifier(SmtpConfig("smtp.example.com", 587, "u", "p", "a@b.com"))
    assert sender.send_invite_status(to_email="b@c.com", name="Ravi", role="technician",
                                      login_url="https://app.example.com/login") == "failed"


def test_smtp_configuration_fails_closed(monkeypatch):
    from services.core.platform.email import InvalidEmailNotifier
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.com")
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p with spaces")
    monkeypatch.setenv("SMTP_FROM", "sender@example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    assert isinstance(make_email_notifier(), SmtpEmailNotifier)
    assert make_email_notifier()._config.password == "p with spaces"
    for key, value in [("SMTP_PORT", "25"), ("SMTP_PORT", "abc"), ("SMTP_PASSWORD", ""),
                       ("SMTP_USER", ""), ("SMTP_FROM", ""), ("APP_PUBLIC_URL", "")]:
        with monkeypatch.context() as context:
            context.setenv(key, value)
            assert isinstance(make_email_notifier(), InvalidEmailNotifier)


def test_public_invite_url_validation(monkeypatch):
    import pytest
    for base in ["https://app.example.com", "http://localhost:5173"]:
        monkeypatch.setenv("APP_PUBLIC_URL", base)
        assert build_invite_login_url("a+b@example.com") == base + "/login?email=a%2Bb%40example.com"
    for base in ["http://app.example.com", "https://u:p@app.example.com", "javascript:alert(1)",
                 "https://app.example.com/path", "https://app.example.com?x=1"]:
        monkeypatch.setenv("APP_PUBLIC_URL", base)
        with pytest.raises(ValueError):
            build_invite_login_url("a@example.com")
    monkeypatch.setenv("K_SERVICE", "core-staging")
    monkeypatch.delenv("APP_PUBLIC_URL")
    with pytest.raises(ValueError):
        build_invite_login_url("a@example.com")


def test_quit_failure_does_not_erase_known_smtp_outcome(monkeypatch):
    def broken_quit(self, *args):
        raise OSError("connection closed on quit")
    monkeypatch.setattr(FakeSmtp, "__exit__", broken_quit)
    assert _status(monkeypatch) == "accepted"
    assert _status(monkeypatch, refused={"b@c.com": (550, "no")}) == "failed"


def test_tls_failure_and_message_header_injection_fail_closed(monkeypatch):
    def broken_tls(self, **kwargs):
        import ssl
        raise ssl.SSLCertVerificationError("private server info")
    monkeypatch.setattr(FakeSmtp, "starttls", broken_tls)
    assert _status(monkeypatch) == "failed"
    sender = SmtpEmailNotifier(SmtpConfig("smtp.example.com", 587, "u", "p", "a@b.com"))
    assert sender.send_invite_status(to_email="b@c.com\nBcc: other@example.com", name="Ravi",
                                    role="technician", login_url="https://app.example.com") == "failed"
