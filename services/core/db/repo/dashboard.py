"""Read-only figures for the manager and Ops dashboards (change request 26).

Every function reads tables that already exist and writes nothing. Windows are rolling and are
measured from the database clock (`now()`), so a figure does not depend on a time zone.
A `manager_id` argument limits a figure to the technicians mapped to that manager; `None` means
the whole organisation (Ops only, never reached by a manager).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Connection,
    Select,
    Text,
    and_,
    case,
    cast,
    distinct,
    exists,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import aggregate_order_by

from services.core.db import tables as t
from services.core.domain.dashboard import LIST_LIMIT
from services.core.domain.vocab import (
    CLOSED_STATUSES,
    ApprovalDecision,
    DraftKind,
    DraftStatus,
    OutboxStatus,
    UserStatus,
    WorkOrderStatus,
)

OPEN_JOB_STATUSES = (
    WorkOrderStatus.OPEN, WorkOrderStatus.AUTHORISED, WorkOrderStatus.COMPLETION_REVIEW)
RECONNECT_GAP = timedelta(minutes=2)
STOCK_OUT = "out"
STOCK_LOW = "low"


def _ago(days: float = 0, hours: float = 0) -> ColumnElement[datetime]:
    return func.now() - timedelta(days=days, hours=hours)


def _seconds(delta: ColumnElement[Any]) -> ColumnElement[Any]:
    return func.extract("epoch", delta)


def _int(value: Any) -> int | None:
    return None if value is None else int(value)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _requested():
    """First `approval.requested` audit row per (draft, version)."""
    a = t.audit_log.c
    draft_id = a.detail["draft_id"].as_string()
    version = a.detail["version"].as_integer()
    return (
        select(draft_id.label("draft_id"), version.label("version"),
               func.min(a.at).label("at"))
        .where(a.action == "approval.requested")
        .group_by(draft_id, version)
        .subquery("requested")
    )


def _mapped_to(manager_id: str) -> ColumnElement[bool]:
    return t.technician_profiles.c.manager_id == manager_id


def waiting_requests(conn: Connection, manager_id: str | None) -> list[dict[str, Any]]:
    """Requests waiting for a decision: one row each, with age and the draft's total."""
    d, w, ap = t.drafts.c, t.work_orders.c, t.approvals.c
    req = _requested()
    decided = exists().where(
        ap.draft_id == d.id, ap.version == d.version, ap.canonical_hash == d.canonical_hash,
        ap.superseded.is_(False))
    asked_at = func.coalesce(req.c.at, d.created_at)
    query = (
        select(d.id, d.work_order_id, w.assigned_to, d.body,
               _seconds(func.now() - asked_at).label("age"))
        .select_from(
            t.drafts.join(t.work_orders, w.id == d.work_order_id)
            .join(t.technician_profiles, t.technician_profiles.c.user_id == w.assigned_to)
            .outerjoin(req, and_(req.c.draft_id == cast(d.id, Text), req.c.version == d.version)))
        .where(d.status == DraftStatus.AWAITING_APPROVAL, ~decided)
        .order_by(asked_at, d.id)
    )
    if manager_id is not None:
        query = query.where(_mapped_to(manager_id))
    return [
        {"draft_id": str(r.id), "work_order_id": r.work_order_id, "technician_id": r.assigned_to,
         "age_seconds": max(0, int(r.age)), "total_paise": _body_total(r.body)}
        for r in conn.execute(query)
    ]


def _body_total(body: dict[str, Any]) -> int:
    return sum(int(line.get("amount_paise", 0)) for line in body.get("lines", []))


def decided_since(conn: Connection, manager_id: str, hours: float) -> dict[str, int]:
    ap = t.approvals.c
    rows = conn.execute(
        select(ap.decision, func.count())
        .where(ap.manager_id == manager_id, ap.decided_at >= _ago(hours=hours))
        .group_by(ap.decision)).all()
    counts = {str(decision): int(n) for decision, n in rows}
    return {"approved": counts.get(ApprovalDecision.APPROVED, 0),
            "rejected": counts.get(ApprovalDecision.REJECTED, 0)}


