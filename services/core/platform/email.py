"""Portable invite email notification interface and SMTP adapter."""
from __future__ import annotations

import logging
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote

log = logging.getLogger(__name__)


class EmailNotifier(Protocol):
    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        """Send an onboarding invite email. Returns True if delivered, False otherwise."""
        ...


class NoopEmailNotifier:
    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        return False


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    sender: str


class SmtpEmailNotifier:
    """Standard STARTTLS/SSL SMTP sender (works with Gmail SMTP, Brevo, Resend, or enterprise)."""

    def __init__(self, config: SmtpConfig) -> None:
        self._config = config

    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        msg = EmailMessage()
        msg["Subject"] = f"You are invited to FieldSure ({role})"
        msg["From"] = self._config.sender
        msg["To"] = to_email
        msg.set_content(
            f"Hi {name},\n\n"
            f"Your Ops administrator has provisioned a FieldSure {role} account for {to_email}.\n\n"
            f"Sign in with your Google account here:\n{login_url}\n"
        )
        try:
            with smtplib.SMTP(self._config.host, self._config.port, timeout=10) as client:
                client.ehlo()
                client.starttls()
                client.ehlo()
                if self._config.username:
                    client.login(self._config.username, self._config.password)
                client.send_message(msg)
            return True
        except Exception:
            log.warning("Failed to send invite email to %s", to_email, exc_info=True)
            return False


def make_email_notifier() -> EmailNotifier:
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        return NoopEmailNotifier()
    port = int(os.environ.get("SMTP_PORT", "587"))
    username = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "").replace(" ", "").strip()
    sender = os.environ.get("SMTP_FROM", username or "noreply@fieldsure.local").strip()
    return SmtpEmailNotifier(
        SmtpConfig(
            host=host,
            port=port,
            username=username,
            password=password,
            sender=sender,
        )
    )


def build_invite_login_url(email: str) -> str:
    base = os.environ.get("APP_PUBLIC_URL", "http://localhost:5173").rstrip("/")
    return f"{base}/login?email={quote(email)}"
