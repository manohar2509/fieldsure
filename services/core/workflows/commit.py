"""One-transaction authorisation, consumed confirmation, receipt and durable outbox."""

from datetime import UTC, datetime
from typing import NoReturn

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import DBAPIError

from services.core.db.repo import actions, audit, bus, store
from services.core.db.repo import invoices as invoices_repo
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import (
    approvals as approvals_table,
)
from services.core.db.tables import (
    cancellation_allocations,
    cancellation_fyis,
    completions,
    confirmations,
    credit_notes,
    drafts,
    inventory,
    live_sessions,
    operation_lines,
    operations,
    outbox,
    parts,
    rate_cards,
    reservation_lines,
    warehouses,
    work_orders,
)
from services.core.domain import invoice as invoice_domain
from services.core.domain import procurement
from services.core.domain.cancellation import (
    CancellationSelection as PolicySelection,
)
from services.core.domain.cancellation import evaluate_cancellation
from services.core.domain.contracts import ErrorCode, Receipt, ToolContext, ToolError
from services.core.domain.events import Event
from services.core.domain.operations import operation_id_for
from services.core.domain.results import CommitReply, ConfirmRequest
from services.core.domain.state.fences import check_fences
from services.core.domain.vocab import (
    DraftKind,
    DraftStatus,
    Fulfilment,
    OutboxKind,
    OutboxStatus,
    Role,
    WorkOrderStatus,
)
from services.core.workflows import approvals, completion, confirmation, validation
from services.core.workflows.jobs import not_assigned


class Refused(Exception):
    def __init__(self, error):
        self.error = error


def refuse(code, message) -> NoReturn:
    raise Refused(ToolError(code=code, message=message))