def median_decide_seconds(conn: Connection, manager_id: str, days: int) -> tuple[int | None, int]:
    """Median seconds from the request to the decision, and how many decisions it covers."""
    ap = t.approvals.c
    req = _requested()
    taken = _seconds(ap.decided_at - req.c.at)
    row = conn.execute(
        select(func.percentile_cont(0.5).within_group(taken), func.count())
        .select_from(t.approvals.join(
            req, and_(req.c.draft_id == cast(ap.draft_id, Text), req.c.version == ap.version)))
        .where(ap.manager_id == manager_id, ap.decided_at >= _ago(days=days))).one()
    n = int(row[1])
    return (None if n == 0 else max(0, round(float(row[0])))), n


def authorised_paise(conn: Connection, manager_id: str, days: int) -> int:
    """Billable value of authorisations this manager approved, committed in the window."""
    ol, op, ap = t.operation_lines.c, t.operations.c, t.approvals.c
    total = conn.execute(
        select(func.coalesce(func.sum(ol.qty * ol.unit_price_paise), 0))
        .select_from(
            t.operation_lines.join(t.operations, op.id == ol.operation_id)
            .join(t.approvals, and_(
                ap.draft_id == op.draft_id, ap.version == op.version,
                ap.decision == ApprovalDecision.APPROVED, ap.manager_id == manager_id)))
        .where(ol.billable.is_(True), op.kind == DraftKind.AUTHORISE,
               op.committed_at >= _ago(days=days))).scalar_one()
    return int(total)


def approval_limit(conn: Connection, manager_id: str) -> int | None:
    return _int(conn.execute(select(t.manager_profiles.c.approval_limit_paise).where(
        t.manager_profiles.c.user_id == manager_id)).scalar())


def technicians(conn: Connection, manager_id: str | None) -> list[dict[str, Any]]:
    """Technicians with their jobs, voice state and last activity. Capped at `LIST_LIMIT`."""
    u, tp, w, ls, al = t.users.c, t.technician_profiles.c, t.work_orders.c, \
        t.live_sessions.c, t.audit_log.c
    query = (
        select(u.id, u.name, tp.employee_code, tp.territory, tp.manager_id)
        .select_from(t.users.join(t.technician_profiles, tp.user_id == u.id))
        .where(u.status != UserStatus.DISABLED)
    )
    if manager_id is not None:
        query = query.where(_mapped_to(manager_id))
    people = conn.execute(query.order_by(u.name, u.id)).all()
    ids = [p.id for p in people]
    if not ids:
        return []
    jobs: dict[str, int] = dict(conn.execute(
        select(w.assigned_to, func.count()).where(
            w.assigned_to.in_(ids), w.status.in_(OPEN_JOB_STATUSES)).group_by(w.assigned_to)
    ).all())
    on_call = set(conn.execute(
        select(ls.user_id).where(ls.user_id.in_(ids), ls.closed_at.is_(None))).scalars())
    last = dict(conn.execute(
        select(al.actor, func.max(al.at)).where(al.actor.in_(ids)).group_by(al.actor)).all())
    waiting: dict[str, list[int]] = {}
    for row in waiting_requests(conn, manager_id):
        waiting.setdefault(row["technician_id"], []).append(row["total_paise"])
    rows = []
    for p in people:
        mine = waiting.get(p.id, [])
        rows.append({
            "id": p.id, "name": p.name, "employee_code": p.employee_code,
            "territory": p.territory, "manager_id": p.manager_id,
            "state": ("waiting_on_manager" if mine else "on_call" if p.id in on_call else "idle"),
            "voice_open": p.id in on_call, "open_jobs": int(jobs.get(p.id, 0)),
            "waiting_count": len(mine),
            "waiting_paise": sum(mine) if manager_id is not None else None,
            "last_activity_at": _iso(last.get(p.id)),
        })
    rows.sort(key=lambda r: (r["last_activity_at"] is None, _neg(r["last_activity_at"]), r["id"]))
    return rows[:LIST_LIMIT]


def _neg(iso: str | None) -> float:
    return 0.0 if iso is None else -datetime.fromisoformat(iso).timestamp()


