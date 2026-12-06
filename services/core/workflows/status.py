"""Receipt, pending approval and operation status views."""

from sqlalchemy import func, select

from services.core.db.repo import dispatch as dispatch_repo
from services.core.db.repo import invoices as invoices_repo
from services.core.db.repo import store
from services.core.db.tables import (
    audit_log,
    cancellation_fyis,
    clients,
    confirmations,
    drafts,
    operations,
    outbox,
    technician_profiles,
    warehouses,
    work_orders,
)
from services.core.domain.contracts import ErrorCode, Receipt, ToolError
from services.core.domain.operations import operation_id_for
from services.core.domain.results import (
    ApprovalItem,
    ApprovalLineView,
    CancellationFyi,
    CapsView,
    ERPView,
    OperationStatus,
    PendingApprovals,
    ReceiptView,
)
from services.core.domain.rules.evaluate import evaluate
from services.core.domain.state.fences import check_fences
from services.core.domain.state.gate import allowed_tools
from services.core.domain.vocab import DraftKind, DraftStatus, Role
from services.core.workflows import approvals, validation, views
from services.core.workflows.jobs import not_assigned


def receipt_view(conn, actor_id, operation_id):
    row = conn.execute(select(operations).where(operations.c.id == operation_id)).mappings().first()
    draft = store.load_draft(conn, str(row["draft_id"])) if row else None
    wo = store.get_work_order(conn, draft.work_order_id) if draft else None
    if wo is None or draft is None or not store.can_access(store.get_user(conn, actor_id), wo):
        return not_assigned()
    sync = (
        conn.execute(select(outbox).where(outbox.c.event_id == f"{operation_id}:{row['kind']}"))
        .mappings()
        .first()
    )
    if sync is None:
        # Seeded historical repairs are evidence for repeat-repair rules, not M2 receipts.
        return not_assigned()
    receipt = Receipt.model_validate(row["receipt"])
    receipt.erp_status = sync["status"]
    outcome = {
        DraftKind.CANCEL: "LINES_CANCELLED",
        DraftKind.COMPLETE: "REPAIR_COMPLETED",
        DraftKind.CREDIT_NOTE: "CREDIT_NOTE_ISSUED",
    }.get(row["kind"], "REPAIR_AUTHORISED")
    return ReceiptView(
        work_order_id=wo.id,
        draft_id=draft.id,
        outcome=outcome,
        committed_at=row["committed_at"].isoformat(),
        receipt=receipt,
        invoice=(invoices_repo.view_for(conn, wo.id, wo.status)
                 if row["kind"] == DraftKind.COMPLETE else None),
        erp=ERPView(
            **{
                "status": sync["status"],
                "event_id": sync["event_id"],
                "erp_ref": sync["erp_ref"],
                "attempts": sync["attempts"],
                "last_error": sync["last_error"],
                "synced_at": sync["synced_at"].isoformat() if sync["synced_at"] else None,
            }
        ),
    )


