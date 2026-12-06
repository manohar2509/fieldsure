"""M4 completion and credit-note proposal workflows."""

from __future__ import annotations

import json

from sqlalchemy import Connection, insert, select, update

from services.core.db.repo import audit, bus, erp_deliveries, store
from services.core.db.tables import (
    approvals,
    confirmations,
    draft_versions,
    drafts,
    operation_lines,
    operations,
    parts,
    warehouses,
)
from services.core.domain import procurement
from services.core.domain.contracts import (
    RULES_VERSION,
    DraftBody,
    DraftLine,
    ErrorCode,
    ProposeCompletion,
    ProposeCreditNote,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.events import Event
from services.core.domain.office_hold import COMPLETION_REFUSED
from services.core.domain.results import PatchResult
from services.core.domain.rules import pricing
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.vocab import (
    DraftKind,
    DraftStatus,
    Fulfilment,
    Role,
    WarehouseKind,
    WorkOrderStatus,
)
from services.core.workflows.jobs import not_assigned


def _correlation(ctx: ToolContext) -> str:
    return f"{ctx.session_id}:{ctx.turn_id}"


NOT_COLLECTED = "Collect the part from the depot first, then complete the job"


def uncollected_depot_parts(conn: Connection, reservations: list) -> set[str]:
    """Parts reserved at a depot that the technician has not collected yet."""
    depots = set(
        conn.execute(
            select(warehouses.c.id).where(warehouses.c.kind == WarehouseKind.DEPOT.value)
        ).scalars()
    )
    return {
        r.part_id for r in reservations
        if r.reserve and r.warehouse_id in depots and r.remaining_qty > 0 and r.dispatched_qty == 0
    }


def unreceived_procurement(reservations: list) -> list:
    """Procurement lines with quantity left whose part has not been received (CR37)."""
    return [
        r for r in reservations
        if r.fulfilment is not None and r.remaining_qty > 0 and r.fulfilment != Fulfilment.RECEIVED
    ]


def pending_pickup_names(conn: Connection, work_order_id: str) -> list[str]:
    """Names of the depot parts of a job that are still waiting to be collected."""
    pending = uncollected_depot_parts(conn, store.load_reservations(conn, work_order_id))
    if not pending:
        return []
    return list(conn.execute(
        select(parts.c.name).where(parts.c.id.in_(pending)).order_by(parts.c.id)).scalars())


def compute_discrepancy(
    reservations: list, actual_lines: list[DraftLine]
) -> dict[str, object] | None:
    expected: dict[tuple[str, str], int] = {}
    for r in reservations:
        if r.remaining_qty > 0:
            # Two portions of one part can sit in the same place after a pick-up (S1d).
            key = (r.part_id, r.warehouse_id)
            expected[key] = expected.get(key, 0) + r.remaining_qty
    
    actual = {
        (ln.part_id, ln.warehouse_id or ""): ln.qty
        for ln in actual_lines
        if ln.line_kind == "part"
    }
    extra = []
    short = []
    for key in sorted(set(expected) | set(actual)):
        exp_qty = expected.get(key, 0)
        act_qty = actual.get(key, 0)
        if act_qty > exp_qty:
            extra.append(
                {
                    "part_id": key[0],
                    "warehouse_id": key[1],
                    "expected_qty": exp_qty,
                    "actual_qty": act_qty,
                    "delta": act_qty - exp_qty,
                }
            )
        elif act_qty < exp_qty:
            short.append(
                {
                    "part_id": key[0],
                    "warehouse_id": key[1],
                    "expected_qty": exp_qty,
                    "actual_qty": act_qty,
                    "delta": exp_qty - act_qty,
                }
            )
    if not extra and not short:
        return None
    return {"extra": extra, "short": short}


def _write_draft(
    conn: Connection,
    wo: store.WorkOrder,
    kind: DraftKind,
    existing: store.DraftRow | None,
    body: DraftBody,
    digest: str,
) -> tuple[str, int]:
    as_json = body.model_dump(mode="json")
    if existing is None:
        draft_id = str(
            conn.execute(
                insert(drafts)
                .values(
                    work_order_id=wo.id,
                    kind=kind.value,
                    version=1,
                    status=DraftStatus.OPEN.value,
                    canonical_hash=digest,
                    body=as_json,
                )
                .returning(drafts.c.id)
            ).scalar_one()
        )
        version = 1
    else:
        draft_id, version = existing.id, existing.state.version + 1
        conn.execute(
            update(drafts)
            .where(drafts.c.id == draft_id)
            .values(
                version=version,
                status=DraftStatus.OPEN.value,
                canonical_hash=digest,
                body=as_json,
            )
        )
    conn.execute(
        insert(draft_versions).values(
            draft_id=draft_id,
            version=version,
            canonical_hash=digest,
            body=as_json,
        )
    )
    return draft_id, version


def _supersede_for_edit(
    conn: Connection, wo: store.WorkOrder, draft_id: str, version: int, ctx: ToolContext
) -> int:
    superseded = (
        conn.execute(
            update(approvals)
            .where(approvals.c.draft_id == draft_id, approvals.c.superseded.is_(False))
            .values(superseded=True)
            .returning(approvals.c.id)
        )
        .scalars()
        .all()
    )
    if superseded:
        bus.publish(
            conn,
            Event.APPROVAL_SUPERSEDED,
            work_order_id=wo.id,
            draft_id=draft_id,
            version=version,
            correlation_id=_correlation(ctx),
            data={"count": len(superseded)},
        )
    closed_nonces = (
        conn.execute(
            update(confirmations)
            .where(confirmations.c.draft_id == draft_id, confirmations.c.closed.is_(False))
            .values(closed=True)
            .returning(confirmations.c.nonce)
        )
        .scalars()
        .all()
    )
    for nonce in closed_nonces:
        bus.publish(
            conn,
            Event.CONFIRMATION_WINDOW,
            work_order_id=wo.id,
            draft_id=draft_id,
            version=version,
            correlation_id=_correlation(ctx),
            data={"state": "closed", "nonce": nonce, "reason": "superseded"},
        )
    return len(superseded)


def propose_completion(
    conn: Connection,
    actor_id: str,
    work_order_id: str,
    request: ProposeCompletion,
    fences: Fences,
) -> PatchResult | ToolError:
    error = check_fences(fences, actor_id, request.ctx)
    if error:
        return error
    wo = store.lock_work_order(conn, work_order_id)
    user = store.get_user(conn, actor_id)
    if wo is None or user is None or not store.can_access(user, wo) or user.role != Role.TECHNICIAN:
        return not_assigned()

    draft = (
        store.load_draft(conn, request.ctx.draft_id, lock=True)
        if request.ctx.draft_id
        else store.current_draft(conn, wo.id, lock=True)
    )
    if request.ctx.draft_id and draft is None:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft does not exist")
    if draft is not None and draft.work_order_id != wo.id:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft is for another job")

    phase = store.phase_of(conn, draft)
    draft_kind = draft.kind if draft is not None else None
    rejected = check_gate(
        "propose_completion", phase, draft.state.version if draft else None, draft_kind
    )
    if rejected is not None:
        return rejected
    if wo.status not in (WorkOrderStatus.AUTHORISED, WorkOrderStatus.COMPLETION_REVIEW):
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="Only an authorised work order can be completed",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )
    if erp_deliveries.refused_authorisation(conn, wo.id) is not None:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message=COMPLETION_REFUSED,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )

    editing = (
        draft is not None
        and draft.kind == DraftKind.COMPLETE
        and draft.state.status != DraftStatus.COMMITTED
    )
    if (
        draft is not None
        and request.ctx.expected_version != draft.state.version
        and not (
            not editing
            and request.ctx.draft_id is None
            and request.ctx.expected_version in (None, 0)
        )
    ):
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=draft.state.version,
            message="The draft changed. Read it again before proposing completion",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )

    reservations = store.load_reservations(conn, wo.id)
    if not reservations:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="No authorised operation found for this work order",
        )
    fitted = store.fitted_parts(conn, wo.serial_no)
    labour_limits = {
        rc.service_id: (rc.min_qty, rc.max_qty)
        for rc in store.load_rate_cards(conn, serial_no=wo.serial_no)
    }
    inputs = store.load_pricing_inputs(conn, wo.serial_no)
    if unreceived_procurement(reservations):
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message=procurement.NOT_RECEIVED,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )
    uncollected = uncollected_depot_parts(conn, reservations)
    for ln in request.actual_lines:
        if ln.qty > 0 and ln.part_id in uncollected:
            return ToolError(
                code=ErrorCode.ILLEGAL_STATE,
                message=NOT_COLLECTED,
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )
    orig_by_key = {(r.part_id, r.warehouse_id): r for r in reservations}
    # A collected part now sits in the van. Whatever warehouse was named, it is issued from there.
    collected_at = {r.part_id: r.warehouse_id for r in reservations if r.dispatched_qty > 0}
    places: dict[str, set[str]] = {}
    for r in reservations:
        if r.remaining_qty > 0:
            places.setdefault(r.part_id, set()).add(r.warehouse_id)
    seen_keys: set[tuple[str, str]] = set()
    priced_lines: list[DraftLine] = []
    for ln in request.actual_lines:
        if ln.line_kind == "labour":
            if ln.part_id not in labour_limits:
                return ToolError(
                    code=ErrorCode.UNKNOWN_PART,
                    message=f"{ln.part_id} is not an active labour service",
                )
            key = (ln.part_id, "")
            if key in seen_keys:
                return ToolError(
                    code=ErrorCode.DUPLICATE_LINE, message=f"Duplicate line for {ln.part_id}"
                )
            seen_keys.add(key)
            priced_lines.extend(
                pricing.price_lines(
                    [DraftLine(part_id=ln.part_id, qty=ln.qty, line_kind="labour")], inputs
                )
            )
            continue
        if ln.part_id not in fitted:
            return ToolError(
                code=ErrorCode.UNKNOWN_PART,
                message=f"{ln.part_id} is not fitted to {wo.serial_no}",
            )
        if ln.warehouse_id is None and len(places.get(ln.part_id, ())) > 1:
            return ToolError(
                code=ErrorCode.UNKNOWN_WAREHOUSE,
                message=f"{ln.part_id} came from more than one source. "
                        "Say how many were used from each",
            )
        wh = ln.warehouse_id or next(
            (r.warehouse_id for r in reservations if r.part_id == ln.part_id), ""
        )
        if (ln.part_id, wh) not in orig_by_key:
            wh = collected_at.get(ln.part_id, wh)
        if not wh:
            return ToolError(
                code=ErrorCode.UNKNOWN_WAREHOUSE,
                message=f"Warehouse is required for {ln.part_id}",
            )
        key = (ln.part_id, wh)
        if key in seen_keys:
            return ToolError(
                code=ErrorCode.DUPLICATE_LINE, message=f"Duplicate line for {ln.part_id}"
            )
        seen_keys.add(key)
        orig = orig_by_key.get(key)
        if orig is not None:
            priced_lines.append(
                DraftLine(
                    part_id=ln.part_id,
                    qty=ln.qty,
                    warehouse_id=wh,
                    billable=orig.billable,
                    coverage="excluded" if orig.billable else "covered",
                    rate_paise=orig.rate_paise,
                    amount_paise=ln.qty * orig.rate_paise if orig.billable else 0,
                )
            )
        else:
            priced_lines.extend(
                pricing.price_lines(
                    [DraftLine(part_id=ln.part_id, qty=ln.qty, warehouse_id=wh)], inputs
                )
            )

    body = DraftBody(
        work_order_id=wo.id,
        kind=DraftKind.COMPLETE.value,
        lines=priced_lines,
        contract_id=inputs.contract_id,
        rules_version=RULES_VERSION,
        notes=draft.body.notes if editing and draft is not None else "",
    )
    digest = canonical_hash(body)
    if editing and draft is not None and digest == draft.state.canonical_hash:
        return PatchResult(
            draft_id=draft.id,
            version=draft.state.version,
            canonical_hash=digest,
            lines=body.lines,
            changed=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, DraftKind.COMPLETE),
        )

    existing = draft if editing else None
    draft_id, version = _write_draft(conn, wo, DraftKind.COMPLETE, existing, body, digest)
    superseded = _supersede_for_edit(conn, wo, draft_id, version, request.ctx) if existing else 0
    new_phase = store.phase_of(conn, store.load_draft(conn, draft_id))
    audit.record(
        conn,
        _correlation(request.ctx),
        actor_id,
        "draft.completion_proposed",
        {"draft_id": draft_id, "version": version, "hash": digest},
    )
    bus.publish(
        conn,
        Event.DRAFT_PATCHED,
        work_order_id=wo.id,
        draft_id=draft_id,
        version=version,
        correlation_id=_correlation(request.ctx),
        data={"kind": DraftKind.COMPLETE.value, "hash": digest},
    )
    return PatchResult(
        draft_id=draft_id,
        version=version,
        canonical_hash=digest,
        lines=body.lines,
        changed=True,
        superseded_approvals=superseded,
        phase=new_phase.value,
        allowed_tools=allowed_tools(new_phase, DraftKind.COMPLETE),
    )