def _commit(conn, actor_id, request: ConfirmRequest):
    # Read only to locate lock keys. Every authority check happens again under locks.
    found = store.load_draft(conn, request.draft_id)
    if found is None:
        raise Refused(not_assigned())
    session = None
    # Tap also takes the active-session lock before the work order, serializing reconnects.
    PgFences(conn).active_session(actor_id)
    if request.channel != "tap":
        if request.session_id is None or request.turn is None:
            refuse(ErrorCode.STALE_SESSION, "Voice confirmation needs its session and turn")
        fences = PgFences(conn)
        error = check_fences(
            fences, actor_id, ToolContext(session_id=request.session_id, turn_id=request.turn)
        )
        if error:
            raise Refused(error)
        session = (
            conn.execute(
                select(live_sessions)
                .where(live_sessions.c.id == request.session_id)
                .with_for_update(read=True)
            )
            .mappings()
            .one()
        )
    wo = store.lock_work_order(conn, found.work_order_id)
    user = store.get_user(conn, actor_id)
    if wo is None or user is None or not store.can_access(user, wo) or user.role != Role.TECHNICIAN:
        raise Refused(not_assigned())
    draft = store.load_draft(conn, request.draft_id, lock=True)
    if draft is None:
        raise Refused(not_assigned())
    operation_id = operation_id_for(draft.id)
    prior = (
        conn.execute(select(operations).where(operations.c.id == operation_id)).mappings().first()
    )
    if prior:
        if request.hash is not None and request.hash != draft.state.canonical_hash:
            refuse(
                ErrorCode.OPERATION_CONFLICT, "This operation already committed a different hash"
            )
        if request.nonce is not None:
            old = (
                conn.execute(select(confirmations).where(confirmations.c.nonce == request.nonce))
                .mappings()
                .first()
            )
            if (
                old is None
                or old["draft_id"] != draft.id
                or old["actor_id"] != actor_id
                or old["canonical_hash"] != draft.state.canonical_hash
            ):
                refuse(ErrorCode.OPERATION_CONFLICT, "This operation has a different confirmation")
        if request.version != prior["version"]:
            refuse(ErrorCode.STALE_VERSION, "This operation has a different version")
        outcome = {
            DraftKind.CANCEL: "LINES_CANCELLED",
            DraftKind.COMPLETE: "REPAIR_COMPLETED",
            DraftKind.CREDIT_NOTE: "CREDIT_NOTE_ISSUED",
        }.get(prior["kind"], "REPAIR_AUTHORISED")
        return CommitReply(
            replayed=True, outcome=outcome, receipt=Receipt.model_validate(prior["receipt"])
        )
    if draft.kind == DraftKind.CANCEL:
        return _commit_cancellation(conn, actor_id, request, session, wo, draft, operation_id)
    if draft.kind == DraftKind.COMPLETE:
        return _commit_completion(conn, actor_id, request, session, wo, draft, operation_id)
    if draft.kind == DraftKind.CREDIT_NOTE:
        return _commit_credit_note(conn, actor_id, request, session, wo, draft, operation_id)
    if wo.status != WorkOrderStatus.OPEN or draft.kind != DraftKind.AUTHORISE:
        refuse(ErrorCode.ILLEGAL_STATE, "This job is not open for authorisation")
    if draft.state.version != request.version:
        raise Refused(
            ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed",
            )
        )
    snap = validation.snapshot(conn, wo, lock=True)  # policy, sorted inventory
    c = confirmations.c
    query = select(confirmations).where(c.draft_id == draft.id, c.actor_id == actor_id)
    query = (
        query.where(c.nonce == request.nonce)
        if request.channel != "tap"
        else query.where(c.closed.is_(False))
    )
    window = (
        conn.execute(query.order_by(c.expires_at.desc()).limit(1).with_for_update())
        .mappings()
        .first()
    )
    if window is None:
        refuse(ErrorCode.CONFIRMATION_REQUIRED, "Read back this exact draft first")
    body, result, snap = validation.evaluated(conn, wo, draft, snap)
    error = validation.blocker(result)
    if error:
        if error.code == ErrorCode.INSUFFICIENT_STOCK:
            error.code = ErrorCode.STOCK_CONFLICT
        raise Refused(error)
    digest = (
        request.hash if request.channel == "tap" else (window["canonical_hash"] if window else None)
    )
    if digest != draft.state.canonical_hash or result.canonical_hash != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The confirmed pricing or draft changed")
    error = approvals.require_approval(conn, draft, result)
    if error:
        raise Refused(error)
    if window is None or window["closed"] or window["accepted_at"] is not None:
        refuse(ErrorCode.CONFIRMATION_REQUIRED, "Read back this exact draft first")
    now = datetime.now(UTC)
    if window["expires_at"] is None or window["expires_at"] <= now:
        refuse(ErrorCode.CONFIRMATION_EXPIRED, "The confirmation window expired")
    if window["version"] != request.version or window["canonical_hash"] != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The read-back is for another draft version")
    if request.channel != "tap":
        assert session is not None
        if (
            window["session_id"] != request.session_id
            or window["session_epoch"] != session["epoch"]
        ):
            refuse(ErrorCode.STALE_SESSION, "The read-back belongs to an old session")
        if window["armed_at"] is None:
            refuse(ErrorCode.CONFIRMATION_REQUIRED, "Finish playback before confirming")
        if request.turn <= window["turn"]:
            refuse(ErrorCode.STALE_TURN, "Confirmation must be a fresh utterance")
    conn.execute(
        update(confirmations)
        .where(c.id == window["id"])
        .values(accepted_at=now, method=request.channel, closed=True)
    )
    for line in body.lines:
        if line.line_kind == "labour" or snap.sources[line.warehouse_id] == "procurement":
            continue
        reserved = conn.execute(
            update(inventory)
            .where(
                inventory.c.warehouse_id == line.warehouse_id,
                inventory.c.part_id == line.part_id,
                inventory.c.on_hand - inventory.c.reserved >= line.qty,
            )
            .values(reserved=inventory.c.reserved + line.qty)
            .returning(inventory.c.part_id)
        ).first()
        if reserved is None:
            refuse(ErrorCode.STOCK_CONFLICT, "Stock changed before reservation")
    receipt = Receipt(
        operation_id=operation_id,
        kind=draft.kind,
        version=request.version,
        total_paise=result.total_paise,
        lines=body.lines,
    )
    conn.execute(
        insert(operations).values(
            id=operation_id,
            draft_id=draft.id,
            version=request.version,
            kind=draft.kind,
            receipt=receipt.model_dump(mode="json"),
            committed_at=now,
        )
    )
    lead = {
        r.id: procurement.lead_range(r.lead_time_days_min, r.lead_time_days_max)
        for r in conn.execute(
            select(parts.c.id, parts.c.lead_time_days_min, parts.c.lead_time_days_max))
    }
    unit_cost = {
        r.id: r.purchase_cost_paise if r.purchase_cost_paise is not None else r.unit_price_paise
        for r in conn.execute(
            select(parts.c.id, parts.c.purchase_cost_paise, parts.c.unit_price_paise))
    }
    units_of = dict(conn.execute(select(parts.c.id, parts.c.unit)).all())
    procured_lines: list[dict] = []
    for number, line in enumerate(body.lines, 1):
        conn.execute(
            insert(operation_lines).values(
                operation_id=operation_id,
                line_no=number,
                part_id=line.part_id,
                warehouse_id=line.warehouse_id or "",
                qty=line.qty,
                unit_price_paise=line.rate_paise,
                billable=line.billable,
                line_kind=line.line_kind,
            )
        )
        if line.line_kind == "labour":
            continue
        conn.execute(
            insert(reservation_lines).values(
                reservation_id=f"{operation_id}:{number}",
                work_order_id=wo.id,
                original_operation_id=operation_id,
                original_line_no=number,
                part_id=line.part_id,
                warehouse_id=line.warehouse_id,
                original_qty=line.qty,
                remaining_qty=line.qty,
                issued_qty=0,
                dispatched_qty=0,
                reserve=snap.sources[line.warehouse_id] != "procurement",
                rate_paise=line.rate_paise,
                billable=line.billable,
                created_at=now,
                **_procurement_columns(
                    snap.sources[line.warehouse_id] == "procurement", line, lead, unit_cost),
            )
        )
        if snap.sources[line.warehouse_id] == "procurement":
            procured_lines.append({
                "line_no": number, "part_id": line.part_id, "qty": line.qty,
                "unit": units_of[line.part_id],
                "lead_days_min": lead[line.part_id][0], "lead_days_max": lead[line.part_id][1],
            })
    seq = conn.execute(
        select(func.coalesce(func.max(outbox.c.seq), 0) + 1).where(outbox.c.work_order_id == wo.id)
    ).scalar_one()
    event_id = f"{operation_id}:{draft.kind}"
    approval = approvals.decision_row(conn, draft) if result.needs_manager else None
    units = dict(conn.execute(select(parts.c.id, parts.c.unit)).all())
    units.update(dict(conn.execute(select(rate_cards.c.id, rate_cards.c.unit)).all()))
    payload_lines = [
        {
            "line_no": number,
            "unit": units[line.part_id],
            **line.model_dump(),
            "source_kind": (
                "service" if line.line_kind == "labour" else snap.sources[line.warehouse_id]
            ),
            "reserve": (
                False
                if line.line_kind == "labour"
                else snap.sources[line.warehouse_id] != "procurement"
            ),
        }
        for number, line in enumerate(body.lines, 1)
    ]
    payload = {
        "schema": 1,
        "event_id": event_id,
        "operation_id": operation_id,
        "receipt_id": operation_id,
        "kind": draft.kind,
        "outcome": "REPAIR_AUTHORISED",
        "seq": seq,
        "committed_at": now.isoformat(),
        "work_order": {
            "id": wo.id,
            "client_id": wo.client_id,
            "serial_no": wo.serial_no,
            "contract_id": body.contract_id,
            "assigned_to": wo.assigned_to,
        },
        "draft": {"id": draft.id, "version": request.version, "canonical_hash": digest},
        "lines": payload_lines,
        "total_paise": result.total_paise,
        "approval": {
            "manager_id": approval["manager_id"],
            "decided_at": approval["decided_at"].isoformat(),
        }
        if approval
        else None,
        "confirmation": {"channel": request.channel, "accepted_at": now.isoformat()},
        "notes": body.notes,
    }
    conn.execute(
        insert(outbox).values(
            event_id=event_id,
            work_order_id=wo.id,
            seq=seq,
            kind=draft.kind,
            payload=payload,
            status=OutboxStatus.PENDING,
        )
    )
    if procured_lines:
        # One purchase request row behind the authorisation (CR37). Only SYNCED proves the
        # authorisation, so the worker raises the Material Requests after it.
        request_event_id = f"{operation_id}:{OutboxKind.PROCUREMENT.value}"
        conn.execute(
            insert(outbox).values(
                event_id=request_event_id, work_order_id=wo.id, seq=seq + 1,
                kind=OutboxKind.PROCUREMENT.value, status=OutboxStatus.PENDING,
                payload={
                    "schema": 1, "event_id": request_event_id, "operation_id": operation_id,
                    "receipt_id": operation_id, "kind": OutboxKind.PROCUREMENT.value,
                    "seq": seq + 1, "committed_at": now.isoformat(),
                    "original_event_id": event_id,
                    "work_order": payload["work_order"], "lines": procured_lines,
                },
            )
        )
    conn.execute(update(drafts).where(drafts.c.id == draft.id).values(status=DraftStatus.COMMITTED))
    conn.execute(
        update(work_orders)
        .where(work_orders.c.id == wo.id)
        .values(status=WorkOrderStatus.AUTHORISED, version=work_orders.c.version + 1)
    )
    audit.record(
        conn, draft.id, actor_id, "commit.done", {"operation_id": operation_id, "hash": digest}
    )
    validation.announce(conn, wo, draft, result, snap, "commit")
    confirmation.emit(
        conn, draft, {"state": "accepted", "nonce": window["nonce"], "channel": request.channel}
    )
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, draft_id=draft.id, version=request.version,
        summary="Saved. The repair is authorised and the parts are reserved")
    bus.publish(
        conn,
        Event.COMMIT_DONE,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=request.version,
        correlation_id=draft.id,
        data={
            "receipt_id": operation_id,
            "outcome": "REPAIR_AUTHORISED",
            "sync": OutboxStatus.PENDING,
            "total_paise": result.total_paise,
        },
    )
    return CommitReply(replayed=False, receipt=receipt)


