"""Move a procurement line forward (CR37). Used by Ops (a tap) and by the worker (ERP status).

The caller holds the work order lock. The state only moves forward; a line that is already at or
past the new state is left alone and the call says so.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Connection, select, update

from services.core.db.repo import audit, bus
from services.core.db.tables import reservation_lines, work_orders
from services.core.domain import procurement
from services.core.domain.events import Event
from services.core.domain.vocab import Fulfilment, ReceivedVia, WorkOrderStatus


def waiting_work_orders(conn: Connection, work_order_ids: list[str] | None = None) -> set[str]:
    """Authorised jobs that have a procurement line whose part has not been received."""
    r = reservation_lines.c
    query = (
        select(r.work_order_id)
        .select_from(reservation_lines.join(work_orders, work_orders.c.id == r.work_order_id))
        .where(r.fulfilment.is_not(None), r.fulfilment != Fulfilment.RECEIVED.value,
               r.remaining_qty > 0, work_orders.c.status == WorkOrderStatus.AUTHORISED.value)
        .distinct()
    )
    if work_order_ids is not None:
        query = query.where(r.work_order_id.in_(work_order_ids))
    return set(conn.execute(query).scalars())


def advance(
    conn: Connection,
    reservation_id: str,
    new_state: Fulfilment,
    *,
    actor: str,
    via: ReceivedVia | None = None,
    eta: tuple[int, int] | None = None,
) -> bool:
    """Returns True when the line moved. `via` is required for received."""
    row = conn.execute(
        select(reservation_lines.c.work_order_id, reservation_lines.c.fulfilment,
               reservation_lines.c.part_id, reservation_lines.c.original_line_no)
        .where(reservation_lines.c.reservation_id == reservation_id)
        .with_for_update()).first()
    if row is None or not procurement.can_advance(row.fulfilment, new_state):
        return False
    values: dict[str, object] = {"fulfilment": new_state.value}
    if new_state == Fulfilment.RECEIVED:
        values.update(received_at=datetime.now(UTC), received_by=actor,
                      received_via=(via or ReceivedVia.ERP).value)
    if eta is not None and new_state != Fulfilment.RECEIVED:
        values.update(eta_days_min=eta[0], eta_days_max=eta[1])
    conn.execute(update(reservation_lines)
                 .where(reservation_lines.c.reservation_id == reservation_id).values(**values))
    conn.execute(update(work_orders).where(work_orders.c.id == row.work_order_id)
                 .values(version=work_orders.c.version + 1))
    audit.record(conn, f"procurement:{reservation_id}", actor, f"procurement.{new_state.value}", {
        "work_order_id": row.work_order_id, "part_id": row.part_id,
        "line_no": row.original_line_no, "via": (via.value if via else None)})
    bus.publish(conn, Event.PROCUREMENT_UPDATED, work_order_id=row.work_order_id,
                correlation_id=f"procurement:{reservation_id}",
                data={"state": new_state.value, "via": via.value if via else None})
    return True
