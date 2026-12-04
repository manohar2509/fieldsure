"""SQLAlchemy Core repository for enterprise auth, sessions, users and role profiles."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, and_, func, insert, select, update

from services.core.db import tables as t
from services.core.domain.vocab import Role, UserStatus


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _profile_maps(
    conn: Connection, user_ids: list[str]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    if not user_ids:
        return {}, {}
    tech_rows = conn.execute(
        select(t.technician_profiles).where(t.technician_profiles.c.user_id.in_(user_ids))
    ).mappings().all()
    mgr_rows = conn.execute(
        select(t.manager_profiles).where(t.manager_profiles.c.user_id.in_(user_ids))
    ).mappings().all()
    tech_map = {str(r["user_id"]): dict(r) for r in tech_rows}
    mgr_map = {str(r["user_id"]): dict(r) for r in mgr_rows}
    return tech_map, mgr_map


def _serialize_user(
    row: dict[str, Any],
    tech_map: dict[str, dict[str, Any]],
    mgr_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    uid = str(row["id"])
    tech = tech_map.get(uid)
    mgr = mgr_map.get(uid)
    return {
        "id": uid,
        "org_id": row["org_id"],
        "email": row["email"],
        "name": row["name"],
        "phone": row["phone"],
        "role": row["role"],
        "status": row["status"],
        "language": (tech["preferred_language"] if tech else row["language"]),
        "manager_id": tech["manager_id"] if tech else None,
        "van_warehouse_id": tech["van_warehouse_id"] if tech else None,
        "depot_warehouse_id": tech["depot_warehouse_id"] if tech else None,
        "default_tech_cap_paise": tech["default_tech_cap_paise"] if tech else None,
        "employee_code": tech["employee_code"] if tech else None,
        "territory": tech["territory"] if tech else None,
        "approval_limit_paise": mgr["approval_limit_paise"] if mgr else None,
        "region": mgr["region"] if mgr else None,
        "notify_email": mgr["notify_email"] if mgr else None,
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


def get_user_account(conn: Connection, user_id: str) -> dict[str, Any] | None:
    row = conn.execute(select(t.users).where(t.users.c.id == user_id)).mappings().first()
    if row is None:
        return None
    tech_map, mgr_map = _profile_maps(conn, [user_id])
    return _serialize_user(dict(row), tech_map, mgr_map)


def get_profile_account(conn: Connection, user_id: str) -> dict[str, Any] | None:
    """The account for `GET /v1/auth/me`: `get_user_account` plus names, so a profile page can
    show a manager or a van without a second call. Ops gets nothing extra."""
    account = get_user_account(conn, user_id)
    if account is None:
        return None
    if account["role"] == Role.TECHNICIAN:
        wanted = [w for w in (account["van_warehouse_id"], account["depot_warehouse_id"]) if w]
        names = dict(conn.execute(
            select(t.warehouses.c.id, t.warehouses.c.name).where(t.warehouses.c.id.in_(wanted))
        ).all())
        manager_name = None
        if account["manager_id"]:
            manager_name = conn.execute(
                select(t.users.c.name).where(t.users.c.id == account["manager_id"])).scalar()
        account["manager_name"] = manager_name
        account["van_warehouse_name"] = names.get(account["van_warehouse_id"])
        account["depot_warehouse_name"] = names.get(account["depot_warehouse_id"])
    elif account["role"] == Role.MANAGER:
        rows = conn.execute(
            select(t.users.c.id, t.users.c.name)
            .select_from(t.technician_profiles.join(
                t.users, t.users.c.id == t.technician_profiles.c.user_id))
            .where(t.technician_profiles.c.manager_id == user_id,
                   t.users.c.status != UserStatus.DISABLED)
            .order_by(t.users.c.name, t.users.c.id)).all()
        account["team"] = [{"id": r.id, "name": r.name} for r in rows]
    return account


def get_user_by_email(conn: Connection, email: str) -> dict[str, Any] | None:
    norm = _normalize_email(email)
    row = conn.execute(
        select(t.users).where(func.lower(t.users.c.email) == norm)
    ).mappings().first()
    return dict(row) if row is not None else None


def get_user_by_identity(
    conn: Connection, provider: str, provider_sub: str
) -> dict[str, Any] | None:
    row = conn.execute(
        select(t.users)
        .select_from(
            t.auth_identities.join(t.users, t.auth_identities.c.user_id == t.users.c.id)
        )
        .where(
            and_(
                t.auth_identities.c.provider == provider,
                t.auth_identities.c.provider_sub == provider_sub,
            )
        )
    ).mappings().first()
    return dict(row) if row is not None else None


def list_users(
    conn: Connection,
    *,
    org_id: str = "ORG-DEFAULT",
    role: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(t.users).where(t.users.c.org_id == org_id)
    if role:
        stmt = stmt.where(t.users.c.role == role)
    if status:
        stmt = stmt.where(t.users.c.status == status)
    rows = [dict(r) for r in conn.execute(stmt.order_by(t.users.c.id)).mappings().all()]
    tech_map, mgr_map = _profile_maps(conn, [str(r["id"]) for r in rows])
    return [_serialize_user(r, tech_map, mgr_map) for r in rows]


def next_user_id(conn: Connection, role: str) -> str:
    prefix = {
        Role.TECHNICIAN.value: "T",
        Role.MANAGER.value: "M",
        Role.OPS.value: "O",
    }[role]
    existing = conn.execute(
        select(t.users.c.id).where(t.users.c.id.like(f"{prefix}-%"))
    ).scalars().all()
    nums = [int(uid.split("-", 1)[1]) for uid in existing if uid.split("-", 1)[1].isdigit()]
    nxt = (max(nums) if nums else 0) + 1
    return f"{prefix}-{nxt:02d}"


def bind_identity_and_activate(
    conn: Connection,
    *,
    user_id: str,
    provider: str,
    provider_sub: str,
    email_verified: bool,
) -> None:
    existing = conn.execute(
        select(t.auth_identities.c.id).where(
            and_(
                t.auth_identities.c.provider == provider,
                t.auth_identities.c.provider_sub == provider_sub,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        conn.execute(
            insert(t.auth_identities).values(
                user_id=user_id,
                provider=provider,
                provider_sub=provider_sub,
                email_verified=email_verified,
            )
        )
    conn.execute(
        update(t.users)
        .where(t.users.c.id == user_id)
        .values(status=UserStatus.ACTIVE.value, last_login_at=func.now())
    )


def touch_last_login(conn: Connection, user_id: str) -> None:
    conn.execute(
        update(t.users).where(t.users.c.id == user_id).values(last_login_at=func.now())
    )


def bootstrap_ops_user(
    conn: Connection,
    *,
    email: str,
    name: str,
    provider: str,
    provider_sub: str,
) -> str:
    uid = next_user_id(conn, Role.OPS.value)
    conn.execute(
        insert(t.users).values(
            id=uid,
            org_id="ORG-DEFAULT",
            email=_normalize_email(email),
            name=name,
            role=Role.OPS.value,
            status=UserStatus.ACTIVE.value,
            language="en",
            last_login_at=func.now(),
        )
    )
    conn.execute(
        insert(t.auth_identities).values(
            user_id=uid,
            provider=provider,
            provider_sub=provider_sub,
            email_verified=True,
        )
    )
    return uid


def create_invited_user(
    conn: Connection,
    *,
    org_id: str,
    user_id: str,
    email: str,
    name: str,
    role: str,
    language: str,
    phone: str | None,
    invited_by: str,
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
    conn.execute(
        insert(t.users).values(
            id=user_id,
            org_id=org_id,
            email=_normalize_email(email),
            name=name.strip(),
            phone=phone.strip() if phone else None,
            role=role,
            status=UserStatus.INVITED.value,
            language=language,
            invited_by=invited_by,
        )
    )
    if role == Role.TECHNICIAN.value:
        conn.execute(
            insert(t.technician_profiles).values(
                user_id=user_id,
                manager_id=manager_id,
                van_warehouse_id=van_warehouse_id,
                depot_warehouse_id=depot_warehouse_id,
                preferred_language=language,
                default_tech_cap_paise=default_tech_cap_paise,
                employee_code=employee_code,
                territory=territory,
            )
        )
    elif role == Role.MANAGER.value:
        conn.execute(
            insert(t.manager_profiles).values(
                user_id=user_id,
                approval_limit_paise=approval_limit_paise,
                region=region,
                notify_email=notify_email,
            )
        )
    account = get_user_account(conn, user_id)
    assert account is not None
    return account


def update_user_admin(
    conn: Connection,
    user_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    user_fields: dict[str, Any] = {}
    for key in ("name", "phone", "email", "status", "language"):
        if key in updates and updates[key] is not None:
            val = updates[key]
            if key == "email":
                val = _normalize_email(str(val))
            elif key in ("name", "phone"):
                val = str(val).strip()
            user_fields[key] = val

    if user_fields:
        conn.execute(update(t.users).where(t.users.c.id == user_id).values(**user_fields))

    if updates.get("status") == UserStatus.DISABLED.value:
        revoke_all_user_sessions(conn, user_id)

    tech_fields = {
        k: updates[k]
        for k in (
            "manager_id",
            "van_warehouse_id",
            "depot_warehouse_id",
            "preferred_language",
            "default_tech_cap_paise",
            "employee_code",
            "territory",
        )
        if k in updates
    }
    if "language" in updates and updates["language"] is not None:
        tech_fields["preferred_language"] = updates["language"]
    if tech_fields:
        exists = conn.execute(
            select(t.technician_profiles.c.user_id).where(
                t.technician_profiles.c.user_id == user_id
            )
        ).scalar_one_or_none()
        if exists is not None:
            conn.execute(
                update(t.technician_profiles)
                .where(t.technician_profiles.c.user_id == user_id)
                .values(**tech_fields)
            )

    mgr_fields = {
        k: updates[k]
        for k in ("approval_limit_paise", "region", "notify_email")
        if k in updates
    }
    if mgr_fields:
        exists = conn.execute(
            select(t.manager_profiles.c.user_id).where(
                t.manager_profiles.c.user_id == user_id
            )
        ).scalar_one_or_none()
        if exists is not None:
            conn.execute(
                update(t.manager_profiles)
                .where(t.manager_profiles.c.user_id == user_id)
                .values(**mgr_fields)
            )

    account = get_user_account(conn, user_id)
    assert account is not None
    return account


def update_my_preferences(
    conn: Connection,
    user_id: str,
    *,
    language: str | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    user_values: dict[str, Any] = {}
    if language is not None:
        user_values["language"] = language
    if phone is not None:
        user_values["phone"] = phone.strip() or None
    if user_values:
        conn.execute(update(t.users).where(t.users.c.id == user_id).values(**user_values))
    if language is not None:
        conn.execute(
            update(t.technician_profiles)
            .where(t.technician_profiles.c.user_id == user_id)
            .values(preferred_language=language)
        )
    account = get_user_account(conn, user_id)
    assert account is not None
    return account


def create_refresh_session(
    conn: Connection, *, user_id: str, token_hash: str, expires_at: datetime
) -> None:
    conn.execute(
        insert(t.refresh_sessions).values(
            user_id=user_id, token_hash=token_hash, expires_at=expires_at
        )
    )


def rotate_refresh_session(
    conn: Connection,
    *,
    old_token_hash: str,
    new_token_hash: str,
    new_expires_at: datetime,
) -> str | None:
    row = conn.execute(
        select(t.refresh_sessions.c.id, t.refresh_sessions.c.user_id, t.users.c.status)
        .select_from(
            t.refresh_sessions.join(t.users, t.refresh_sessions.c.user_id == t.users.c.id)
        )
        .where(
            and_(
                t.refresh_sessions.c.token_hash == old_token_hash,
                t.refresh_sessions.c.revoked_at.is_(None),
                t.refresh_sessions.c.expires_at > func.now(),
            )
        )
        .with_for_update(of=t.refresh_sessions)
    ).first()
    if row is None or row.status != UserStatus.ACTIVE.value:
        return None
    conn.execute(
        update(t.refresh_sessions)
        .where(t.refresh_sessions.c.id == row.id)
        .values(revoked_at=func.now())
    )
    conn.execute(
        insert(t.refresh_sessions).values(
            user_id=row.user_id,
            token_hash=new_token_hash,
            expires_at=new_expires_at,
        )
    )
    return str(row.user_id)


def revoke_refresh_session(conn: Connection, token_hash: str) -> None:
    conn.execute(
        update(t.refresh_sessions)
        .where(
            and_(
                t.refresh_sessions.c.token_hash == token_hash,
                t.refresh_sessions.c.revoked_at.is_(None),
            )
        )
        .values(revoked_at=func.now())
    )


def revoke_all_user_sessions(conn: Connection, user_id: str) -> None:
    conn.execute(
        update(t.refresh_sessions)
        .where(
            and_(
                t.refresh_sessions.c.user_id == user_id,
                t.refresh_sessions.c.revoked_at.is_(None),
            )
        )
        .values(revoked_at=func.now())
    )


def warehouse_exists(conn: Connection, warehouse_id: str, kind: str | None = None) -> bool:
    stmt = select(t.warehouses.c.id).where(t.warehouses.c.id == warehouse_id)
    if kind:
        stmt = stmt.where(t.warehouses.c.kind == kind)
    return conn.execute(stmt).scalar_one_or_none() is not None


def list_warehouses(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(t.warehouses.c.id, t.warehouses.c.name, t.warehouses.c.kind).order_by(
            t.warehouses.c.kind, t.warehouses.c.id
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def assign_work_order(
    conn: Connection, work_order_id: str, technician_id: str
) -> dict[str, Any] | None:
    wo = conn.execute(
        select(t.work_orders.c.id).where(t.work_orders.c.id == work_order_id)
    ).scalar_one_or_none()
    if wo is None:
        return None
    conn.execute(
        update(t.work_orders)
        .where(t.work_orders.c.id == work_order_id)
        .values(assigned_to=technician_id)
    )
    return {"id": work_order_id, "assigned_to": technician_id}


def lock_invitation_account(conn: Connection, user_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        select(t.users).where(t.users.c.id == user_id).with_for_update()
    ).mappings().first()
    return dict(row) if row is not None else None


def last_invitation_attempt(conn: Connection, user_id: str) -> datetime | None:
    return conn.execute(
        select(func.max(t.audit_log.c.at)).where(
            t.audit_log.c.action == "invite_email_attempt",
            t.audit_log.c.detail["user_id"].astext == user_id,
        )
    ).scalar_one_or_none()


def invitation_clock(conn: Connection) -> datetime:
    return conn.execute(select(func.clock_timestamp())).scalar_one()


def record_invitation_attempt(
    conn: Connection, attempt_id: str, actor: str, user_id: str
) -> None:
    conn.execute(insert(t.audit_log).values(
        correlation_id=attempt_id, actor=actor, action="invite_email_attempt",
        detail={"user_id": user_id}, at=func.clock_timestamp(),
    ))