def pending(conn, actor_id):
    user = store.get_user(conn, actor_id)
    if user is None or user.role != Role.MANAGER:
        return ToolError(
            code=ErrorCode.FORBIDDEN, message="Only managers can see approvals"
        )
    items = []
    for row in conn.execute(
        select(drafts.c.id, drafts.c.created_at)
        .where(drafts.c.status == DraftStatus.AWAITING_APPROVAL)
        .order_by(drafts.c.created_at, drafts.c.id)
    ):
        draft = store.load_draft(conn, str(row.id))
        if draft is None:
            continue
        if approvals.decision_row(conn, draft):
            continue
        wo = store.get_work_order(conn, draft.work_order_id)
        if wo is None or wo.assigned_to is None:
            continue
        tech_manager_id = conn.execute(
            select(technician_profiles.c.manager_id).where(
                technician_profiles.c.user_id == wo.assigned_to
            )
        ).scalar()
        if tech_manager_id is not None and tech_manager_id != actor_id:
            continue
        snap = validation.snapshot(conn, wo)
        findings = evaluate(draft.body, snap)
        view = views.draft_view(conn, actor_id, draft.id)
        if isinstance(view, ToolError):
            return view
        kinds = dict(
            conn.execute(
                select(warehouses.c.id, warehouses.c.kind).where(
                    warehouses.c.id.in_([ln.warehouse_id for ln in view.lines if ln.warehouse_id])
                )
            ).all()
        )
        total_paise = sum(line.amount_paise for line in draft.body.lines)
        detail = dispatch_repo.job_details(conn, [wo.id]).get(wo.id, {})
        cap_values = validation.caps(snap)
        counted = cap_values["committed_paise"] + total_paise
        requested_at = conn.execute(
            select(audit_log.c.at)
            .where(
                audit_log.c.action == "approval.requested",
                audit_log.c.detail["draft_id"].astext == draft.id,
                audit_log.c.detail["version"].as_integer() == draft.state.version,
            )
            .order_by(audit_log.c.at)
            .limit(1)
        ).scalar()
        items.append(
            ApprovalItem(
                draft_id=draft.id,
                work_order_id=wo.id,
                version=draft.state.version,
                canonical_hash=draft.state.canonical_hash,
                technician_id=wo.assigned_to,
                client_name=store.client_summary(conn, wo.client_id)[0],
                serial_no=wo.serial_no,
                symptom=detail.get("symptom"),
                site_name=detail.get("site_name"),
                requested_at=(requested_at or row.created_at).isoformat(),
                reasons=[f for f in findings if f.severity == "warn"],
                lines=[
                    ApprovalLineView(
                        **line.model_dump(), warehouse_kind=kinds.get(line.warehouse_id or "")
                    )
                    for line in view.lines
                ],
                total_paise=total_paise,
                procurement_cost_paise=sum(
                    ln.qty * snap.part_cost_paise.get(ln.part_id, 0)
                    for ln in draft.body.lines
                    if snap.sources.get(ln.warehouse_id or "") == "procurement"
                ),
                caps=CapsView(
                    **cap_values,
                    over_tech_paise=max(0, counted - cap_values["tech_cap_paise"]),
                    over_client_paise=max(0, counted - cap_values["client_cap_paise"]),
                ),
            )
        )
    cancellations = [
        CancellationFyi(
            operation_id=r.operation_id,
            original_operation_id=r.original_operation_id,
            work_order_id=r.work_order_id,
            client_name=r.client_name,
            serial_no=r.serial_no,
            reason=r.reason,
            released_paise=r.released_paise,
            remaining_total_paise=r.remaining_total_paise,
            committed_at=r.committed_at.isoformat(),
        )
        for r in conn.execute(
            select(
                cancellation_fyis.c.operation_id,
                cancellation_fyis.c.original_operation_id,
                cancellation_fyis.c.work_order_id,
                clients.c.name.label("client_name"),
                work_orders.c.serial_no,
                cancellation_fyis.c.reason,
                cancellation_fyis.c.released_paise,
                cancellation_fyis.c.remaining_total_paise,
                cancellation_fyis.c.committed_at,
            )
            .select_from(
                cancellation_fyis.join(
                    work_orders, work_orders.c.id == cancellation_fyis.c.work_order_id
                ).join(clients, clients.c.id == work_orders.c.client_id)
            )
            .order_by(
                cancellation_fyis.c.committed_at.desc(),
                cancellation_fyis.c.operation_id.desc(),
            )
        )
    ]
    return PendingApprovals(
        items=sorted(items, key=lambda item: (item.requested_at, item.draft_id)),
        cancellations=cancellations,
    )


def get_operation_status(conn, actor_id, work_order_id, request, fences):
    error = check_fences(fences, actor_id, request.ctx)
    if error:
        return error
    wo = store.get_work_order(conn, work_order_id)
    if wo is None or not store.can_access(store.get_user(conn, actor_id), wo):
        return not_assigned()
    draft = (
        store.load_draft(conn, request.operation_id.removeprefix("OP-"))
        if request.operation_id
        else store.current_draft(conn, wo.id)
    )
    phase = store.phase_of(conn, draft)
    if draft is None:
        if request.operation_id:
            return not_assigned()
        return OperationStatus(
            operation_id=None,
            draft_id=None,
            version=None,
            phase=phase.value,
            approval="none",
            window=None,
            receipt=None,
            outcome=None,
            erp_status=None,
            allowed_tools=allowed_tools(phase),
        )
    if draft.work_order_id != wo.id or (
        request.operation_id and request.operation_id != operation_id_for(draft.id)
    ):
        return not_assigned()
    operation_id = operation_id_for(draft.id)
    receipt = receipt_view(conn, actor_id, operation_id)
    decision = approvals.decision_row(conn, draft)
    approval = (
        decision["decision"]
        if decision
        else ("pending" if draft.state.status == DraftStatus.AWAITING_APPROVAL else "none")
    )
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
    return OperationStatus(
        operation_id=operation_id,
        draft_id=draft.id,
        version=draft.state.version,
        phase=phase.value,
        approval=approval,
        window={
            "state": "armed" if window["armed_at"] else "opened",
            "expires_at": window["expires_at"].isoformat(),
        }
        if window
        else None,
        receipt=receipt.receipt if isinstance(receipt, ReceiptView) else None,
        outcome=receipt.outcome if isinstance(receipt, ReceiptView) else None,
        erp_status=receipt.erp.status if isinstance(receipt, ReceiptView) else None,
        allowed_tools=allowed_tools(phase, draft.kind),
    )
