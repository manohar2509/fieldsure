"""Failed and stuck ERP deliveries for Ops (change request 33). Never reads the payload column."""
from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement, Connection, and_, func, literal_column, or_, select, update

from services.core.db.tables import outbox
from services.core.domain.vocab import OutboxStatus

ERROR_CHARS = 300
STUCK_MINUTES = 10
STUCK_ATTEMPTS = 5


def stuck_clause() -> ColumnElement[bool]:
    """PENDING for more than ten minutes, or PENDING with five or more attempts."""
    return and_(outbox.c.status == OutboxStatus.PENDING, or_(
        func.now() - outbox.c.created_at > literal_column(f"interval '{STUCK_MINUTES} minutes'"),
        outbox.c.attempts >= STUCK_ATTEMPTS))


def count_failed(conn: Connection) -> int:
    return int(conn.execute(select(func.count()).where(
        outbox.c.status == OutboxStatus.FAILED)).scalar_one())


def count_stuck(conn: Connection) -> int:
    return int(conn.execute(select(func.count()).where(stuck_clause())).scalar_one())


def listing(conn: Connection, status: str, limit: int) -> list[dict[str, Any]]:
    later = outbox.alias("later")
    blocked = (select(func.count()).where(
        later.c.work_order_id == outbox.c.work_order_id, later.c.seq > outbox.c.seq,
        later.c.status != OutboxStatus.SYNCED).scalar_subquery())
    failed = outbox.c.status == OutboxStatus.FAILED
    where = {"failed": failed, "stuck": stuck_clause(), "all": or_(failed, stuck_clause())}[status]
    rows = conn.execute(
        select(outbox.c.event_id, outbox.c.work_order_id, outbox.c.seq, outbox.c.kind,
               outbox.c.status, outbox.c.attempts, outbox.c.last_error, outbox.c.created_at,
               func.floor(func.extract("epoch", func.now() - outbox.c.created_at))
               .label("age"), blocked.label("blocked"))
        .where(where).order_by(outbox.c.created_at, outbox.c.id).limit(limit)).mappings()
    return [{
        "event_id": r["event_id"], "work_order_id": r["work_order_id"], "seq": r["seq"],
        "kind": r["kind"], "status": r["status"], "attempts": r["attempts"],
        "last_error": None if r["last_error"] is None else r["last_error"][:ERROR_CHARS],
        "created_at": r["created_at"].isoformat(), "age_seconds": max(0, int(r["age"])),
        "blocked_after": int(r["blocked"]),
    } for r in rows]


def lock(conn: Connection, event_id: str) -> dict[str, Any] | None:
    """The row, locked until the transaction ends. No payload."""
    row = conn.execute(
        select(outbox.c.id, outbox.c.event_id, outbox.c.work_order_id, outbox.c.status,
               outbox.c.last_error)
        .where(outbox.c.event_id == event_id).with_for_update()).mappings().first()
    return None if row is None else dict(row)


def reset_to_pending(conn: Connection, row_id: int) -> None:
    """Back to PENDING with no attempts. last_error stays until the next attempt replaces it."""
    conn.execute(update(outbox).where(outbox.c.id == row_id).values(
        status=OutboxStatus.PENDING, attempts=0))


def refused_authorisation(conn: Connection, work_order_id: str) -> dict[str, Any] | None:
    """The FAILED authorisation delivery of a job, if any: the ERP refused to reserve the parts
    after FieldSure committed. Oldest first. Event id and cut error only, never the payload."""
    row = conn.execute(
        select(outbox.c.event_id, outbox.c.last_error).where(
            outbox.c.work_order_id == work_order_id, outbox.c.kind == "authorise",
            outbox.c.status == OutboxStatus.FAILED).order_by(outbox.c.seq).limit(1)
    ).mappings().first()
    if row is None:
        return None
    error = row["last_error"]
    return {"event_id": row["event_id"],
            "last_error": None if error is None else error[:ERROR_CHARS]}
