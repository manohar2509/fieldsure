"""Portable invitation email delivery with truthful, sanitized transport outcomes."""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote, urlsplit

from services.core.domain.vocab import InviteEmailStatus

log = logging.getLogger(__name__)


class EmailNotifier(Protocol):
    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        """Return SMTP acceptance, which does not establish inbox delivery."""
        ...


class NoopEmailNotifier:
    status = InviteEmailStatus.DISABLED

    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        return False


class InvalidEmailNotifier(NoopEmailNotifier):
    status = InviteEmailStatus.FAILED


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    sender: str

    def __post_init__(self) -> None:
        if (not self.host or self.port not in {465, 587} or not self.username
                or not self.password or "@" not in self.sender
                or any(c in self.sender for c in "\r\n")):
            raise ValueError("Incomplete or insecure SMTP configuration")


class SmtpEmailNotifier:
    """Authenticated SMTP: verified STARTTLS on 587 or implicit TLS on 465."""

    def __init__(self, config: SmtpConfig) -> None:
        self._config = config

    def send_invite(self, *, to_email: str, name: str, role: str, login_url: str) -> bool:
        return self.send_invite_status(
            to_email=to_email, name=name, role=role, login_url=login_url
        ) == InviteEmailStatus.ACCEPTED

    def send_invite_status(
        self, *, to_email: str, name: str, role: str, login_url: str
    ) -> InviteEmailStatus:
        sending = False
        accepted = False
        completed = False
        try:
            msg = EmailMessage()
            msg["Subject"] = f"You are invited to FieldSure ({role})"
            msg["From"] = self._config.sender
            msg["To"] = to_email
            msg.set_content(
                f"Hi {name},\n\nYour Ops administrator has invited you to FieldSure "
                f"as a {role}.\n\nSign in with the invited Google address: {to_email}\n"
                f"{login_url}\n\nNo new password is needed. "
                "If this invitation is unexpected, contact your Ops administrator.\n"
            )
            context = ssl.create_default_context()
            client = (
                smtplib.SMTP_SSL(self._config.host, self._config.port, timeout=10, context=context)
                if self._config.port == 465
                else smtplib.SMTP(self._config.host, self._config.port, timeout=10)
            )
            with client:
                client.ehlo()
                if self._config.port == 587:
                    client.starttls(context=context)
                    client.ehlo()
                client.login(self._config.username, self._config.password)
                sending = True
                refused = client.send_message(msg)
                completed = True
                if refused:
                    return InviteEmailStatus.FAILED
                accepted = True
            return InviteEmailStatus.ACCEPTED
        except Exception as exc:
            # Never log server replies, addresses, message bodies or credentials.
            log.warning("Invitation SMTP operation failed (%s)", type(exc).__name__)
            if completed:
                return InviteEmailStatus.ACCEPTED if accepted else InviteEmailStatus.FAILED
            if sending and (isinstance(exc, smtplib.SMTPServerDisconnected)
                            or (isinstance(exc, OSError)
                                and not isinstance(exc, smtplib.SMTPException))):
                return InviteEmailStatus.UNKNOWN
            return InviteEmailStatus.FAILED


def build_invite_login_url(email: str) -> str:
    base = os.environ.get("APP_PUBLIC_URL", "http://localhost:5173").rstrip("/")
    parts = urlsplit(base)
    try:
        _ = parts.port
    except ValueError:
        raise ValueError("APP_PUBLIC_URL has an invalid port") from None
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if (parts.scheme not in {"https", "http"} or not parts.hostname
            or (parts.scheme != "https" and not local) or parts.username or parts.password
            or parts.query or parts.fragment or parts.path not in {"", "/"}):
        raise ValueError("APP_PUBLIC_URL must be an HTTPS origin (HTTP only on loopback)")
    if os.environ.get("K_SERVICE") and (local or parts.scheme != "https"):
        raise ValueError("Hosted invitation links require a public HTTPS origin")
    return f"{base}/login?email={quote(email, safe='')}"


def make_email_notifier() -> EmailNotifier:
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        return NoopEmailNotifier()
    try:
        if not os.environ.get("APP_PUBLIC_URL"):
            raise ValueError("APP_PUBLIC_URL is required when SMTP is enabled")
        build_invite_login_url("validation@example.com")
        return SmtpEmailNotifier(SmtpConfig(
            host=host,
            port=int(os.environ.get("SMTP_PORT", "587")),
            username=os.environ.get("SMTP_USER", "").strip(),
            password=os.environ.get("SMTP_PASSWORD", ""),
            sender=os.environ.get("SMTP_FROM", "").strip(),
        ))
    except ValueError:
        log.warning("Invitation SMTP configuration is invalid; email sending is unavailable")
        return InvalidEmailNotifier()


def send_invitation(notifier: EmailNotifier | None, account: dict) -> InviteEmailStatus:
    """Adapt existing bool fakes without losing richer SMTP results."""
    if notifier is None:
        return InviteEmailStatus.DISABLED
    if isinstance(notifier, NoopEmailNotifier):
        return notifier.status
    try:
        args = {"to_email": str(account["email"]), "name": str(account["name"]),
                "role": str(account["role"]),
                "login_url": build_invite_login_url(str(account["email"]))}
        if isinstance(notifier, SmtpEmailNotifier):
            return notifier.send_invite_status(**args)
        return (InviteEmailStatus.ACCEPTED if notifier.send_invite(**args)
                else InviteEmailStatus.FAILED)
    except (TimeoutError, smtplib.SMTPServerDisconnected):
        return InviteEmailStatus.UNKNOWN
    except Exception:
        log.warning("Invitation email failed; account remains available")
        return InviteEmailStatus.FAILED
