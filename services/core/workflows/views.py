"""Read models for the REST API: job list and draft view. Read only, no locks."""
from __future__ import annotations

import uuid

from sqlalchemy import Connection, text

from services.core.db.repo import store
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import ApprovalView, DraftView, JobSummary
from services.core.domain.state.gate import allowed_tools
from services.core.domain.vocab import READ_ALL_ROLES


def list_jobs(conn: Connection, user: store.User) -> list[JobSummary]:
    """A technician sees assigned jobs. Managers and ops see every job."""
    rows = conn.execute(
        text("SELECT w.id, w.status, w.client_id, c.name AS client_name, w.serial_no,"
             " w.assigned_to FROM work_orders w JOIN clients c ON c.id = w.client_id"
             " WHERE (:all OR w.assigned_to = :u) ORDER BY w.id"),
        {"all": user.role in READ_ALL_ROLES, "u": user.id},
    ).all()
    jobs = []
    for r in rows:
        draft = store.current_draft(conn, r.id)
        jobs.append(JobSummary(
            work_order_id=r.id, status=r.status, client_id=r.client_id,
            client_name=r.client_name, serial_no=r.serial_no, assigned_to=r.assigned_to,
            draft_id=draft.id if draft else None,
            draft_version=draft.state.version if draft else None,
            phase=store.phase_of(conn, draft).value,
        ))
    return jobs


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
    approvals = [
        ApprovalView(version=r.version, canonical_hash=r.canonical_hash, decision=r.decision,
                     superseded=r.superseded, manager_id=r.manager_id,
                     decided_at=r.decided_at.isoformat())
        for r in conn.execute(
            text("SELECT version, canonical_hash, decision, superseded, manager_id, decided_at"
                 " FROM approvals WHERE draft_id = CAST(:d AS uuid) ORDER BY decided_at, id"),
            {"d": draft.id})
    ]
    return DraftView(
        draft_id=draft.id, work_order_id=draft.work_order_id, kind=draft.kind,
        status=draft.state.status, phase=phase.value, version=draft.state.version,
        canonical_hash=draft.state.canonical_hash, lines=draft.body.lines,
        notes=draft.body.notes, total_paise=sum(ln.amount_paise for ln in draft.body.lines),
        approvals=approvals, allowed_tools=allowed_tools(phase),
    )