def _lock_and_verify_window(
    conn, actor_id, request: ConfirmRequest, session, draft, digest: str, now: datetime
):
    c = confirmations.c
    query = select(confirmations).where(c.draft_id == draft.id, c.actor_id == actor_id)
    query = (
        query.where(c.nonce == request.nonce)
        if request.channel != "tap"
        else query.where(c.closed.is_(False))
    )
    window = (
        conn.execute(query.order_by(c.expires_at.desc()).limit(1).with_for_update())
        .mappings()
        .first()
    )
    if window is None or window["closed"] or window["accepted_at"] is not None:
        refuse(ErrorCode.CONFIRMATION_REQUIRED, "Read back this exact draft first")
    if window["expires_at"] is None or window["expires_at"] <= now:
        refuse(ErrorCode.CONFIRMATION_EXPIRED, "The confirmation window expired")
    if window["version"] != request.version or window["canonical_hash"] != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The read-back is for another draft version")
    if request.channel != "tap":
        assert session is not None
        if (
            window["session_id"] != request.session_id
            or window["session_epoch"] != session["epoch"]
        ):
            refuse(ErrorCode.STALE_SESSION, "The read-back belongs to an old session")
        if window["armed_at"] is None:
            refuse(ErrorCode.CONFIRMATION_REQUIRED, "Finish playback before confirming")
        if request.turn <= window["turn"]:
            refuse(ErrorCode.STALE_TURN, "Confirmation must be a fresh utterance")
    conn.execute(
        update(confirmations)
        .where(c.id == window["id"])
        .values(accepted_at=now, method=request.channel, closed=True)
    )
    return window


