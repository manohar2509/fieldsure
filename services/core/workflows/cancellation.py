"""propose_cancellation: create or revise a CANCEL_LINES draft from active reservations."""

from __future__ import annotations

from sqlalchemy import Connection, insert, select, update

from services.core.db.repo import audit, bus, store
from services.core.db.tables import confirmations, draft_versions, drafts, operations, warehouses
from services.core.domain import split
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
    ProposeCancellation,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.events import Event
from services.core.domain.results import PatchResult
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.vocab import DraftKind, DraftStatus, Role, WorkOrderStatus
from services.core.workflows.jobs import not_assigned

TOOL = "propose_cancellation"


def _correlation(ctx: ToolContext) -> str:
    return f"{ctx.session_id}:{ctx.turn_id}"


def _write_cancel_draft(
    conn: Connection,
    wo: store.WorkOrder,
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
                    kind=DraftKind.CANCEL.value,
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


def propose_cancellation(
    conn: Connection,
    actor_id: str,
    work_order_id: str,
    request: ProposeCancellation,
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
    rejected = check_gate(TOOL, phase, draft.state.version if draft else None, draft_kind)
    if rejected is not None:
        return rejected

    editing_cancel = (
        draft is not None
        and draft.kind == DraftKind.CANCEL
        and draft.state.status != DraftStatus.COMMITTED
    )
    if draft is None:
        if request.ctx.expected_version not in (None, 0):
            return ToolError(
                code=ErrorCode.STALE_VERSION,
                message="There is no draft yet",
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )
    elif editing_cancel:
        assert draft is not None
        if request.ctx.draft_id is None:
            return ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message=f"A cancellation draft already exists (draft_id {draft.id}). Read it first",
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )
        if request.ctx.expected_version != draft.state.version:
            return ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed. Read it again before proposing",
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )
    else:
        if request.ctx.draft_id is not None and request.ctx.expected_version != draft.state.version:
            return ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed. Read it again before proposing",
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )
        if request.ctx.draft_id is None and request.ctx.expected_version not in (
            None,
            0,
            draft.state.version,
        ):
            return ToolError(
                code=ErrorCode.STALE_VERSION,
                current_version=draft.state.version,
                message="The draft changed. Read it again before proposing",
                phase=phase.value,
                allowed_tools=allowed_tools(phase, draft_kind),
            )

    if wo.status != WorkOrderStatus.AUTHORISED:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="Only an authorised work order can be cancelled",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )
    if request.expected_work_order_version != wo.version:
        return ToolError(
            code=ErrorCode.STALE_VERSION,
            current_version=wo.version,
            message="The work order changed. Read job context again.",
            phase=phase.value,
            allowed_tools=allowed_tools(phase, draft_kind),
        )

    if len(set(request.part_ids)) != len(request.part_ids):
        return ToolError(code=ErrorCode.DUPLICATE_LINE, message="Duplicate part in cancellation")
    quantities = request.quantities or {}
    if not set(quantities).issubset(set(request.part_ids)):
        return ToolError(
            code=ErrorCode.UNKNOWN_LINE,
            message="Quantities contain parts that were not selected",
        )

    reservations = store.load_reservations(conn, wo.id, request.original_operation_id)
    if not reservations:
        return ToolError(
            code=ErrorCode.ILLEGAL_STATE,
            message="No active reservation found for that operation",
        )
    by_part: dict[str, list] = {}
    for r in reservations:
        by_part.setdefault(r.part_id, []).append(r)
    kinds = dict(conn.execute(select(warehouses.c.id, warehouses.c.kind)).all())
    selections: list[PolicySelection] = []
    for part_id in request.part_ids:
        portions = by_part.get(part_id)
        if not portions:
            return ToolError(
                code=ErrorCode.UNKNOWN_LINE,
                message=f"{part_id} is not on {request.original_operation_id}",
            )
        room = {r.reservation_id: r.remaining_qty - r.dispatched_qty for r in portions}
        # A part split over sources is cancelled from what is only on order first, then the
        # depot, then the van (S1d). Without a quantity every portion that can be cancelled is.
        order = {w: i for i, w in enumerate(split.cancel_order(
            kinds, [r.warehouse_id for r in portions]))}
        portions = sorted(portions, key=lambda r: (order[r.warehouse_id], r.original_line_no))
        wanted = quantities.get(part_id)
        if wanted is None:
            take = {r.reservation_id: room[r.reservation_id] for r in portions}
        else:
            left, take = wanted, {}
            for r in portions:
                take[r.reservation_id] = min(left, room[r.reservation_id])
                left -= take[r.reservation_id]
            if left > 0:
                return ToolError(
                    code=ErrorCode.OVER_RELEASE,
                    message=f"No cancellable quantity left for {part_id}",
                )
        chosen = [r for r in portions if take[r.reservation_id] > 0]
        if not chosen:
            return ToolError(
                code=ErrorCode.OVER_RELEASE,
                message=f"No cancellable quantity left for {part_id}",
            )
        for r in chosen:
            selections.append(
                PolicySelection(
                    original_operation_id=request.original_operation_id,
                    original_line_no=r.original_line_no,
                    reservation_id=r.reservation_id,
                    qty=take[r.reservation_id],
                )
            )

    decision = evaluate_cancellation(
        request.original_operation_id,
        request.expected_work_order_version,
        wo.version,
        reservations,
        selections,
    )
    if isinstance(decision, ToolError):
        return decision

    orig_draft_id = conn.execute(
        select(operations.c.draft_id).where(operations.c.id == request.original_operation_id)
    ).scalar_one_or_none()
    orig_draft = store.load_draft(conn, str(orig_draft_id)) if orig_draft_id else None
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
        contract_id=orig_draft.body.contract_id if orig_draft else None,
        rules_version=RULES_VERSION,
        notes=draft.body.notes if editing_cancel and draft is not None else "",
        cancellation=CancellationMetadata(
            original_operation_id=decision.original_operation_id,
            expected_work_order_version=decision.work_order_version,
            reason=request.reason,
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
    digest = canonical_hash(body)

    if editing_cancel and draft is not None and digest == draft.state.canonical_hash:
        return PatchResult(
            draft_id=draft.id,
            version=draft.state.version,
            canonical_hash=digest,
            lines=body.lines,
            changed=False,
            phase=phase.value,
            allowed_tools=allowed_tools(phase, DraftKind.CANCEL),
            cancellation=body.cancellation,
            remaining_total_paise=decision.remaining_total_paise,
        )

    existing = draft if editing_cancel else None
    draft_id, version = _write_cancel_draft(conn, wo, existing, body, digest)
    if existing is not None:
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
                correlation_id=_correlation(request.ctx),
                data={"state": "closed", "nonce": nonce, "reason": "superseded"},
            )

    new_phase = store.phase_of(conn, store.load_draft(conn, draft_id))
    audit.record(
        conn,
        _correlation(request.ctx),
        actor_id,
        "draft.cancel_proposed",
        {
            "draft_id": draft_id,
            "version": version,
            "hash": digest,
            "original_operation_id": request.original_operation_id,
            "released_paise": decision.released_paise,
            "remaining_total_paise": decision.remaining_total_paise,
        },
    )
    bus.publish(
        conn,
        Event.DRAFT_PATCHED,
        work_order_id=wo.id,
        draft_id=draft_id,
        version=version,
        correlation_id=_correlation(request.ctx),
        data={
            "kind": DraftKind.CANCEL.value,
            "hash": digest,
            "total_paise": decision.released_paise,
            "remaining_total_paise": decision.remaining_total_paise,
        },
    )
    return PatchResult(
        draft_id=draft_id,
        version=version,
        canonical_hash=digest,
        lines=body.lines,
        changed=True,
        phase=new_phase.value,
        allowed_tools=allowed_tools(new_phase, DraftKind.CANCEL),
        cancellation=body.cancellation,
        remaining_total_paise=decision.remaining_total_paise,
    )