def repeat_repairs(conn: Connection, manager_id: str | None, days: int = 90) -> list[dict]:
    """The same part authorised more than once on the same unit inside the window."""
    ol, op, d, w = t.operation_lines.c, t.operations.c, t.drafts.c, t.work_orders.c
    times = func.count(distinct(op.id))
    last_at = func.max(op.committed_at)
    query: Select = (
        select(
            w.serial_no, ol.part_id, t.parts.c.name.label("part_name"),
            t.clients.c.name.label("client_name"), times.label("times"),
            func.min(op.committed_at).label("first_at"), last_at.label("last_at"),
            func.array_agg(aggregate_order_by(w.id, op.committed_at.desc())).label("orders"))
        .select_from(
            t.operation_lines.join(t.operations, op.id == ol.operation_id)
            .join(t.drafts, d.id == op.draft_id)
            .join(t.work_orders, w.id == d.work_order_id)
            .join(t.parts, t.parts.c.id == ol.part_id)
            .join(t.clients, t.clients.c.id == w.client_id))
        .where(op.kind == DraftKind.AUTHORISE, op.committed_at >= _ago(days=days),
               w.status != WorkOrderStatus.CANCELLED)
        .group_by(w.serial_no, ol.part_id, t.parts.c.name, t.clients.c.name)
        .having(times > 1)
        .order_by(last_at.desc(), w.serial_no, ol.part_id)
        .limit(LIST_LIMIT)
    )
    if manager_id is not None:
        query = query.join(
            t.technician_profiles, t.technician_profiles.c.user_id == w.assigned_to
        ).where(_mapped_to(manager_id))
    now = conn.execute(select(func.now())).scalar_one()
    return [
        {"serial_no": r.serial_no, "part_id": r.part_id, "part_name": r.part_name,
         "client_name": r.client_name, "times": int(r.times), "first_at": r.first_at.isoformat(),
         "last_at": r.last_at.isoformat(), "days_since_last": max(0, (now - r.last_at).days),
         "last_work_order_id": r.orders[0]}
        for r in conn.execute(query)
    ]


def decision_history(conn: Connection, manager_id: str, limit: int = LIST_LIMIT) -> list[dict]:
    """This manager's latest decisions with the note they wrote."""
    ap, d, w, au = t.approvals.c, t.drafts.c, t.work_orders.c, t.audit_log.c
    req = _requested()
    noted = (
        select(au.correlation_id, au.detail["hash"].as_string().label("hash"),
               au.detail["reason"].as_string().label("note"))
        .where(au.action == "approval.decided").subquery("noted"))
    rows = conn.execute(
        select(ap.draft_id, ap.decision, ap.superseded, ap.decided_at, ap.version, d.work_order_id,
               w.assigned_to, t.clients.c.name.label("client_name"),
               t.users.c.name.label("technician_name"), noted.c.note, t.draft_versions.c.body,
               _seconds(ap.decided_at - req.c.at).label("wait"))
        .select_from(
            t.approvals.join(t.drafts, d.id == ap.draft_id)
            .join(t.work_orders, w.id == d.work_order_id)
            .join(t.clients, t.clients.c.id == w.client_id)
            .join(t.users, t.users.c.id == w.assigned_to)
            .outerjoin(t.draft_versions, and_(
                t.draft_versions.c.draft_id == ap.draft_id,
                t.draft_versions.c.version == ap.version))
            .outerjoin(noted, and_(noted.c.correlation_id == cast(ap.draft_id, Text),
                                   noted.c.hash == ap.canonical_hash))
            .outerjoin(req, and_(req.c.draft_id == cast(ap.draft_id, Text),
                                 req.c.version == ap.version)))
        .where(ap.manager_id == manager_id)
        .order_by(ap.decided_at.desc(), ap.id).limit(limit)).all()
    return [
        {"draft_id": str(r.draft_id), "work_order_id": r.work_order_id,
         "client_name": r.client_name, "technician_id": r.assigned_to,
         "technician_name": r.technician_name, "decision": r.decision,
         "note": r.note or "", "superseded": bool(r.superseded),
         "decided_at": r.decided_at.isoformat(),
         "wait_seconds": None if r.wait is None else max(0, int(r.wait)),
         "total_paise": _body_total(r.body) if r.body else 0}
        for r in rows
    ]


