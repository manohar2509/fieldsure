"""Ops view and retry of ERP deliveries (change request 33).

A retry only asks the worker to deliver an already authorised event again, with the same event
id, so the ERP's lookup-before-create finds anything the first attempt made. It creates no
business fact.
"""
from __future__ import annotations

from sqlalchemy import Connection

from services.core.db.repo import audit, erp_deliveries
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import ErpDelivery, ErpDeliveryRetried
from services.core.domain.vocab import OutboxStatus


class UnknownDelivery(Exception):
    pass


def listing(conn: Connection, status: str, limit: int) -> list[ErpDelivery]:
    return [ErpDelivery.model_validate(r) for r in erp_deliveries.listing(conn, status, limit)]


def retry(conn: Connection, actor_id: str, event_id: str) -> ErpDeliveryRetried | ToolError:
    """Call inside a write transaction. The row lock makes two retries one flip and one refusal."""
    row = erp_deliveries.lock(conn, event_id)
    if row is None:
        raise UnknownDelivery(event_id)
    if row["status"] != OutboxStatus.FAILED:
        return ToolError(code=ErrorCode.ILLEGAL_STATE,
                         message=f"Only a failed delivery can be retried; this one is "
                                 f"{str(row['status']).lower()}")
    erp_deliveries.reset_to_pending(conn, row["id"])
    previous = row["last_error"]
    audit.record(conn, event_id, actor_id, "erp.delivery_retry", {
        "event_id": event_id, "work_order_id": row["work_order_id"],
        "previous_error": None if previous is None else previous[:erp_deliveries.ERROR_CHARS]})
    return ErpDeliveryRetried(event_id=event_id, status=OutboxStatus.PENDING)