def _commit_cancellation(
    conn, actor_id, request: ConfirmRequest, session, wo, draft, operation_id: str
):
    meta = draft.body.cancellation
    if wo.status != WorkOrderStatus.AUTHORISED or meta is None:
        refuse(ErrorCode.ILLEGAL_STATE, "This job is not open for cancellation")
    if draft.state.version != request.version:
        raise Refused(
            ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed",
            )
        )
    reservations = store.load_reservations(
        conn, wo.id, meta.original_operation_id, lock=True
    )
    if not reservations:
        refuse(ErrorCode.ILLEGAL_STATE, "No active reservation found for that operation")
    physical_keys = sorted({(r.warehouse_id, r.part_id) for r in reservations if r.reserve})
    for wh_id, part_id in physical_keys:
        conn.execute(
            select(inventory)
            .where(inventory.c.warehouse_id == wh_id, inventory.c.part_id == part_id)
            .with_for_update()
        ).first()
    selections = [
        PolicySelection(
            original_operation_id=meta.original_operation_id,
            original_line_no=sel.original_line_no,
            reservation_id=sel.reservation_id,
            qty=sel.qty,
        )
        for sel in meta.selections
    ]
    decision = evaluate_cancellation(
        meta.original_operation_id,
        meta.expected_work_order_version,
        wo.version,
        reservations,
        selections,
    )
    if isinstance(decision, ToolError):
        raise Refused(decision)
    body, result, _ = validation.evaluated(conn, wo, draft)
    error = validation.blocker(result)
    if error:
        raise Refused(error)
    digest = request.hash if request.channel == "tap" else draft.state.canonical_hash
    if digest != draft.state.canonical_hash or result.canonical_hash != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The confirmed cancellation or draft changed")
    now = datetime.now(UTC)
    window = _lock_and_verify_window(conn, actor_id, request, session, draft, digest, now)

    for rel in decision.releases:
        updated_res = conn.execute(
            update(reservation_lines)
            .where(
                reservation_lines.c.reservation_id == rel.line.reservation_id,
                reservation_lines.c.remaining_qty - reservation_lines.c.dispatched_qty >= rel.qty,
            )
            .values(remaining_qty=reservation_lines.c.remaining_qty - rel.qty)
            .returning(reservation_lines.c.reservation_id)
        ).first()
        if updated_res is None:
            refuse(ErrorCode.OVER_RELEASE, "Reservation balance changed before cancellation")
        if rel.physical_release_qty > 0:
            updated_inv = conn.execute(
                update(inventory)
                .where(
                    inventory.c.warehouse_id == rel.line.warehouse_id,
                    inventory.c.part_id == rel.line.part_id,
                    inventory.c.reserved >= rel.physical_release_qty,
                )
                .values(reserved=inventory.c.reserved - rel.physical_release_qty)
                .returning(inventory.c.part_id)
            ).first()
            if updated_inv is None:
                refuse(ErrorCode.OVER_RELEASE, "Reserved stock changed before cancellation")

    receipt = Receipt(
        operation_id=operation_id,
        kind=draft.kind,
        version=request.version,
        total_paise=decision.released_paise,
        lines=body.lines,
        original_operation_id=decision.original_operation_id,
        released_paise=decision.released_paise,
        remaining_total_paise=decision.remaining_total_paise,
    )
    conn.execute(
        insert(operations).values(
            id=operation_id,
            draft_id=draft.id,
            version=request.version,
            kind=draft.kind,
            receipt=receipt.model_dump(mode="json"),
            committed_at=now,
        )
    )
    for number, rel in enumerate(decision.releases, 1):
        conn.execute(
            insert(operation_lines).values(
                operation_id=operation_id,
                line_no=number,
                part_id=rel.line.part_id,
                warehouse_id=rel.line.warehouse_id,
                qty=rel.qty,
                unit_price_paise=rel.line.rate_paise,
                billable=rel.line.billable,
            )
        )
        conn.execute(
            insert(cancellation_allocations).values(
                operation_id=operation_id,
                line_no=number,
                reservation_id=rel.line.reservation_id,
                qty=rel.qty,
                physical_release_qty=rel.physical_release_qty,
                amount_paise=rel.amount_paise,
                reason=meta.reason,
                created_at=now,
            )
        )

    orig_op = (
        conn.execute(
            select(operations.c.draft_id, operations.c.version).where(
                operations.c.id == meta.original_operation_id
            )
        )
        .mappings()
        .first()
    )
    original_manager_id = None
    if orig_op is not None:
        original_manager_id = conn.execute(
            select(approvals_table.c.manager_id)
            .where(
                approvals_table.c.draft_id == orig_op["draft_id"],
                approvals_table.c.version == orig_op["version"],
                approvals_table.c.decision == "approved",
                approvals_table.c.superseded.is_(False),
            )
            .limit(1)
        ).scalar_one_or_none()

    conn.execute(
        insert(cancellation_fyis).values(
            operation_id=operation_id,
            original_operation_id=decision.original_operation_id,
            work_order_id=wo.id,
            reason=meta.reason,
            released_paise=decision.released_paise,
            remaining_total_paise=decision.remaining_total_paise,
            original_manager_id=original_manager_id,
            committed_at=now,
        )
    )

    seq = conn.execute(
        select(func.coalesce(func.max(outbox.c.seq), 0) + 1).where(outbox.c.work_order_id == wo.id)
    ).scalar_one()
    prior_cancel_event = conn.execute(
        select(outbox.c.event_id)
        .where(outbox.c.work_order_id == wo.id, outbox.c.kind == DraftKind.CANCEL.value)
        .order_by(outbox.c.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    event_id = f"{operation_id}:{draft.kind}"
    original_event_id = f"{decision.original_operation_id}:{DraftKind.AUTHORISE.value}"
    units = dict(conn.execute(select(parts.c.id, parts.c.unit)).all())
    source_kinds = dict(conn.execute(select(warehouses.c.id, warehouses.c.kind)).all())

    releases_payload = [
        {
            "reservation_id": rel.line.reservation_id,
            "original_line_no": rel.line.original_line_no,
            "original_reservation_event_id": (
                f"{original_event_id}:reservation:{rel.line.original_line_no}"
            ),
            "part_id": rel.line.part_id,
            "unit": units[rel.line.part_id],
            "warehouse_id": rel.line.warehouse_id,
            "source_kind": source_kinds[rel.line.warehouse_id],
            "reserve": rel.line.reserve,
            "qty": rel.qty,
            "expected_qty": rel.line.remaining_qty,
            "remaining_qty": rel.remaining_qty,
            "issued_qty": rel.line.issued_qty,
            "rate_paise": rel.line.rate_paise,
            "billable": rel.line.billable,
            "amount_paise": rel.amount_paise,
        }
        for rel in decision.releases
    ]
    before_lines_payload = [
        {
            "original_line_no": line.original_line_no,
            "reservation_id": line.reservation_id,
            "part_id": line.part_id,
            "unit": units[line.part_id],
            "warehouse_id": line.warehouse_id,
            "source_kind": source_kinds[line.warehouse_id],
            "reserve": line.reserve,
            "qty": line.remaining_qty + line.issued_qty,
            "remaining_qty": line.remaining_qty,
            "issued_qty": line.issued_qty,
            "rate_paise": line.rate_paise,
            "billable": line.billable,
            "amount_paise": (line.remaining_qty + line.issued_qty) * line.rate_paise
            if line.billable
            else 0,
        }
        for line in reservations
        if line.remaining_qty + line.issued_qty > 0
    ]
    remaining_lines_payload = [
        {
            "original_line_no": rem.line.original_line_no,
            "reservation_id": rem.line.reservation_id,
            "part_id": rem.line.part_id,
            "unit": units[rem.line.part_id],
            "warehouse_id": rem.line.warehouse_id,
            "source_kind": source_kinds[rem.line.warehouse_id],
            "reserve": rem.line.reserve,
            "qty": rem.qty,
            "remaining_qty": rem.remaining_qty,
            "issued_qty": rem.line.issued_qty,
            "rate_paise": rem.line.rate_paise,
            "billable": rem.line.billable,
            "amount_paise": rem.amount_paise,
        }
        for rem in decision.remaining_lines
    ]
    payload = {
        "schema": 2,
        "event_id": event_id,
        "operation_id": operation_id,
        "receipt_id": operation_id,
        "original_operation_id": decision.original_operation_id,
        "original_event_id": original_event_id,
        "prior_cancellation_event_id": prior_cancel_event,
        "kind": draft.kind,
        "outcome": "LINES_CANCELLED",
        "seq": seq,
        "committed_at": now.isoformat(),
        "work_order": {
            "id": wo.id,
            "client_id": wo.client_id,
            "serial_no": wo.serial_no,
            "contract_id": body.contract_id,
            "assigned_to": wo.assigned_to,
            "version": wo.version + 1,
        },
        "draft": {"id": draft.id, "version": request.version, "canonical_hash": digest},
        "reason": meta.reason,
        "releases": releases_payload,
        "before_lines": before_lines_payload,
        "remaining_lines": remaining_lines_payload,
        "released_paise": decision.released_paise,
        "remaining_total_paise": decision.remaining_total_paise,
        "confirmation": {"channel": request.channel, "accepted_at": now.isoformat()},
        "notes": body.notes,
    }
    conn.execute(
        insert(outbox).values(
            event_id=event_id,
            work_order_id=wo.id,
            seq=seq,
            kind=draft.kind,
            payload=payload,
            status=OutboxStatus.PENDING,
        )
    )
    conn.execute(update(drafts).where(drafts.c.id == draft.id).values(status=DraftStatus.COMMITTED))
    conn.execute(
        update(work_orders)
        .where(work_orders.c.id == wo.id)
        .values(version=work_orders.c.version + 1)
    )
    audit.record(
        conn,
        draft.id,
        actor_id,
        "commit.done",
        {
            "operation_id": operation_id,
            "original_operation_id": decision.original_operation_id,
            "hash": digest,
            "released_paise": decision.released_paise,
            "remaining_total_paise": decision.remaining_total_paise,
        },
    )
    confirmation.emit(
        conn, draft, {"state": "accepted", "nonce": window["nonce"], "channel": request.channel}
    )
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, draft_id=draft.id, version=request.version,
        summary="Saved. The parts were released")
    bus.publish(
        conn,
        Event.CANCELLATION_FYI,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=request.version,
        correlation_id=draft.id,
        data={
            "operation_id": operation_id,
            "original_operation_id": decision.original_operation_id,
            "reason": meta.reason,
            "released_paise": decision.released_paise,
            "remaining_total_paise": decision.remaining_total_paise,
            "original_manager_id": original_manager_id,
        },
    )
    bus.publish(
        conn,
        Event.COMMIT_DONE,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=request.version,
        correlation_id=draft.id,
        data={
            "receipt_id": operation_id,
            "outcome": "LINES_CANCELLED",
            "sync": OutboxStatus.PENDING,
            "total_paise": decision.remaining_total_paise,
        },
    )
    return CommitReply(replayed=False, outcome="LINES_CANCELLED", receipt=receipt)


def _commit_completion(
    conn, actor_id, request: ConfirmRequest, session, wo, draft, operation_id: str
):
    from services.core.workflows.completion import compute_discrepancy

    if wo.status not in (WorkOrderStatus.AUTHORISED, WorkOrderStatus.COMPLETION_REVIEW):
        refuse(ErrorCode.ILLEGAL_STATE, "This job is not open for completion")
    if draft.state.version != request.version:
        raise Refused(
            ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed",
            )
        )
    reservations = store.load_reservations(conn, wo.id, lock=True)
    if not reservations:
        refuse(ErrorCode.ILLEGAL_STATE, "No active reservation found for completion")
    snap = validation.snapshot(conn, wo, lock=True)
    body, result, snap = validation.evaluated(conn, wo, draft, snap)
    error = validation.blocker(result)
    if error:
        if error.code == ErrorCode.INSUFFICIENT_STOCK:
            error.code = ErrorCode.STOCK_CONFLICT
        raise Refused(error)
    digest = request.hash if request.channel == "tap" else draft.state.canonical_hash
    if digest != draft.state.canonical_hash or result.canonical_hash != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The confirmed completion or draft changed")
    error = approvals.require_approval(conn, draft, result)
    if error:
        raise Refused(error)
    now = datetime.now(UTC)
    window = _lock_and_verify_window(conn, actor_id, request, session, draft, digest, now)

    if completion.unreceived_procurement(reservations):
        refuse(ErrorCode.ILLEGAL_STATE, procurement.NOT_RECEIVED)
    missing = completion.uncollected_depot_parts(conn, reservations)
    if any(line.part_id in missing and line.qty > 0 for line in body.lines):
        refuse(ErrorCode.ILLEGAL_STATE, completion.NOT_COLLECTED)
    reserved_by_key: dict[tuple[str, str], list] = {}
    for r in reservations:
        # Two portions of one part can sit in the same place after a pick-up (S1d).
        reserved_by_key.setdefault((r.warehouse_id, r.part_id), []).append(r)
    actual_by_key = {
        (ln.warehouse_id or "", ln.part_id): ln
        for ln in body.lines
        if ln.line_kind == "part"
    }
    for key in sorted(set(reserved_by_key) | set(actual_by_key)):
        wh_id, part_id = key
        res_lines = reserved_by_key.get(key, [])
        act_line = actual_by_key.get(key)
        act_qty = act_line.qty if act_line else 0
        if snap.sources.get(wh_id) != "procurement":
            release_reserved = sum(r.remaining_qty for r in res_lines if r.reserve)
            extra = max(0, act_qty - release_reserved)
            updated = conn.execute(
                update(inventory)
                .where(
                    inventory.c.warehouse_id == wh_id,
                    inventory.c.part_id == part_id,
                    inventory.c.on_hand >= act_qty,
                    inventory.c.reserved >= release_reserved,
                    inventory.c.on_hand - inventory.c.reserved >= extra,
                )
                .values(
                    on_hand=inventory.c.on_hand - act_qty,
                    reserved=inventory.c.reserved - release_reserved,
                )
                .returning(inventory.c.part_id)
            ).first()
            if updated is None:
                refuse(ErrorCode.STOCK_CONFLICT, "Stock changed before completion issue")
        left = act_qty
        for index, res_line in enumerate(res_lines):
            # The issue is shared over the portions in order; the last one takes what is left.
            take = left if index == len(res_lines) - 1 else min(left, res_line.remaining_qty)
            left -= take
            conn.execute(
                update(reservation_lines)
                .where(reservation_lines.c.reservation_id == res_line.reservation_id)
                .values(
                    remaining_qty=0,
                    dispatched_qty=0,
                    issued_qty=min(res_line.original_qty, res_line.issued_qty + take),
                )
            )

    discrepancy = compute_discrepancy(reservations, body.lines)
    receipt = Receipt(
        operation_id=operation_id,
        kind=draft.kind,
        version=request.version,
        total_paise=result.total_paise,
        lines=body.lines,
        original_operation_id=reservations[0].original_operation_id,
    )
    conn.execute(
        insert(operations).values(
            id=operation_id,
            draft_id=draft.id,
            version=request.version,
            kind=draft.kind,
            receipt=receipt.model_dump(mode="json"),
            committed_at=now,
        )
    )
    for number, line in enumerate(body.lines, 1):
        conn.execute(
            insert(operation_lines).values(
                operation_id=operation_id,
                line_no=number,
                part_id=line.part_id,
                warehouse_id=line.warehouse_id or "",
                qty=line.qty,
                unit_price_paise=line.rate_paise,
                billable=line.billable,
                line_kind=line.line_kind,
            )
        )
    conn.execute(
        insert(completions).values(
            operation_id=operation_id,
            authorised_operation_id=reservations[0].original_operation_id,
            discrepancy=discrepancy,
            created_at=now,
        )
    )
    seq = conn.execute(
        select(func.coalesce(func.max(outbox.c.seq), 0) + 1).where(outbox.c.work_order_id == wo.id)
    ).scalar_one()
    event_id = f"{operation_id}:{draft.kind}"
    units = dict(conn.execute(select(parts.c.id, parts.c.unit)).all())
    units.update(dict(conn.execute(select(rate_cards.c.id, rate_cards.c.unit)).all()))
    gstin, place_of_supply = invoices_repo.client_tax(conn, wo.client_id)
    invoice_terms = invoice_domain.terms_for(result.total_paise, gstin, place_of_supply)
    payload = {
        "schema": 1,
        "event_id": event_id,
        "operation_id": operation_id,
        "receipt_id": operation_id,
        "authorised_operation_id": reservations[0].original_operation_id,
        "kind": draft.kind,
        "outcome": "REPAIR_COMPLETED",
        "seq": seq,
        "committed_at": now.isoformat(),
        "work_order": {
            "id": wo.id,
            "client_id": wo.client_id,
            "serial_no": wo.serial_no,
            "contract_id": body.contract_id,
            "assigned_to": wo.assigned_to,
        },
        "draft": {"id": draft.id, "version": request.version, "canonical_hash": digest},
        "lines": [
            {
                "line_no": number,
                "unit": units[line.part_id],
                **line.model_dump(),
                "source_kind": (
                    "service" if line.line_kind == "labour" else snap.sources[line.warehouse_id]
                ),
                "reserve": (
                    False
                    if line.line_kind == "labour"
                    else snap.sources[line.warehouse_id] != "procurement"
                ),
            }
            for number, line in enumerate(body.lines, 1)
        ],
        "discrepancy": discrepancy,
        "total_paise": result.total_paise,
        "invoice": invoice_terms.as_payload(),
        "confirmation": {"channel": request.channel, "accepted_at": now.isoformat()},
        "notes": body.notes,
    }
    conn.execute(
        insert(outbox).values(
            event_id=event_id,
            work_order_id=wo.id,
            seq=seq,
            kind=draft.kind,
            payload=payload,
            status=OutboxStatus.PENDING,
        )
    )
    conn.execute(update(drafts).where(drafts.c.id == draft.id).values(status=DraftStatus.COMMITTED))
    conn.execute(
        update(work_orders)
        .where(work_orders.c.id == wo.id)
        .values(status=WorkOrderStatus.COMPLETED, version=work_orders.c.version + 1)
    )
    audit.record(
        conn, draft.id, actor_id, "commit.done", {"operation_id": operation_id, "hash": digest}
    )
    confirmation.emit(
        conn, draft, {"state": "accepted", "nonce": window["nonce"], "channel": request.channel}
    )
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, draft_id=draft.id, version=request.version,
        summary="Saved. The repair is marked complete")
    bus.publish(
        conn,
        Event.COMMIT_DONE,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=request.version,
        correlation_id=draft.id,
        data={
            "receipt_id": operation_id,
            "outcome": "REPAIR_COMPLETED",
            "sync": OutboxStatus.PENDING,
            "total_paise": result.total_paise,
        },
    )
    return CommitReply(replayed=False, outcome="REPAIR_COMPLETED", receipt=receipt)


