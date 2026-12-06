"""confirm_pickup: the technician has collected the reserved depot parts and they are in the van.

One confirmation, no read-back (owner decision, design doc section 9). The server moves the
reservation with the part: stock and the reservation line go from the depot to the technician's
van, `dispatched_qty` advances, and one outbox row asks the ERP for the Material Transfer. The
model and the tap carry no quantity; the server collects exactly what it reserved.

Lock order: live session (shared), work order, reservation lines, inventory sorted by
(warehouse, part).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from services.core.db.repo import actions, audit, bus, erp_deliveries, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import (
    inventory,
    operations,
    outbox,
    parts,
    reservation_lines,
    technician_profiles,
    warehouses,
    work_orders,
)
from services.core.domain.contracts import ConfirmPickup, ErrorCode, ToolContext, ToolError
from services.core.domain.events import Event
from services.core.domain.results import PickupLine, PickupResult
from services.core.domain.state.fences import Fences, check_fences
from services.core.domain.vocab import (
    OutboxKind,
    OutboxStatus,
    Role,
    WarehouseKind,
    WorkOrderStatus,
)
from services.core.workflows.jobs import not_assigned

NOTHING_TO_COLLECT = "There is no part to collect from the depot on this job"
NO_VAN = "No van is set up for you, so the office has to move the part"
REFUSED_AUTHORISATION = (
    "The office has not reserved the part yet. Tell the manager or the office before you collect"
)


def _illegal(message: str) -> ToolError:
    return ToolError(code=ErrorCode.ILLEGAL_STATE, message=message)


def collect_depot_parts(
    conn: Connection,
    actor_id: str,
    work_order_id: str,
    request: ConfirmPickup,
    fences: Fences | None,
) -> PickupResult | ToolError:
    """Voice passes the session fences; a tap passes none and takes the session lock only."""
    ctx: ToolContext = request.ctx
    if fences is not None:
        error = check_fences(fences, actor_id, ctx)
        if error:
            return error
    else:
        PgFences(conn).active_session(actor_id)
    wo = store.lock_work_order(conn, work_order_id)
    user = store.get_user(conn, actor_id)
    if wo is None or user is None or not store.can_access(user, wo) or user.role != Role.TECHNICIAN:
        return not_assigned()
    if wo.status != WorkOrderStatus.AUTHORISED:
        return _illegal("Only an authorised job has parts to collect")

    reservations = store.load_reservations(conn, wo.id, lock=True)
    kinds = dict(conn.execute(select(warehouses.c.id, warehouses.c.kind)).all())
    pending = [
        r for r in reservations
        if r.reserve and kinds.get(r.warehouse_id) == WarehouseKind.DEPOT
        and r.remaining_qty > 0 and r.dispatched_qty == 0
    ]
    names = dict(conn.execute(select(parts.c.id, parts.c.name)).all())
    if not pending:
        done = [r for r in reservations if r.dispatched_qty > 0]
        if done:
            # A second tap or a retried voice call: nothing moves, the answer is the same.
            return PickupResult(
                replayed=True, work_order_version=wo.version,
                lines=[PickupLine(part_id=r.part_id, name=names[r.part_id], qty=r.dispatched_qty)
                       for r in done])
        return _illegal(NOTHING_TO_COLLECT)
    if request.expected_work_order_version != wo.version:
        return ToolError(
            code=ErrorCode.STALE_VERSION, current_version=wo.version,
            message="The job changed. Read it again before collecting")
    if erp_deliveries.refused_authorisation(conn, wo.id) is not None:
        return _illegal(REFUSED_AUTHORISATION)
    van = conn.execute(
        select(technician_profiles.c.van_warehouse_id)
        .where(technician_profiles.c.user_id == actor_id)).scalar_one_or_none()
    if van is None or kinds.get(van) != WarehouseKind.VAN:
        return _illegal(NO_VAN)

    # Inventory, in key order: depot out, van in.
    moves: dict[tuple[str, str], tuple[int, int]] = {}
    for r in pending:
        out = moves.get((r.warehouse_id, r.part_id), (0, 0))
        moves[(r.warehouse_id, r.part_id)] = (out[0] - r.remaining_qty, out[1] - r.remaining_qty)
        into = moves.get((van, r.part_id), (0, 0))  # a part split over two depots lands once
        moves[(van, r.part_id)] = (into[0] + r.remaining_qty, into[1] + r.remaining_qty)
    for (warehouse_id, part_id), (on_hand, reserved) in sorted(moves.items()):
        if on_hand < 0:
            moved = conn.execute(
                update(inventory)
                .where(inventory.c.warehouse_id == warehouse_id, inventory.c.part_id == part_id,
                       inventory.c.on_hand >= -on_hand, inventory.c.reserved >= -reserved)
                .values(on_hand=inventory.c.on_hand + on_hand,
                        reserved=inventory.c.reserved + reserved)
                .returning(inventory.c.part_id)).first()
            if moved is None:
                return ToolError(
                    code=ErrorCode.STOCK_CONFLICT,
                    message="Depot stock changed. Ask the office before you collect")
        else:
            stmt = pg_insert(inventory).values(
                warehouse_id=warehouse_id, part_id=part_id, on_hand=on_hand, reserved=reserved)
            conn.execute(stmt.on_conflict_do_update(
                index_elements=[inventory.c.warehouse_id, inventory.c.part_id],
                set_={"on_hand": inventory.c.on_hand + on_hand,
                      "reserved": inventory.c.reserved + reserved}))

    now = datetime.now(UTC)
    contract_id = store.contract_of(conn, wo.serial_no)
    units = dict(conn.execute(select(parts.c.id, parts.c.unit)).all())
    for op_id in dict.fromkeys(r.original_operation_id for r in pending):
        group = [r for r in pending if r.original_operation_id == op_id]
        op_kind = conn.execute(
            select(operations.c.kind).where(operations.c.id == op_id)).scalar_one()
        seq = conn.execute(select(func.coalesce(func.max(outbox.c.seq), 0) + 1)
                           .where(outbox.c.work_order_id == wo.id)).scalar_one()
        event_id = f"{op_id}:{OutboxKind.PICKUP.value}"
        original_event_id = f"{op_id}:{op_kind}"
        payload = {
            "schema": 1, "event_id": event_id, "operation_id": op_id, "receipt_id": op_id,
            "kind": OutboxKind.PICKUP.value, "seq": seq, "committed_at": now.isoformat(),
            "original_event_id": original_event_id,
            "work_order": {"id": wo.id, "client_id": wo.client_id, "serial_no": wo.serial_no,
                           "contract_id": contract_id, "assigned_to": wo.assigned_to},
            "lines": [{
                "original_line_no": r.original_line_no, "part_id": r.part_id,
                "unit": units[r.part_id], "qty": r.remaining_qty,
                "from_warehouse_id": r.warehouse_id, "to_warehouse_id": van,
                "reservation_event_id": f"{original_event_id}:reservation:{r.original_line_no}",
            } for r in group],
        }
        conn.execute(insert(outbox).values(
            event_id=event_id, work_order_id=wo.id, seq=seq, kind=OutboxKind.PICKUP.value,
            payload=payload, status=OutboxStatus.PENDING))
    for r in pending:
        conn.execute(
            update(reservation_lines)
            .where(reservation_lines.c.reservation_id == r.reservation_id)
            .values(warehouse_id=van, dispatched_qty=r.remaining_qty))
    version = wo.version + 1
    conn.execute(update(work_orders).where(work_orders.c.id == wo.id).values(version=version))

    correlation = f"{ctx.session_id}:{ctx.turn_id}" if fences is not None else f"tap:{wo.id}"
    audit.record(conn, correlation, actor_id, "pickup.confirmed", {
        "work_order_id": wo.id, "van": van, "channel": "voice" if fences is not None else "tap",
        "lines": [{"part_id": r.part_id, "qty": r.remaining_qty, "from": r.warehouse_id}
                  for r in pending]})
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, correlation_id=correlation,
        summary="Parts collected from the depot and moved to your van")
    bus.publish(
        conn, Event.COMMIT_DONE, work_order_id=wo.id, correlation_id=correlation,
        data={"outcome": "PARTS_COLLECTED", "sync": OutboxStatus.PENDING})
    return PickupResult(
        replayed=False, work_order_version=version,
        lines=[PickupLine(part_id=r.part_id, name=names[r.part_id], qty=r.remaining_qty)
               for r in pending])