def jobs_by_state(conn: Connection) -> dict[str, int]:
    """Every work order is counted once, so the states add up to the total."""
    w, d = t.work_orders.c, t.drafts.c
    ap, c = t.approvals.c, t.confirmations.c
    # A decision does not change the coarse draft status. Match the exact revision,
    # as derive_phase does, instead of counting an answered request as still waiting.
    decided = exists().where(
        ap.draft_id == d.id, ap.version == d.version,
        ap.canonical_hash == d.canonical_hash, ap.superseded.is_(False))
    window = exists().where(
        c.draft_id == d.id, c.version == d.version,
        c.canonical_hash == d.canonical_hash, c.closed.is_(False),
        c.accepted_at.is_(None), c.expires_at > func.now())
    rank = case(
        (d.status == DraftStatus.COMMITTED, 0),
        (window, 3),
        (and_(d.status == DraftStatus.AWAITING_APPROVAL, ~decided), 2), else_=1)
    # Only the newest non-closed draft governs the job, just as current_draft does.
    ranked = (select(d.work_order_id, rank.label("rank"),
                     func.row_number().over(
                         partition_by=d.work_order_id,
                         order_by=(d.created_at.desc(), d.id.desc())).label("position"))
              .where(d.status.not_in(tuple(CLOSED_STATUSES))).subquery("ranked"))
    live = select(ranked.c.work_order_id, ranked.c.rank).where(
        ranked.c.position == 1).subquery("live")
    out = dict.fromkeys(
        ("open_pool", "open", "drafting", "waiting_on_manager", "waiting_for_confirmation",
         "authorised", "completion_review", "completed", "cancelled"), 0)
    for status, n in conn.execute(
            select(w.status, func.count()).where(w.status != WorkOrderStatus.OPEN)
            .group_by(w.status)):
        out[str(status)] = int(n)
    names = {0: "open", 1: "drafting", 2: "waiting_on_manager", 3: "waiting_for_confirmation"}
    for unassigned, stage, n in conn.execute(
            select(w.assigned_to.is_(None), live.c.rank, func.count())
            .select_from(t.work_orders.outerjoin(live, live.c.work_order_id == w.id))
            .where(w.status == WorkOrderStatus.OPEN)
            .group_by(w.assigned_to.is_(None), live.c.rank)):
        out["open_pool" if unassigned else names[int(stage or 0)]] += int(n)
    out["total"] = sum(out.values())
    return out


def open_pool(conn: Connection) -> dict[str, Any]:
    w = t.work_orders.c
    n, oldest = conn.execute(
        select(func.count(), _seconds(func.now() - func.min(w.created_at)))
        .where(w.assigned_to.is_(None), w.status == WorkOrderStatus.OPEN)).one()
    return {"count": int(n), "oldest_seconds": None if not n else max(0, int(oldest))}


def erp_sync(conn: Connection) -> dict[str, Any]:
    o = t.outbox.c
    counts = {str(s): int(n) for s, n in conn.execute(
        select(o.status, func.count()).group_by(o.status))}
    oldest, last = conn.execute(
        select(_seconds(func.now() - func.min(o.created_at).filter(
                   o.status == OutboxStatus.PENDING)),
               func.max(o.synced_at))).one()
    failures = conn.execute(
        select(o.work_order_id, o.kind, o.attempts, o.last_error, o.created_at)
        .where(o.status == OutboxStatus.FAILED).order_by(o.created_at.desc(), o.id.desc())
        .limit(5)).all()
    return {
        "pending": counts.get(OutboxStatus.PENDING, 0),
        "failed": counts.get(OutboxStatus.FAILED, 0),
        "synced": counts.get(OutboxStatus.SYNCED, 0),
        "oldest_pending_seconds": None if oldest is None else max(0, int(oldest)),
        "last_synced_at": _iso(last),
        "failures": [
            {"work_order_id": f.work_order_id, "kind": f.kind, "attempts": f.attempts,
             "last_error": None if f.last_error is None else f.last_error[:200],
             "created_at": f.created_at.isoformat()} for f in failures],
    }


def voice_health(conn: Connection) -> dict[str, Any]:
    """Sessions come from `live_sessions`; reply time from the saved `latency.sample` rows.
    A reconnect is a session that started within two minutes of the same user's previous one
    closing, which is what a dropped socket or a replaced session looks like."""
    s, al = t.live_sessions.c, t.audit_log.c
    opened = conn.execute(select(func.count()).where(s.closed_at.is_(None))).scalar_one()
    prev_closed = func.lag(s.closed_at).over(partition_by=s.user_id, order_by=s.epoch)
    ordered = select(s.started_at, prev_closed.label("prev_closed")).subquery("ordered")
    recent = ordered.c.started_at >= _ago(hours=24)
    started, reconnects = conn.execute(
        select(func.count(), func.count().filter(
            ordered.c.prev_closed.is_not(None),
            ordered.c.started_at - ordered.c.prev_closed <= RECONNECT_GAP))
        .where(recent)).one()
    ms = al.detail["ms"].as_float()
    n, p50, p90 = conn.execute(
        select(func.count(), func.percentile_cont(0.5).within_group(ms),
               func.percentile_cont(0.9).within_group(ms))
        .where(al.action == "latency.sample", al.at >= _ago(hours=24))).one()
    return {
        "open_sessions": int(opened), "sessions_24h": int(started),
        "reconnects_24h": int(reconnects),
        "reply_latency_24h": {
            "samples": int(n), "p50_ms": None if not n else round(float(p50)),
            "p90_ms": None if not n else round(float(p90))},
    }


