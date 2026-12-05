"""Request and decide exact-version manager approvals."""

from sqlalchemy import insert, select, update

from services.core.db.repo import actions, audit, bus, store
from services.core.db.tables import approvals, drafts, manager_profiles, technician_profiles
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.events import Event
from services.core.domain.results import ApprovalReply
from services.core.domain.state.gate import allowed_tools
from services.core.domain.vocab import DraftStatus, Role
from services.core.workflows import validation
from services.core.workflows.jobs import not_assigned

NOTE_MAX = 200  # a manager's note, as long as the request allows (CR29)


def decision_row(conn, draft):
    a = approvals.c
    return (
        conn.execute(
            select(approvals).where(
                a.draft_id == draft.id,
                a.version == draft.state.version,
                a.canonical_hash == draft.state.canonical_hash,
                a.superseded.is_(False),
            )
        )
        .mappings()
        .first()
    )


def require_approval(conn, draft, result):
    row = decision_row(conn, draft)
    if result.needs_manager and (row is None or row["decision"] != "approved"):
        return ToolError(
            code=ErrorCode.APPROVAL_REQUIRED, message="This exact draft needs manager approval"
        )
    return None


def request_approval(conn, actor_id, work_order_id, request, fences):
    loaded = validation.target(
        conn, actor_id, work_order_id, request.ctx, fences, "request_approval"
    )
    if isinstance(loaded, ToolError):
        return loaded
    wo, draft, phase = loaded
    _, result, _ = validation.evaluated(conn, wo, draft)
    error = validation.blocker(result)
    if error:
        return error
    if result.canonical_hash != draft.state.canonical_hash:
        return ToolError(
            code=ErrorCode.APPROVAL_MISMATCH, message="Pricing changed. Patch and review the draft"
        )
    if not result.needs_manager or decision_row(conn, draft):
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE, message="Change the draft before requesting approval"
        )
    already = draft.state.status == DraftStatus.AWAITING_APPROVAL
    reasons = [f for f in result.findings if f.severity == "warn"]
    if not already:
        audit.record(
            conn,
            draft.id,
            actor_id,
            "approval.requested",
            {
                "draft_id": draft.id,
                "version": draft.state.version,
                "hash": draft.state.canonical_hash,
            },
        )
        conn.execute(
            update(drafts)
            .where(drafts.c.id == draft.id)
            .values(status=DraftStatus.AWAITING_APPROVAL)
        )
        actions.record(
            conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.HUMAN,
            draft_id=draft.id, version=draft.state.version,
            summary=("Asked the manager to approve version "
                     f"{draft.state.version}" + (" because " + " and ".join(
                         sorted({f.message for f in reasons})[:2]) if reasons else "")))
        bus.publish(
            conn,
            Event.APPROVAL_REQUESTED,
            work_order_id=wo.id,
            draft_id=draft.id,
            version=draft.state.version,
            correlation_id=draft.id,
            data={
                "hash": result.canonical_hash,
                "total_paise": result.total_paise,
                "technician_id": actor_id,
                "reasons": [
                    {"rule": f.rule.value, "code": f.code.value, "message": f.message}
                    for f in reasons
                ],
            },
        )
    phase = store.phase_of(conn, store.load_draft(conn, draft.id))
    return ApprovalReply(
        version=draft.state.version,
        canonical_hash=draft.state.canonical_hash,
        reasons=reasons,
        already_requested=already,
        phase=phase.value,
        allowed_tools=allowed_tools(phase),
    )


def decide(conn, actor_id, draft_id, request):
    user = store.get_user(conn, actor_id)
    if user is None or user.role != Role.MANAGER:
        return ToolError(code=ErrorCode.FORBIDDEN, message="Only a manager can approve")
    found = store.load_draft(conn, draft_id)
    if found is None:
        return not_assigned()
    wo = store.lock_work_order(conn, found.work_order_id)
    draft = store.load_draft(conn, draft_id, lock=True)
    if draft is None or wo is None or wo.assigned_to is None:
        return not_assigned()
    tech_manager_id = conn.execute(
        select(technician_profiles.c.manager_id).where(
            technician_profiles.c.user_id == wo.assigned_to
        )
    ).scalar()
    if tech_manager_id is not None and tech_manager_id != actor_id:
        return ToolError(
            code=ErrorCode.FORBIDDEN, message="This technician reports to another manager"
        )
    if draft.state.version != request.version:
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=draft.state.version,
            message="The draft changed",
        )
    if draft.state.canonical_hash != request.hash:
        return ToolError(code=ErrorCode.APPROVAL_MISMATCH, message="The draft hash changed")
    previous = decision_row(conn, draft)
    if previous and previous["decision"] != request.decision:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="This version was already decided")
    if draft.state.status != DraftStatus.AWAITING_APPROVAL:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE, message="This draft is not waiting for approval"
        )
    if not previous:
        _, result, _ = validation.evaluated(
            conn, wo, draft, validation.snapshot(conn, wo, lock=True)
        )
        if request.decision == "approved":
            approval_limit = conn.execute(
                select(manager_profiles.c.approval_limit_paise).where(
                    manager_profiles.c.user_id == actor_id
                )
            ).scalar()
            total_paise = sum(line.amount_paise for line in draft.body.lines)
            if approval_limit is not None and total_paise > approval_limit:
                return ToolError(
                    code=ErrorCode.FORBIDDEN,
                    message="Repair total exceeds your approval limit",
                )
            error = validation.blocker(result)
            if error:
                return error
            if result.canonical_hash != request.hash:
                return ToolError(code=ErrorCode.APPROVAL_MISMATCH, message="Pricing changed")
        conn.execute(
            insert(approvals).values(
                draft_id=draft.id,
                version=request.version,
                canonical_hash=request.hash,
                manager_id=actor_id,
                decision=request.decision,
                note=(request.note or "").strip()[:NOTE_MAX] or None,
            )
        )
        detail = {
            "decision": request.decision,
            "reason": request.note or "",
            "manager_id": actor_id,
            "hash": request.hash,
        }
        audit.record(conn, draft.id, actor_id, "approval.decided", detail)
        said = "approved" if request.decision == "approved" else "said no to"
        actions.record(
            conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.HUMAN,
            draft_id=draft.id, version=request.version,
            summary=f"The manager {said} version {request.version}")
        bus.publish(
            conn,
            Event.APPROVAL_DECIDED,
            work_order_id=wo.id,
            draft_id=draft.id,
            version=request.version,
            correlation_id=draft.id,
            data=detail,
        )
    phase = store.phase_of(conn, draft)
    return {
        "ok": True,
        "draft_id": draft.id,
        "version": request.version,
        "canonical_hash": request.hash,
        "decision": request.decision,
        "phase": phase.value,
        "allowed_tools": allowed_tools(phase),
    }
