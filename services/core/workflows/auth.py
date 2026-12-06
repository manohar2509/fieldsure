"""Enterprise auth, session rotation, user provisioning and preference workflows."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection

from services.core.db.repo import auth as auth_repo
from services.core.db.repo import sessions
from services.core.domain.vocab import AuthProvider, Role, UserStatus
from services.core.platform.auth import IdentityVerifier, VerifiedIdentity

ACCESS_TOKEN_TTL_SECONDS = 900  # 15 minutes
REFRESH_TOKEN_TTL_DAYS = 14
ALLOWED_LANGUAGES = frozenset({"hi-en", "te-en", "en"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise AuthError(422, "Invalid email address")
    return cleaned


def bootstrap_ops_emails() -> set[str]:
    raw = os.environ.get("BOOTSTRAP_OPS_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def demo_login_enabled() -> bool:
    return os.environ.get("DEMO_LOGIN_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def new_refresh_token() -> tuple[str, str, datetime]:
    raw = secrets.token_urlsafe(48)
    expires_at = datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_TTL_DAYS)
    return raw, hash_refresh_token(raw), expires_at


def _issue_session_for_user(conn: Connection, user_id: str) -> tuple[dict[str, Any], str]:
    raw_refresh, token_hash, expires_at = new_refresh_token()
    auth_repo.create_refresh_session(
        conn, user_id=user_id, token_hash=token_hash, expires_at=expires_at
    )
    account = auth_repo.get_user_account(conn, user_id)
    if account is None:
        raise AuthError(404, "User account not found")
    return account, raw_refresh


def login_with_google(
    conn: Connection, verifier: IdentityVerifier | None, id_token: str
) -> tuple[dict[str, Any], str]:
    return login_verified_google(conn, verify_google_identity(verifier, id_token))


def verify_google_identity(verifier: IdentityVerifier | None, id_token: str):
    if verifier is None:
        raise AuthError(503, "Google Sign-In is not configured")
    try:
        identity = verifier.verify_id_token(id_token)
    except ValueError as exc:
        raise AuthError(401, str(exc)) from None

    return identity


def login_verified_google(
    conn: Connection, identity: VerifiedIdentity,
) -> tuple[dict[str, Any], str]:
    existing = auth_repo.get_user_by_identity(conn, identity.provider, identity.subject)
    if existing is not None:
        if existing["status"] == UserStatus.DISABLED.value:
            raise AuthError(403, "Account is disabled")
        auth_repo.touch_last_login(conn, str(existing["id"]))
        return _issue_session_for_user(conn, str(existing["id"]))

    by_email = auth_repo.get_user_by_email(conn, identity.email)
    if by_email is not None:
        if by_email["status"] == UserStatus.DISABLED.value:
            raise AuthError(403, "Account is disabled")
        uid = str(by_email["id"])
        auth_repo.bind_identity_and_activate(
            conn,
            user_id=uid,
            provider=identity.provider,
            provider_sub=identity.subject,
            email_verified=identity.email_verified,
        )
        return _issue_session_for_user(conn, uid)

    if identity.email in bootstrap_ops_emails():
        uid = auth_repo.bootstrap_ops_user(
            conn,
            email=identity.email,
            name=identity.name or identity.email.split("@", 1)[0],
            provider=identity.provider,
            provider_sub=identity.subject,
        )
        return _issue_session_for_user(conn, uid)

    raise AuthError(403, "Account not provisioned; contact Ops")


def login_demo(conn: Connection, user_id: str) -> tuple[dict[str, Any], str]:
    if not demo_login_enabled():
        raise AuthError(404, "Demo login is disabled")
    account = auth_repo.get_user_account(conn, user_id)
    if account is None:
        raise AuthError(404, f"Unknown demo user {user_id}")
    if account["status"] == UserStatus.DISABLED.value:
        raise AuthError(403, "Account is disabled")
    auth_repo.bind_identity_and_activate(
        conn,
        user_id=user_id,
        provider=AuthProvider.DEMO.value,
        provider_sub=user_id,
        email_verified=True,
    )
    return _issue_session_for_user(conn, user_id)


def refresh_user_session(conn: Connection, raw_refresh: str | None) -> tuple[dict[str, Any], str]:
    if not raw_refresh:
        raise AuthError(401, "Missing refresh session")
    new_raw, new_hash, new_expires = new_refresh_token()
    user_id = auth_repo.rotate_refresh_session(
        conn,
        old_token_hash=hash_refresh_token(raw_refresh),
        new_token_hash=new_hash,
        new_expires_at=new_expires,
    )
    if user_id is None:
        raise AuthError(401, "Invalid or expired refresh session")
    account = auth_repo.get_user_account(conn, user_id)
    if account is None or account["status"] != UserStatus.ACTIVE.value:
        raise AuthError(401, "Account is not active")
    return account, new_raw


def logout_user_session(conn: Connection, raw_refresh: str | None) -> None:
    if raw_refresh:
        auth_repo.revoke_refresh_session(conn, hash_refresh_token(raw_refresh))


def _validate_language(language: str) -> str:
    if language not in ALLOWED_LANGUAGES:
        raise AuthError(422, f"Unsupported language '{language}'")
    return language


def _validate_warehouses(
    conn: Connection, van_id: str | None, depot_id: str | None
) -> None:
    if van_id is not None and not auth_repo.warehouse_exists(conn, van_id, kind="van"):
        raise AuthError(422, f"Unknown van warehouse '{van_id}'")
    if depot_id is not None and not auth_repo.warehouse_exists(conn, depot_id, kind="depot"):
        raise AuthError(422, f"Unknown depot warehouse '{depot_id}'")


def _validate_manager(conn: Connection, manager_id: str | None) -> None:
    if manager_id is None:
        return
    mgr = auth_repo.get_user_account(conn, manager_id)
    if mgr is None or mgr["role"] != Role.MANAGER.value:
        raise AuthError(422, f"User {manager_id} is not a manager")
    if mgr["status"] == UserStatus.DISABLED.value:
        raise AuthError(422, f"Manager {manager_id} is disabled")


def invite_user(
    conn: Connection,
    *,
    invited_by: str,
    email: str,
    name: str,
    role: str,
    language: str = "hi-en",
    phone: str | None = None,
    manager_id: str | None = None,
    van_warehouse_id: str | None = None,
    depot_warehouse_id: str | None = None,
    default_tech_cap_paise: int = 300000,
    employee_code: str | None = None,
    territory: str | None = None,
    approval_limit_paise: int | None = None,
    region: str | None = None,
    notify_email: bool = True,
) -> dict[str, Any]:
    norm_email = normalize_email(email)
    if role not in set(Role):
        raise AuthError(422, f"Unknown role '{role}'")
    if not name.strip():
        raise AuthError(422, "Name is required")
    _validate_language(language)
    if auth_repo.get_user_by_email(conn, norm_email) is not None:
        raise AuthError(409, f"User with email {norm_email} already exists")
    if role == Role.TECHNICIAN.value:
        _validate_manager(conn, manager_id)
        _validate_warehouses(conn, van_warehouse_id, depot_warehouse_id)
        if default_tech_cap_paise < 0:
            raise AuthError(422, "default_tech_cap_paise must be non-negative")
    if role == Role.MANAGER.value and approval_limit_paise is not None and approval_limit_paise < 0:
        raise AuthError(422, "approval_limit_paise must be non-negative")

    user_id = auth_repo.next_user_id(conn, role)
    return auth_repo.create_invited_user(
        conn,
        org_id="ORG-DEFAULT",
        user_id=user_id,
        email=norm_email,
        name=name,
        role=role,
        language=language,
        phone=phone,
        invited_by=invited_by,
        manager_id=manager_id,
        van_warehouse_id=van_warehouse_id,
        depot_warehouse_id=depot_warehouse_id,
        default_tech_cap_paise=default_tech_cap_paise,
        employee_code=employee_code,
        territory=territory,
        approval_limit_paise=approval_limit_paise,
        region=region,
        notify_email=notify_email,
    )


def update_user_admin(
    conn: Connection, user_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    existing = auth_repo.get_user_account(conn, user_id)
    if existing is None:
        raise AuthError(404, f"User {user_id} not found")

    if "email" in updates and updates["email"] is not None:
        new_email = normalize_email(str(updates["email"]))
        if new_email != existing["email"]:
            if existing["status"] != UserStatus.INVITED.value:
                raise AuthError(
                    409,
                    "Email cannot be changed after activation; disable and invite a replacement",
                )
            conflict = auth_repo.get_user_by_email(conn, new_email)
            if conflict is not None and str(conflict["id"]) != user_id:
                raise AuthError(409, f"User with email {new_email} already exists")
            updates["email"] = new_email

    if (
        "status" in updates
        and updates["status"] is not None
        and updates["status"] not in set(UserStatus)
    ):
        raise AuthError(422, f"Unknown status '{updates['status']}'")

    if "language" in updates and updates["language"] is not None:
        _validate_language(str(updates["language"]))

    if "manager_id" in updates:
        _validate_manager(conn, updates["manager_id"])

    van_id = updates.get("van_warehouse_id")
    depot_id = updates.get("depot_warehouse_id")
    if van_id is not None or depot_id is not None:
        _validate_warehouses(conn, van_id, depot_id)

    if updates.get("language") is not None:
        _invalidate_language_session(conn, user_id, str(updates["language"]))
    return auth_repo.update_user_admin(conn, user_id, updates)


def _invalidate_language_session(conn: Connection, user_id: str, language: str) -> None:
    # Session lifecycle lock comes before live-row, confirmation and user writes.
    # An already-fenced commit finishes first; a new session sees the new language.
    sessions.lock_user_sessions(conn, user_id)
    account = auth_repo.get_user_account(conn, user_id)
    if account is None:
        raise AuthError(404, "User account not found")
    if account["language"] != language:
        sessions.close_user_sessions(conn, user_id, reason="language_changed")


def update_my_preferences(
    conn: Connection,
    user_id: str,
    *,
    language: str | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    if language is not None:
        _validate_language(language)
        _invalidate_language_session(conn, user_id, language)
    return auth_repo.update_my_preferences(conn, user_id, language=language, phone=phone)


def assign_work_order(
    conn: Connection, work_order_id: str, technician_id: str
) -> dict[str, Any]:
    tech = auth_repo.get_user_account(conn, technician_id)
    if tech is None or tech["role"] != Role.TECHNICIAN.value:
        raise AuthError(422, f"User {technician_id} is not a technician")
    if tech["status"] == UserStatus.DISABLED.value:
        raise AuthError(422, f"Technician {technician_id} is disabled")
    assigned = auth_repo.assign_work_order(conn, work_order_id, technician_id)
    if assigned is None:
        raise AuthError(404, f"Work order {work_order_id} not found")
    return assigned


class InvitationCooldown(AuthError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(429, "Please wait before resending this invitation")
        self.retry_after = retry_after


def reserve_invitation_email(
    conn: Connection, *, user_id: str, actor: str
) -> tuple[dict[str, Any], str]:
    """Serialize the durable manual-email cooldown; never hold a lock during SMTP."""
    import math
    import uuid

    account = auth_repo.lock_invitation_account(conn, user_id)
    if account is None:
        raise AuthError(404, "User account not found")
    if account["status"] != UserStatus.INVITED.value:
        raise AuthError(409, "Only invited accounts can receive an invitation")
    last = auth_repo.last_invitation_attempt(conn, user_id)
    if last is not None:
        remaining = 60 - (auth_repo.invitation_clock(conn) - last).total_seconds()
        if remaining > 0:
            raise InvitationCooldown(max(1, math.ceil(remaining)))
    attempt_id = uuid.uuid4().hex
    auth_repo.record_invitation_attempt(conn, attempt_id, actor, user_id)
    return account, attempt_id
