"""Server snapshots, version checks and rule evaluation shared by all save paths."""

from datetime import UTC, datetime

from sqlalchemy import Connection, func, select

from services.core.db.repo import bus, store
from services.core.db.repo import invoices as invoices_repo
from services.core.db.tables import (
    clients,
    contract_coverage,
    contracts,
    equipment,
    equipment_parts,
    inventory,
    operation_lines,
    operations,
    parts,
    stock_mirror,
    warehouses,
)
from services.core.domain import procurement
from services.core.domain.cancellation import (
    CancellationSelection as PolicySelection,
)
from services.core.domain.cancellation import evaluate_cancellation
from services.core.domain.contracts import (
    RULES_VERSION,
    CancellationMetadata,
    CancellationSelection,
    DraftBody,
    DraftLine,
    ErrorCode,
    Finding,
    RuleId,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.events import Event
from services.core.domain.results import ValidateReply
from services.core.domain.rules import pricing
from services.core.domain.rules.evaluate import Snapshot, evaluate
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.stock import STOCK_MIRROR_FRESH_FOR
from services.core.domain.vocab import DraftKind, InvoiceState, Role, WorkOrderStatus
from services.core.workflows.jobs import not_assigned


def target(conn, actor_id, work_order_id, ctx: ToolContext, fences: Fences, tool):
    error = check_fences(fences, actor_id, ctx)
    if error:
        return error
    wo = store.lock_work_order(conn, work_order_id)
    user = store.get_user(conn, actor_id)
    if wo is None or user is None or not store.can_access(user, wo) or user.role != Role.TECHNICIAN:
        return not_assigned()
    draft = store.load_draft(conn, ctx.draft_id or "", lock=True)
    if draft is None or draft.work_order_id != wo.id:
        return not_assigned()
    phase = store.phase_of(conn, draft)
    if ctx.expected_version != draft.state.version:
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=draft.state.version,
            message="The draft changed",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft.kind),
        )
    error = check_gate(tool, phase, draft.state.version, draft.kind)
    return error if error else (wo, draft, phase)


