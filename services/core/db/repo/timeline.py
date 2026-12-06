"""Read-only rows for the job timeline (change request 38). Writes nothing, adds no event.

Never reads `outbox.payload`, `work_orders.contact_*` or `tech_cap_paise`. The raw ERP error text
and the approval note are returned; the domain filter decides who sees them.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Connection, select

from services.core.db.tables import (
    approvals,
    audit_log,
    confirmations,
    drafts,
    operations,
    outbox,
    users,
    work_orders,
)

AUDIT_ACTIONS = ("work_order.details_edit", "pickup.confirmed", "erp.delivery_retry")


def _erp_ref(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


def load(conn: Connection, work_order_id: str) -> dict[str, Any] | None:
    wo = conn.execute(select(
        work_orders.c.id, work_orders.c.created_at, work_orders.c.created_by,
        work_orders.c.assigned_to, work_orders.c.scheduled_from,
    ).where(work_orders.c.id == work_order_id)).mappings().first()
    if wo is None:
        return None
    draft_rows = [dict(r) for r in conn.execute(
        select(drafts.c.id, drafts.c.kind, drafts.c.created_at)
        .where(drafts.c.work_order_id == work_order_id)).mappings()]
    ids = [str(d["id"]) for d in draft_rows]
    for d in draft_rows:
        d["id"] = str(d["id"])
    requests = [{"id": r["id"], "actor": r["actor"], "at": r["at"]} for r in conn.execute(
        select(audit_log.c.id, audit_log.c.actor, audit_log.c.at).where(
            audit_log.c.action == "approval.requested",
            audit_log.c.correlation_id.in_(ids))).mappings()] if ids else []
    decided = [dict(r) | {"id": str(r["id"])} for r in conn.execute(
        select(approvals.c.id, approvals.c.decision, approvals.c.manager_id,
               approvals.c.decided_at, approvals.c.note)
        .where(approvals.c.draft_id.in_(ids))).mappings()] if ids else []
    confirmed = [dict(r) | {"id": str(r["id"])} for r in conn.execute(
        select(confirmations.c.id, confirmations.c.armed_at, confirmations.c.accepted_at,
               confirmations.c.method)
        .where(confirmations.c.draft_id.in_(ids))).mappings()] if ids else []
    ops = [dict(r) for r in conn.execute(
        select(operations.c.id, operations.c.kind, operations.c.committed_at)
        .where(operations.c.draft_id.in_(ids))).mappings()] if ids else []
    sent = []
    for r in conn.execute(
        select(outbox.c.event_id, outbox.c.kind, outbox.c.status, outbox.c.erp_ref,
               outbox.c.last_error, outbox.c.created_at, outbox.c.synced_at)
        .where(outbox.c.work_order_id == work_order_id)).mappings():
        row = dict(r)
        row["erp_ref"] = _erp_ref(row["erp_ref"])
        sent.append(row)
    audit = [dict(r) for r in conn.execute(
        select(audit_log.c.id, audit_log.c.action, audit_log.c.actor, audit_log.c.detail,
               audit_log.c.at)
        .where(audit_log.c.action.in_(AUDIT_ACTIONS),
               audit_log.c.detail["work_order_id"].as_string() == work_order_id)).mappings()]
    wanted = {wo["created_by"], wo["assigned_to"], *(p["manager_id"] for p in decided),
              *(a["actor"] for a in audit), *(q["actor"] for q in requests)} - {None}
    people = {r["id"]: {"name": r["name"], "role": r["role"]} for r in conn.execute(
        select(users.c.id, users.c.name, users.c.role).where(users.c.id.in_(wanted))
    ).mappings()} if wanted else {}
    return {"work_order": dict(wo), "users": people, "drafts": draft_rows,
            "approval_requests": requests, "approvals": decided, "confirmations": confirmed,
            "operations": ops, "outbox": sent, "audit": audit}