def _commit_credit_note(
    conn, actor_id, request: ConfirmRequest, session, wo, draft, operation_id: str
):
    import json

    if wo.status != WorkOrderStatus.COMPLETED:
        refuse(ErrorCode.ILLEGAL_STATE, "Credit note requires a completed work order")
    if draft.state.version != request.version:
        raise Refused(
            ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed",
            )
        )
    snap = validation.snapshot(conn, wo, lock=True)
    body, result, snap = validation.evaluated(conn, wo, draft, snap)
    error = validation.blocker(result)
    if error:
        raise Refused(error)
    digest = request.hash if request.channel == "tap" else draft.state.canonical_hash
    if digest != draft.state.canonical_hash or result.canonical_hash != digest:
        refuse(ErrorCode.APPROVAL_MISMATCH, "The confirmed credit note or draft changed")
    error = approvals.require_approval(conn, draft, result)
    if error:
        raise Refused(error)
    now = datetime.now(UTC)
    window = _lock_and_verify_window(conn, actor_id, request, session, draft, digest, now)

    meta = json.loads(body.notes or "{}") if body.notes.startswith("{") else {}
    reason = str(meta.get("reason", "adjustment"))
    amount = result.total_paise

    comp_op_id = conn.execute(
        select(operations.c.id)
        .select_from(operations.join(drafts, drafts.c.id == operations.c.draft_id))
        .where(drafts.c.work_order_id == wo.id, operations.c.kind == DraftKind.COMPLETE.value)
        .limit(1)
    ).scalar_one()

    receipt = Receipt(
        operation_id=operation_id,
        kind=draft.kind,
        version=request.version,
        total_paise=amount,
        lines=body.lines,
        original_operation_id=comp_op_id,
    )
    conn.execute(
        insert(operations).values(
            id=operation_id,
            draft_id=draft.id,
            version=request.version,
            kind=draft.kind,
            receipt=receipt.model_dump(mode="json"),
            committed_at=now,
        )
    )
    for number, line in enumerate(body.lines, 1):
        conn.execute(
            insert(operation_lines).values(
                operation_id=operation_id,
                line_no=number,
                part_id=line.part_id,
                warehouse_id=line.warehouse_id,
                qty=line.qty,
                unit_price_paise=line.rate_paise,
                billable=line.billable,
            )
        )
    conn.execute(
        insert(credit_notes).values(
            operation_id=operation_id,
            amount_paise=amount,
            reason=reason,
            created_at=now,
        )
    )
    seq = conn.execute(
        select(func.coalesce(func.max(outbox.c.seq), 0) + 1).where(outbox.c.work_order_id == wo.id)
    ).scalar_one()
    event_id = f"{operation_id}:{draft.kind}"
    payload = {
        "schema": 1,
        "event_id": event_id,
        "operation_id": operation_id,
        "receipt_id": operation_id,
        "completion_operation_id": comp_op_id,
        "completion_event_id": f"{comp_op_id}:{DraftKind.COMPLETE.value}",
        "kind": draft.kind,
        "outcome": "CREDIT_NOTE_ISSUED",
        "seq": seq,
        "committed_at": now.isoformat(),
        "work_order": {
            "id": wo.id,
            "client_id": wo.client_id,
            "serial_no": wo.serial_no,
            "contract_id": body.contract_id,
            "assigned_to": wo.assigned_to,
        },
        "draft": {"id": draft.id, "version": request.version, "canonical_hash": digest},
        "amount_paise": amount,
        "reason": reason,
        "total_paise": amount,
        "confirmation": {"channel": request.channel, "accepted_at": now.isoformat()},
    }
    conn.execute(
        insert(outbox).values(
            event_id=event_id,
            work_order_id=wo.id,
            seq=seq,
            kind=draft.kind,
            payload=payload,
            status=OutboxStatus.PENDING,
        )
    )
    conn.execute(update(drafts).where(drafts.c.id == draft.id).values(status=DraftStatus.COMMITTED))
    conn.execute(
        update(work_orders)
        .where(work_orders.c.id == wo.id)
        .values(version=work_orders.c.version + 1)
    )
    audit.record(
        conn, draft.id, actor_id, "commit.done", {"operation_id": operation_id, "hash": digest}
    )
    confirmation.emit(
        conn, draft, {"state": "accepted", "nonce": window["nonce"], "channel": request.channel}
    )
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, draft_id=draft.id, version=request.version,
        summary="Saved. The credit note was issued")
    bus.publish(
        conn,
        Event.COMMIT_DONE,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=request.version,
        correlation_id=draft.id,
        data={
            "receipt_id": operation_id,
            "outcome": "CREDIT_NOTE_ISSUED",
            "sync": OutboxStatus.PENDING,
            "total_paise": amount,
        },
    )
    return CommitReply(replayed=False, outcome="CREDIT_NOTE_ISSUED", receipt=receipt)