def snapshot(conn: Connection, wo: store.WorkOrder, lock: bool = False) -> Snapshot:
    fitted = store.fitted_parts(conn, wo.serial_no)
    if lock:
        # Policy locks precede inventory. Restrict locks to this visit's asset and catalogue.
        conn.execute(
            select(clients).where(clients.c.id == wo.client_id).with_for_update(read=True)
        ).all()
        asset = (
            conn.execute(
                select(equipment)
                .where(equipment.c.serial_no == wo.serial_no)
                .with_for_update(read=True)
            )
            .mappings()
            .one()
        )
        if asset["contract_id"]:
            conn.execute(
                select(contracts)
                .where(contracts.c.id == asset["contract_id"])
                .with_for_update(read=True)
            ).all()
            conn.execute(
                select(contract_coverage)
                .where(contract_coverage.c.contract_id == asset["contract_id"])
                .order_by(contract_coverage.c.part_id)
                .with_for_update(read=True)
            ).all()
        conn.execute(
            select(equipment_parts)
            .where(equipment_parts.c.serial_no == wo.serial_no)
            .order_by(equipment_parts.c.part_id)
            .with_for_update(read=True)
        ).all()
        conn.execute(
            select(parts)
            .where(parts.c.id.in_(fitted))
            .order_by(parts.c.id)
            .with_for_update(read=True)
        ).all()
    stock_query = (
        select(inventory)
        .where(inventory.c.part_id.in_(fitted))
        .order_by(inventory.c.warehouse_id, inventory.c.part_id)
    )
    rows = conn.execute(stock_query.with_for_update() if lock else stock_query).all()
    mirror_rows = conn.execute(
        select(stock_mirror).where(
            stock_mirror.c.part_id.in_(fitted),
            stock_mirror.c.fetched_at > func.clock_timestamp() - STOCK_MIRROR_FRESH_FOR,
        )
    ).all()
    mirror_available = {
        (r.warehouse_id, r.part_id): max(0, r.actual_qty - r.reserved_qty)
        for r in mirror_rows
    }
    committed = conn.execute(
        select(
            func.coalesce(func.sum(operation_lines.c.qty * operation_lines.c.unit_price_paise), 0)
        )
        .select_from(
            operation_lines.join(
                operations, operations.c.id == operation_lines.c.operation_id
            ).join(store.drafts, store.drafts.c.id == operations.c.draft_id)
        )
        .where(
            store.drafts.c.work_order_id == wo.id,
            operations.c.kind == "authorise",
            operation_lines.c.billable.is_(True),
        )
    ).scalar_one()
    cancelled = conn.execute(
        select(
            func.coalesce(func.sum(operation_lines.c.qty * operation_lines.c.unit_price_paise), 0)
        )
        .select_from(
            operation_lines.join(
                operations, operations.c.id == operation_lines.c.operation_id
            ).join(store.drafts, store.drafts.c.id == operations.c.draft_id)
        )
        .where(
            store.drafts.c.work_order_id == wo.id,
            operations.c.kind == "cancel",
            operation_lines.c.billable.is_(True),
        )
    ).scalar_one()
    history: dict[str, list[tuple[str, int]]] = {}
    query = (
        select(operation_lines.c.part_id, store.drafts.c.work_order_id, operations.c.committed_at)
        .select_from(
            operation_lines.join(operations, operations.c.id == operation_lines.c.operation_id)
            .join(store.drafts, store.drafts.c.id == operations.c.draft_id)
            .join(store.work_orders, store.work_orders.c.id == store.drafts.c.work_order_id)
        )
        .where(
            store.work_orders.c.serial_no == wo.serial_no,
            store.work_orders.c.id != wo.id,
            operations.c.kind == "authorise",
        )
    )
    now = datetime.now(UTC)
    for row in conn.execute(query):
        days = (now - row.committed_at).days
        if 0 <= days <= 90:
            history.setdefault(row.part_id, []).append((row.work_order_id, days))
    return Snapshot(
        limits=dict(store.load_catalog(conn, wo.serial_no).limits),
        fitted=store.fitted_parts(conn, wo.serial_no),
        stock={
            (r.warehouse_id, r.part_id): min(
                r.on_hand - r.reserved,
                mirror_available.get((r.warehouse_id, r.part_id), r.on_hand - r.reserved),
            )
            for r in rows
        },
        sources=dict(conn.execute(select(warehouses.c.id, warehouses.c.kind)).all()),
        tech_cap_paise=wo.tech_cap_paise,
        client_cap_paise=store.client_summary(conn, wo.client_id)[1],
        committed_paise=max(0, int(committed) - int(cancelled)),
        history=history,
        part_cost_paise={
            r.id: (r.purchase_cost_paise if r.purchase_cost_paise is not None
                   else r.unit_price_paise)
            for r in conn.execute(
                select(parts.c.id, parts.c.purchase_cost_paise, parts.c.unit_price_paise))
        },
        procurement_limit_paise=procurement.cost_limit_paise(),
        labour_limits={
            rc.service_id: (rc.min_qty, rc.max_qty)
            for rc in store.load_rate_cards(conn, serial_no=wo.serial_no)
        },
    )


def _evaluated_cancellation(conn, wo, draft, snap):
    snap = snap or snapshot(conn, wo)
    phase = store.phase_of(conn, draft)
    meta = draft.body.cancellation
    if wo.status != WorkOrderStatus.AUTHORISED or meta is None:
        return draft.body, ValidateReply(
            ok=False,
            version=draft.state.version,
            canonical_hash=draft.state.canonical_hash,
            findings=[
                Finding(
                    rule=RuleId.R10,
                    severity="block",
                    code=ErrorCode.ILLEGAL_STATE,
                    message="This job is not open for cancellation",
                )
            ],
            total_paise=sum(ln.amount_paise for ln in draft.body.lines),
            needs_manager=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft.kind),
        ), snap
    reservations = store.load_reservations(conn, wo.id, meta.original_operation_id)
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
        return draft.body, ValidateReply(
            ok=False,
            version=draft.state.version,
            canonical_hash=draft.state.canonical_hash,
            findings=[
                Finding(
                    rule=RuleId.R10,
                    severity="block",
                    code=decision.code,
                    message=decision.message,
                )
            ],
            total_paise=sum(ln.amount_paise for ln in draft.body.lines),
            needs_manager=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft.kind),
        ), snap
    body = DraftBody(
        work_order_id=wo.id,
        kind=DraftKind.CANCEL.value,
        lines=[
            DraftLine(
                part_id=rel.line.part_id,
                qty=rel.qty,
                warehouse_id=rel.line.warehouse_id,
                billable=rel.line.billable,
                coverage="excluded" if rel.line.billable else "covered",
                rate_paise=rel.line.rate_paise,
                amount_paise=rel.amount_paise,
            )
            for rel in decision.releases
        ],
        contract_id=draft.body.contract_id,
        rules_version=draft.body.rules_version,
        notes=draft.body.notes,
        cancellation=CancellationMetadata(
            original_operation_id=decision.original_operation_id,
            expected_work_order_version=decision.work_order_version,
            reason=meta.reason,
            selections=[
                CancellationSelection(
                    original_line_no=rel.line.original_line_no,
                    reservation_id=rel.line.reservation_id,
                    qty=rel.qty,
                )
                for rel in decision.releases
            ],
            remaining_total_paise=decision.remaining_total_paise,
        ),
    )
    result = ValidateReply(
        ok=True,
        version=draft.state.version,
        canonical_hash=canonical_hash(body),
        findings=[],
        total_paise=decision.released_paise,
        needs_manager=False,
        phase=phase.value,
        allowed_tools=allowed_tools(phase, draft.kind),
    )
    return body, result, snap