def propose_credit_note(
    conn: Connection,
    actor_id: str,
    work_order_id: str,
    request: ProposeCreditNote,
    fences: Fences,
) -> PatchResult | ToolError:
    error = check_fences(fences, actor_id, request.ctx)
    if error:
        return error
    wo = store.lock_work_order(conn, work_order_id)
    user = store.get_user(conn, actor_id)
    if wo is None or user is None or not store.can_access(user, wo) or user.role != Role.TECHNICIAN:
        return not_assigned()

    draft = (
        store.load_draft(conn, request.ctx.draft_id, lock=True)
        if request.ctx.draft_id
        else store.current_draft(conn, wo.id, lock=True)
    )
    if request.ctx.draft_id and draft is None:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft does not exist")
    if draft is not None and draft.work_order_id != wo.id:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="That draft is for another job")

    phase = store.phase_of(conn, draft)
    draft_kind = draft.kind if draft is not None else None
    rejected = check_gate(
        "propose_credit_note", phase, draft.state.version if draft else None, draft_kind
    )
    if rejected is not None:
        return rejected
    if wo.status != WorkOrderStatus.COMPLETED:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="Credit notes require a completed work order",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )

    editing = (
        draft is not None
        and draft.kind == DraftKind.CREDIT_NOTE
        and draft.state.status != DraftStatus.COMMITTED
    )
    if (
        draft is not None
        and request.ctx.expected_version != draft.state.version
        and not (
            not editing
            and request.ctx.draft_id is None
            and request.ctx.expected_version in (None, 0)
        )
    ):
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=draft.state.version,
            message="The draft changed. Read it again before proposing a credit note",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )

    comp_row = (
        conn.execute(
            select(operations.c.id, operation_lines.c.part_id, operation_lines.c.warehouse_id)
            .select_from(
                operations.join(drafts, drafts.c.id == operations.c.draft_id).join(
                    operation_lines, operation_lines.c.operation_id == operations.c.id
                )
            )
            .where(
                drafts.c.work_order_id == wo.id,
                operations.c.kind == DraftKind.COMPLETE.value,
                operation_lines.c.billable.is_(True),
            )
            .order_by(operation_lines.c.line_no)
            .limit(1)
        )
        .mappings()
        .first()
    )
    if comp_row is None:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="No billable completion invoice exists for this work order",
        )
    reason = request.reason.strip()
    if not reason:
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="Credit note reason is required")
    amount = request.amount_paise
    if type(amount) is not int or amount <= 0:
        return ToolError(
            code=ErrorCode.QTY_OUT_OF_RANGE,
            message="Credit note amount must be a positive integer",
        )

    body = DraftBody(
        work_order_id=wo.id,
        kind=DraftKind.CREDIT_NOTE.value,
        lines=[
            DraftLine(
                part_id=comp_row["part_id"],
                qty=1,
                warehouse_id=comp_row["warehouse_id"],
                billable=True,
                coverage="excluded",
                rate_paise=amount,
                amount_paise=amount,
            )
        ],
        rules_version=RULES_VERSION,
        notes=json.dumps({"amount_paise": amount, "reason": reason}),
    )
    digest = canonical_hash(body)
    if editing and draft is not None and digest == draft.state.canonical_hash:
        return PatchResult(
            draft_id=draft.id,
            version=draft.state.version,
            canonical_hash=digest,
            lines=body.lines,
            changed=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, DraftKind.CREDIT_NOTE),
        )

    existing = draft if editing else None
    draft_id, version = _write_draft(conn, wo, DraftKind.CREDIT_NOTE, existing, body, digest)
    superseded = _supersede_for_edit(conn, wo, draft_id, version, request.ctx) if existing else 0
    new_phase = store.phase_of(conn, store.load_draft(conn, draft_id))
    audit.record(
        conn,
        _correlation(request.ctx),
        actor_id,
        "draft.credit_note_proposed",
        {"draft_id": draft_id, "version": version, "hash": digest, "amount_paise": amount},
    )
    bus.publish(
        conn,
        Event.DRAFT_PATCHED,
        work_order_id=wo.id,
        draft_id=draft_id,
        version=version,
        correlation_id=_correlation(request.ctx),
        data={"kind": DraftKind.CREDIT_NOTE.value, "hash": digest, "total_paise": amount},
    )
    return PatchResult(
        draft_id=draft_id,
        version=version,
        canonical_hash=digest,
        lines=body.lines,
        changed=True,
        superseded_approvals=superseded,
        phase=new_phase.value,
        allowed_tools=allowed_tools(new_phase, DraftKind.CREDIT_NOTE),
    )
