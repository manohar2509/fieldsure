"""Audit trail: one row per decision, written in the same transaction as the change."""
from __future__ import annotations

from sqlalchemy import Connection, String, cast, func, insert, select

from services.core.db.tables import audit_log, drafts, outbox


def record(conn: Connection, correlation_id: str, actor: str, action: str, detail: dict) -> None:
    conn.execute(insert(audit_log).values(
        correlation_id=correlation_id, actor=actor, action=action, detail=detail))


# What Ops may read back. Never the detail column: an approval's detail holds the manager's note.
RECENT_ACTIONS = (
    "approval.requested",
    "approval.decided",
    "draft.completion_proposed",
    "draft.credit_note_proposed",
    "draft.cancel_proposed",
    "erp.delivery_retry",
)


def recent(conn: Connection, limit: int) -> list[dict]:
    """The latest decisions, newest first, with the work order they belong to."""
    rows = conn.execute(
        select(
            audit_log.c.id,
            audit_log.c.action,
            audit_log.c.correlation_id,
            audit_log.c.at,
            audit_log.c.detail["version"].as_integer().label("version"),
            audit_log.c.detail["decision"].astext.label("decision"),
            func.coalesce(drafts.c.work_order_id, outbox.c.work_order_id).label("work_order_id"),
        )
        .select_from(
            audit_log.outerjoin(drafts, cast(drafts.c.id, String) == audit_log.c.correlation_id)
            .outerjoin(outbox, outbox.c.event_id == audit_log.c.correlation_id)
        )
        .where(audit_log.c.action.in_(RECENT_ACTIONS))
        .order_by(audit_log.c.at.desc(), audit_log.c.id.desc())
        .limit(limit)
    ).mappings()
    return [
        {
            "event": r["action"],
            "work_order_id": r["work_order_id"] or "",
            "correlation_id": r["correlation_id"],
            "version": r["version"],
            "decision": r["decision"],
            "at": r["at"].isoformat(),
        }
        for r in rows
    ]