def _evaluated_completion(conn, wo, draft, snap):
    from services.core.workflows.completion import compute_discrepancy

    snap = snap or snapshot(conn, wo)
    phase = store.phase_of(conn, draft)
    if wo.status not in (WorkOrderStatus.AUTHORISED, WorkOrderStatus.COMPLETION_REVIEW):
        return draft.body, ValidateReply(
            ok=False,
            version=draft.state.version,
            canonical_hash=draft.state.canonical_hash,
            findings=[
                Finding(
                    rule=RuleId.R10,
                    severity="block",
                    code=ErrorCode.ILLEGAL_STATE,
                    message="This job is not open for completion",
                )
            ],
            total_paise=sum(ln.amount_paise for ln in draft.body.lines),
            needs_manager=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft.kind),
        ), snap

    reservations = store.load_reservations(conn, wo.id)
    expected_by_key: dict[tuple[str, str], int] = {}
    for r in reservations:
        key = (r.part_id, r.warehouse_id)
        expected_by_key[key] = expected_by_key.get(key, 0) + r.remaining_qty
    findings: list[Finding] = []
    for ln in draft.body.lines:
        wh = ln.warehouse_id or ""
        if snap.sources.get(wh) == "procurement":
            continue
        extra = max(0, ln.qty - expected_by_key.get((ln.part_id, wh), 0))
        if extra > 0 and snap.stock.get((wh, ln.part_id), 0) < extra:
            findings.append(
                Finding(
                    rule=RuleId.R07,
                    severity="block",
                    code=ErrorCode.INSUFFICIENT_STOCK,
                    message=f"Insufficient unreserved stock for extra {ln.part_id} at {wh}",
                )
            )
    discrepancy = compute_discrepancy(reservations, draft.body.lines)
    total = sum(ln.amount_paise for ln in draft.body.lines)
    if total > snap.client_cap_paise:
        findings.append(
            Finding(
                rule=RuleId.R09,
                severity="block",
                code=ErrorCode.CLIENT_CAP_EXCEEDED,
                message="Completion total exceeds client pre-approval cap",
            )
        )
    if discrepancy is not None:
        findings.append(
            Finding(
                rule=RuleId.R10,
                severity="warn",
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Completion quantities differ from authorised reservation",
            )
        )
    return draft.body, ValidateReply(
        ok=not any(f.severity == "block" for f in findings),
        version=draft.state.version,
        canonical_hash=canonical_hash(draft.body),
        findings=findings,
        total_paise=total,
        needs_manager=any(f.severity == "warn" for f in findings),
        phase=phase.value,
        allowed_tools=allowed_tools(phase, draft.kind),
    ), snap