def confirm_and_commit(begin, actor_id: str, request: ConfirmRequest, fences=None):
    """Own the transaction. Retry only PostgreSQL deadlocks/serialization failures."""
    error = None
    for attempt in range(3):
        try:
            with begin() as conn:
                return _commit(conn, actor_id, request)
        except Refused as refusal:
            error = refusal.error
            break
        except DBAPIError as failure:
            if getattr(failure.orig, "sqlstate", None) not in {"40001", "40P01"} or attempt == 2:
                raise
    assert error is not None
    with begin() as conn:
        draft = store.load_draft(conn, request.draft_id)
        wo = store.get_work_order(conn, draft.work_order_id) if draft else None
        if draft and wo and store.can_access(store.get_user(conn, actor_id), wo):
            if error.code == ErrorCode.CONFIRMATION_EXPIRED:
                for nonce in conn.execute(
                    select(confirmations.c.nonce).where(
                        confirmations.c.draft_id == draft.id,
                        confirmations.c.actor_id == actor_id,
                        confirmations.c.closed.is_(False),
                        confirmations.c.expires_at <= func.now(),
                    )
                ).scalars():
                    confirmation.close_window(conn, actor_id, nonce, "expired")
            actions.record(
                conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.DECISION,
                outcome=actions.Outcome.REFUSED, code=error.code, draft_id=draft.id,
                version=draft.state.version, summary="The save was refused")
            bus.publish(
                conn,
                Event.COMMIT_REJECTED,
                work_order_id=wo.id,
                draft_id=draft.id,
                version=draft.state.version,
                correlation_id=draft.id,
                data={
                    "code": error.code.value,
                    "message": error.message,
                    "source": request.channel,
                },
            )
    return error


def _procurement_columns(
    is_procurement: bool, line, lead: dict, unit_cost: dict
) -> dict[str, object]:
    """Fulfilment state and the information fields of a new procurement reservation line."""
    if not is_procurement:
        return {}
    low, high = lead[line.part_id]
    return {
        "fulfilment": Fulfilment.REQUESTED.value, "eta_days_min": low, "eta_days_max": high,
        "purchase_cost_paise": procurement.line_cost_paise(line.qty, unit_cost[line.part_id]),
    }
