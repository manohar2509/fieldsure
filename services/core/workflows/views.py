"""Read models for the REST API: job list and draft view. Read only, no locks."""

from __future__ import annotations

import uuid

from sqlalchemy import Connection, func, select

from services.core.db.repo import dispatch as dispatch_repo
from services.core.db.repo import invoices as invoices_repo
from services.core.db.repo import procurement as procurement_repo
from services.core.db.repo import store
from services.core.db.tables import approvals, clients, confirmations, work_orders
from services.core.domain import job_detail
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import (
    ApprovalView,
    ConfirmationView,
    DraftLineView,
    DraftView,
    JobSummary,
)
from services.core.domain.state.gate import allowed_tools
from services.core.domain.state.phase import Phase
from services.core.domain.vocab import READ_ALL_ROLES, Role
from services.core.workflows import validation


def list_jobs(conn: Connection, user: store.User) -> list[JobSummary]:
    """A technician sees assigned jobs. Managers and ops see every job."""
    w = work_orders.c
    query = (
        select(
            w.id,
            w.status,
            w.client_id,
            clients.c.name.label("client_name"),
            w.serial_no,
            w.assigned_to,
        )
        .select_from(work_orders.join(clients, clients.c.id == w.client_id))
        .order_by(w.id)
    )
    if user.role not in READ_ALL_ROLES:
        query = query.where(w.assigned_to == user.id)
    jobs = []
    rows = conn.execute(query).all()
    details = dispatch_repo.job_details(conn, [r.id for r in rows])
    waiting = procurement_repo.waiting_work_orders(conn, [r.id for r in rows])
    for r in rows:
        draft = store.current_draft(conn, r.id)
        d = details.get(r.id, {})
        jobs.append(
            JobSummary(
                work_order_id=r.id,
                status=r.status,
                client_id=r.client_id,
                client_name=r.client_name,
                serial_no=r.serial_no,
                assigned_to=r.assigned_to,
                draft_id=draft.id if draft else None,
                draft_version=draft.state.version if draft else None,
                phase=store.phase_of(conn, draft).value,
                priority=d.get("priority", "normal"),
                symptom=d.get("symptom"),
                site_name=d.get("site_name"),
                site_address=d.get("site_address"),
                contact_name=d.get("contact_name"),
                contact_phone=d.get("contact_phone"),
                scheduled_from=job_detail.iso(d.get("scheduled_from")),
                scheduled_to=job_detail.iso(d.get("scheduled_to")),
                sla_due_at=job_detail.iso(d.get("sla_due_at")),
                waiting_for_part=r.id in waiting,
                invoice=invoices_repo.view_for(conn, r.id, r.status),
            )
        )
    return jobs


# Ops never receives a manager's note (CR26, CR29).
NOTE_READERS = {Role.TECHNICIAN.value, Role.MANAGER.value}


def _not_found() -> ToolError:
    # Same answer for "no such draft" and "not yours", so ids cannot be probed.
    return ToolError(code=ErrorCode.NOT_ASSIGNED, message="No such draft for you")


def draft_view(conn: Connection, user_id: str, draft_id: str) -> DraftView | ToolError:
    try:
        uuid.UUID(draft_id)
    except ValueError:
        return _not_found()
    draft = store.load_draft(conn, draft_id)
    user = store.get_user(conn, user_id)
    wo = store.get_work_order(conn, draft.work_order_id) if draft else None
    if draft is None or not store.can_access(user, wo):
        return _not_found()
    phase = store.phase_of(conn, draft)
    a = approvals.c
    sees_note = user is not None and user.role in NOTE_READERS
    approval_views = [
        ApprovalView(
            version=r.version,
            canonical_hash=r.canonical_hash,
            decision=r.decision,
            superseded=r.superseded,
            manager_id=r.manager_id,
            decided_at=r.decided_at.isoformat(),
            note=r.note if sees_note else None,
        )
        for r in conn.execute(
            select(
                a.version, a.canonical_hash, a.decision, a.superseded, a.manager_id, a.decided_at,
                a.note,
            )
            .where(a.draft_id == draft.id)
            .order_by(a.decided_at, a.id)
        )
    ]
    window = (
        conn.execute(
            select(confirmations).where(
                confirmations.c.draft_id == draft.id,
                confirmations.c.closed.is_(False),
                confirmations.c.expires_at > func.now(),
            )
        )
        .mappings()
        .first()
    )
    confirmation = (
        {
            "state": "armed" if window["armed_at"] else "opened",
            "readback_text": window["readback_text"],
            "expires_at": window["expires_at"].isoformat(),
            "version": window["version"],
            "canonical_hash": window["canonical_hash"],
        }
        if window
        else None
    )
    catalogue = store.load_line_catalogue(conn)
    assert wo is not None
    findings = []
    if phase not in (Phase.COMMITTED, Phase.CLOSED):
        # The rule results for this exact draft: they say whether a manager is needed.
        findings = validation.evaluated(conn, wo, draft)[1].findings
    source_op, reservations, estimate = store.reservation_summary(conn, wo.id)
    return DraftView(
        draft_id=draft.id,
        work_order_id=draft.work_order_id,
        kind=draft.kind,
        status=draft.state.status,
        phase=phase.value,
        version=draft.state.version,
        canonical_hash=draft.state.canonical_hash,
        lines=[
            DraftLineView(
                **ln.model_dump(), name=catalogue[ln.part_id].name, unit=catalogue[ln.part_id].unit
            )
            for ln in draft.body.lines
        ],
        notes=draft.body.notes,
        total_paise=sum(ln.amount_paise for ln in draft.body.lines),
        findings=findings,
        confirmation=ConfirmationView(**confirmation) if confirmation else None,
        approvals=approval_views,
        allowed_tools=allowed_tools(phase, draft.kind),
        work_order_version=wo.version,
        source_operation_id=source_op,
        reservation_lines=reservations,
        estimate_paise=estimate,
        cancellation=draft.body.cancellation,
        remaining_total_paise=(
            draft.body.cancellation.remaining_total_paise if draft.body.cancellation else None
        ),
    )