def _evaluated_credit_note(conn, wo, draft, snap):
    import json

    snap = snap or snapshot(conn, wo)
    phase = store.phase_of(conn, draft)
    findings: list[Finding] = []
    meta = json.loads(draft.body.notes or "{}") if draft.body.notes.startswith("{") else {}
    amount = int(meta.get("amount_paise", 0))
    invoiced = conn.execute(
        select(
            func.coalesce(func.sum(operation_lines.c.qty * operation_lines.c.unit_price_paise), 0)
        )
        .select_from(
            operation_lines.join(
                operations, operations.c.id == operation_lines.c.operation_id
            ).join(store.drafts, store.drafts.c.id == operations.c.draft_id)
        )
        .where(
            store.drafts.c.work_order_id == wo.id,
            operations.c.kind == DraftKind.COMPLETE.value,
            operation_lines.c.billable.is_(True),
        )
    ).scalar_one()
    credited = conn.execute(
        select(
            func.coalesce(func.sum(operation_lines.c.qty * operation_lines.c.unit_price_paise), 0)
        )
        .select_from(
            operation_lines.join(
                operations, operations.c.id == operation_lines.c.operation_id
            ).join(store.drafts, store.drafts.c.id == operations.c.draft_id)
        )
        .where(
            store.drafts.c.work_order_id == wo.id,
            operations.c.kind == DraftKind.CREDIT_NOTE.value,
        )
    ).scalar_one()
    remaining_creditable = max(0, int(invoiced) - int(credited))
    if wo.status != WorkOrderStatus.COMPLETED:
        findings.append(
            Finding(
                rule=RuleId.R10,
                severity="block",
                code=ErrorCode.ILLEGAL_STATE,
                message="Credit note requires a completed work order",
            )
        )
    elif (invoice_row := invoices_repo.get(conn, wo.id)) is not None and (
            invoice_row["state"] == InvoiceState.DRAFT_PENDING_REVIEW):
        findings.append(
            Finding(
                rule=RuleId.R10,
                severity="block",
                code=ErrorCode.ILLEGAL_STATE,
                message="The invoice is waiting for office review. Credit it after it is submitted",
            )
        )
    elif amount <= 0 or amount > remaining_creditable:
        findings.append(
            Finding(
                rule=RuleId.R09,
                severity="block",
                code=ErrorCode.QTY_OUT_OF_RANGE,
                message="Credit note amount exceeds remaining invoiced balance",
            )
        )
    else:
        findings.append(
            Finding(
                rule=RuleId.R10,
                severity="warn",
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Credit note requires manager approval",
            )
        )
    return draft.body, ValidateReply(
        ok=not any(f.severity == "block" for f in findings),
        version=draft.state.version,
        canonical_hash=canonical_hash(draft.body),
        findings=findings,
        total_paise=amount,
        needs_manager=any(f.severity == "warn" for f in findings),
        phase=phase.value,
        allowed_tools=allowed_tools(phase, draft.kind),
    ), snap


def evaluated(conn, wo, draft, snap=None):
    if draft.kind == DraftKind.CANCEL:
        return _evaluated_cancellation(conn, wo, draft, snap)
    if draft.kind == DraftKind.COMPLETE:
        return _evaluated_completion(conn, wo, draft, snap)
    if draft.kind == DraftKind.CREDIT_NOTE:
        return _evaluated_credit_note(conn, wo, draft, snap)
    inputs = store.load_pricing_inputs(conn, wo.serial_no)
    body = DraftBody(
        **{
            **draft.body.model_dump(),
            "lines": pricing.price_lines(draft.body.lines, inputs),
            "contract_id": inputs.contract_id,
            "rules_version": RULES_VERSION,
        }
    )
    snap = snap or snapshot(conn, wo)
    findings = evaluate(body, snap)
    phase = store.phase_of(conn, draft)
    result = ValidateReply(
        ok=not any(f.severity == "block" for f in findings),
        version=draft.state.version,
        canonical_hash=canonical_hash(body),
        findings=findings,
        total_paise=sum(ln.amount_paise for ln in body.lines),
        needs_manager=any(f.severity == "warn" for f in findings),
        phase=phase.value,
        allowed_tools=allowed_tools(phase),
    )
    return body, result, snap


def announce(conn, wo, draft, result, snap, stage="validate"):
    bus.publish(
        conn,
        Event.RULES_EVALUATED,
        work_order_id=wo.id,
        draft_id=draft.id,
        version=draft.state.version,
        correlation_id=draft.id,
        data={
            "stage": stage,
            "ok": result.ok,
            "needs_manager": result.needs_manager,
            "hash": result.canonical_hash,
            "total_paise": result.total_paise,
            "findings": [f.model_dump(mode="json") for f in result.findings],
            "caps": caps(snap),
        },
    )


def caps(snap):
    return {
        "tech_cap_paise": snap.tech_cap_paise,
        "client_cap_paise": snap.client_cap_paise,
        "committed_paise": snap.committed_paise,
    }


def blocker(result):
    first = next((f for f in result.findings if f.severity == "block"), None)
    return ToolError(code=first.code, message=first.message) if first else None


def validate_draft(conn, actor_id, work_order_id, request, fences):
    loaded = target(conn, actor_id, work_order_id, request.ctx, fences, "validate_draft")
    if isinstance(loaded, ToolError):
        return loaded
    wo, draft, _ = loaded
    _, result, snap = evaluated(conn, wo, draft)
    announce(conn, wo, draft, result, snap)
    return result