def stock_risk(conn: Connection) -> list[dict[str, Any]]:
    """Stock that cannot serve the largest request one repair may make (`parts.max_qty`).
    This is not a reorder level: none is stored."""
    i, p, wh = t.inventory.c, t.parts.c, t.warehouses.c
    available = i.on_hand - i.reserved
    rows = conn.execute(
        select(i.warehouse_id, wh.name.label("warehouse_name"), i.part_id,
               p.name.label("part_name"), p.unit, i.on_hand, i.reserved,
               available.label("available"), p.max_qty)
        .select_from(t.inventory.join(t.parts, p.id == i.part_id)
                     .join(t.warehouses, wh.id == i.warehouse_id))
        .where(available < p.max_qty)
        .order_by(available, i.warehouse_id, i.part_id).limit(LIST_LIMIT)).all()
    return [
        {"warehouse_id": r.warehouse_id, "warehouse_name": r.warehouse_name,
         "part_id": r.part_id, "part_name": r.part_name, "unit": r.unit,
         "on_hand": int(r.on_hand), "reserved": int(r.reserved), "available": int(r.available),
         "max_qty": int(r.max_qty), "status": STOCK_OUT if r.available <= 0 else STOCK_LOW}
        for r in rows
    ]


def cancellations(conn: Connection, days: int) -> dict[str, int]:
    f, c = t.cancellation_fyis.c, t.credit_notes.c
    n, released = conn.execute(
        select(func.count(), func.coalesce(func.sum(f.released_paise), 0))
        .where(f.committed_at >= _ago(days=days))).one()
    notes, amount = conn.execute(
        select(func.count(), func.coalesce(func.sum(c.amount_paise), 0))
        .where(c.created_at >= _ago(days=days))).one()
    return {"count": int(n), "released_paise": int(released), "credit_notes": int(notes),
            "credit_note_paise": int(amount)}


def value_by_client(conn: Connection, days: int) -> list[dict[str, Any]]:
    """Billable value of authorisations committed in the window, per client."""
    ol, op, d, w, c = (t.operation_lines.c, t.operations.c, t.drafts.c, t.work_orders.c,
                       t.clients.c)
    value = func.sum(ol.qty * ol.unit_price_paise).filter(ol.billable.is_(True))
    rows = conn.execute(
        select(c.id, c.name, c.preapproval_cap_paise, func.count(distinct(op.id)).label("jobs"),
               func.coalesce(value, 0).label("value"))
        .select_from(
            t.operation_lines.join(t.operations, op.id == ol.operation_id)
            .join(t.drafts, d.id == op.draft_id).join(t.work_orders, w.id == d.work_order_id)
            .join(t.clients, c.id == w.client_id))
        .where(op.kind == DraftKind.AUTHORISE, op.committed_at >= _ago(days=days))
        .group_by(c.id, c.name, c.preapproval_cap_paise)
        .order_by(func.coalesce(value, 0).desc(), c.id).limit(LIST_LIMIT)).all()
    return [{"client_id": r.id, "client_name": r.name, "jobs": int(r.jobs),
             "authorised_paise": int(r.value), "visit_cap_paise": int(r.preapproval_cap_paise)}
            for r in rows]


def team_health(conn: Connection) -> dict[str, Any]:
    u = t.users.c
    by_status = {str(s): int(n) for s, n in conn.execute(
        select(u.status, func.count()).group_by(u.status))}
    never, recent, last = conn.execute(
        select(func.count().filter(u.status != UserStatus.DISABLED, u.last_login_at.is_(None)),
               func.count().filter(u.last_login_at >= _ago(days=7)),
               func.max(u.last_login_at))).one()
    return {"active": by_status.get(UserStatus.ACTIVE, 0),
            "invited": by_status.get(UserStatus.INVITED, 0),
            "disabled": by_status.get(UserStatus.DISABLED, 0),
            "never_signed_in": int(never), "signed_in_7d": int(recent),
            "last_sign_in_at": _iso(last)}
