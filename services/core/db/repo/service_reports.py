"""Rows for the service report (change request 40): notes, sign-off, photos, customer links."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from services.core.db.tables import report_links, report_photos, service_reports


def get(conn: Connection, work_order_id: str, *, lock: bool = False) -> dict[str, Any] | None:
    q = select(service_reports).where(service_reports.c.work_order_id == work_order_id)
    row = conn.execute(q.with_for_update() if lock else q).mappings().first()
    return dict(row) if row else None


def ensure(conn: Connection, work_order_id: str) -> dict[str, Any]:
    """The locked report row, created empty at version 1 when the job has none yet."""
    conn.execute(pg_insert(service_reports).values(work_order_id=work_order_id)
                 .on_conflict_do_nothing())
    row = get(conn, work_order_id, lock=True)
    assert row is not None
    return row


def bump(conn: Connection, work_order_id: str, actor: str, now: datetime, **fields: Any) -> int:
    version = conn.execute(
        update(service_reports).where(service_reports.c.work_order_id == work_order_id)
        .values(version=service_reports.c.version + 1, updated_by=actor, updated_at=now, **fields)
        .returning(service_reports.c.version)).scalar_one()
    return int(version)


def photos(conn: Connection, work_order_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(report_photos).where(report_photos.c.work_order_id == work_order_id,
                                    report_photos.c.purged_at.is_(None))
        .order_by(report_photos.c.created_at, report_photos.c.id)).mappings().all()
    return [dict(r) for r in rows]


def add_photo(conn: Connection, **values: Any) -> None:
    conn.execute(insert(report_photos).values(**values))


def expired_photos(conn: Connection, now: datetime) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(report_photos).where(report_photos.c.purged_at.is_(None),
                                    report_photos.c.retain_until <= now)
        .order_by(report_photos.c.retain_until).with_for_update()).mappings().all()
    return [dict(r) for r in rows]


def mark_purged(conn: Connection, photo_id: str, now: datetime) -> None:
    conn.execute(update(report_photos).where(report_photos.c.id == photo_id)
                 .values(purged_at=now))


def add_link(conn: Connection, **values: Any) -> None:
    conn.execute(insert(report_links).values(**values))


def links(conn: Connection, work_order_id: str) -> list[dict[str, Any]]:
    """Never the token hash."""
    c = report_links.c
    rows = conn.execute(
        select(c.id, c.work_order_id, c.created_by, c.created_at, c.expires_at, c.revoked_at)
        .where(c.work_order_id == work_order_id).order_by(c.created_at.desc(), c.id)
    ).mappings().all()
    return [dict(r) for r in rows]


def link_by_hash(conn: Connection, token_hash: str) -> dict[str, Any] | None:
    row = conn.execute(select(report_links).where(report_links.c.token_hash == token_hash)
                       ).mappings().first()
    return dict(row) if row else None


def revoke_link(conn: Connection, link_id: str, work_order_id: str, actor: str,
                now: datetime) -> bool:
    """Returns True when this call revoked it, False when it was already revoked."""
    result = conn.execute(
        update(report_links).where(report_links.c.id == link_id,
                                   report_links.c.work_order_id == work_order_id,
                                   report_links.c.revoked_at.is_(None))
        .values(revoked_at=now, revoked_by=actor))
    return result.rowcount == 1


def link_exists(conn: Connection, link_id: str, work_order_id: str) -> bool:
    return conn.execute(select(report_links.c.id).where(
        report_links.c.id == link_id, report_links.c.work_order_id == work_order_id)
    ).first() is not None
