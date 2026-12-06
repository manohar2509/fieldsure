"""Ops marks a procurement part received by hand (CR37, owner decision 2).

The ERP Purchase Receipt is the source of truth; this is the override for when the ERP is behind.
The technician has no route to this, and the voice agent has no tool for it.
"""
from __future__ import annotations

from sqlalchemy import Connection, select

from services.core.db.repo import actions, store
from services.core.db.repo import procurement as procurement_repo
from services.core.db.tables import reservation_lines
from services.core.domain import procurement as procurement_domain
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import ProcurementReceived
from services.core.domain.vocab import Fulfilment, ReceivedVia, Role, WorkOrderStatus


def _illegal(message: str) -> ToolError:
    return ToolError(code=ErrorCode.ILLEGAL_STATE, message=message)


def mark_received(
    conn: Connection, actor_id: str, work_order_id: str, original_operation_id: str,
    line_no: int, expected_version: int,
) -> ProcurementReceived | ToolError:
    user = store.get_user(conn, actor_id)
    if user is None or user.role != Role.OPS:
        return ToolError(
            code=ErrorCode.FORBIDDEN, message="Only the office can mark a part received")
    wo = store.lock_work_order(conn, work_order_id)
    if wo is None:
        return ToolError(code=ErrorCode.NOT_ASSIGNED, message="No such job")
    line = conn.execute(
        select(reservation_lines.c.reservation_id, reservation_lines.c.fulfilment,
               reservation_lines.c.remaining_qty, reservation_lines.c.part_id)
        .where(reservation_lines.c.work_order_id == wo.id,
               reservation_lines.c.original_operation_id == original_operation_id,
               reservation_lines.c.original_line_no == line_no).with_for_update()).first()
    if line is None or line.fulfilment is None:
        return _illegal("That line is not a part to order")
    if line.fulfilment == Fulfilment.RECEIVED:
        return ProcurementReceived(replayed=True, work_order_version=wo.version,
                                   part_id=line.part_id, line_no=line_no)
    if wo.status != WorkOrderStatus.AUTHORISED or line.remaining_qty <= 0:
        return _illegal("This job has no part waiting to be received")
    if expected_version != wo.version:
        return ToolError(code=ErrorCode.STALE_VERSION, current_version=wo.version,
                         message="The job changed. Read it again before marking received")
    procurement_repo.advance(conn, line.reservation_id, Fulfilment.RECEIVED,
                             actor=actor_id, via=ReceivedVia.OPS)
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, correlation_id=f"procurement:{line.reservation_id}",
        summary="The office marked the part as received")
    return ProcurementReceived(replayed=False, work_order_version=wo.version + 1,
                               part_id=line.part_id, line_no=line_no)


def waiting_note(conn: Connection, work_order_id: str, language: str | None) -> str:
    """The server-written sentence for a job that waits for a part. Empty when nothing waits."""
    _, views, _ = store.reservation_summary(conn, work_order_id)
    lines = [
        procurement_domain.PartLine(v.name, v.fulfilment, v.eta_days_min, v.eta_days_max)
        for v in views if v.fulfilment is not None and v.remaining_qty > 0
    ]
    return procurement_domain.waiting_note(lines, language)
