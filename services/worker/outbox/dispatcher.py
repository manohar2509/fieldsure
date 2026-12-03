"""Hold an outbox row lock through external writes; ERP lookup keys cover crash recovery.

Only the earliest unsynced row per work order is eligible. FAILED and SUPERSEDED predecessors
also block successors: only SYNCED proves that ERP accepted the preceding operation.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum

from pydantic import ValidationError
from sqlalchemy import Connection, Engine, exists, func, select, update

from services.core.db.repo import bus
from services.core.db.tables import outbox
from services.core.domain.events import Event
from services.worker.erp.base import ErpAdapter, ErpError, ErpRejected
from services.worker.outbox.payload import Snapshot


class DeliveryState(StrEnum):
    PENDING = "PENDING"
    SYNCED = "SYNCED"
    FAILED = "FAILED"
    SUPERSEDED = "SUPERSEDED"


@dataclass(frozen=True)
class Delivery:
    event_id: str
    state: str
    retry_seconds: int = 0


def pending_events(conn: Connection, limit: int = 100) -> list[str]:
    previous = outbox.alias("previous")
    blocked = exists(select(previous.c.id).where(
        previous.c.work_order_id == outbox.c.work_order_id,
        previous.c.seq < outbox.c.seq, previous.c.status != DeliveryState.SYNCED))
    return list(conn.execute(select(outbox.c.event_id).where(
        outbox.c.status == DeliveryState.PENDING, ~blocked,
    ).order_by(outbox.c.id).limit(limit)).scalars())


def deliver(engine: Engine, erp: ErpAdapter, event_id: str) -> Delivery:
    with engine.begin() as conn:
        row = conn.execute(select(outbox).where(outbox.c.event_id == event_id)
                           .with_for_update()).mappings().first()
        if row is None:
            return Delivery(event_id, "missing")
        if row["status"] != DeliveryState.PENDING:
            return Delivery(event_id, row["status"])
        predecessor = conn.execute(select(outbox.c.id).where(
            outbox.c.work_order_id == row["work_order_id"], outbox.c.seq < row["seq"],
            outbox.c.status != DeliveryState.SYNCED).limit(1)).first()
        if predecessor:
            return Delivery(event_id, "blocked", 5)
        attempts = row["attempts"] + 1
        try:
            snapshot = Snapshot.model_validate(row["payload"])
            if (snapshot.event_id != event_id or snapshot.seq != row["seq"]
                    or snapshot.work_order.id != row["work_order_id"]
                    or snapshot.kind != row["kind"]):
                raise ErpRejected("outbox identity differs from its snapshot")
            refs = authorise(erp, snapshot)
        except (ErpError, ValidationError) as err:
            retryable = isinstance(err, ErpError) and err.retryable
            state = DeliveryState.PENDING if retryable else DeliveryState.FAILED
            conn.execute(update(outbox).where(outbox.c.id == row["id"]).values(
                status=state, attempts=attempts, last_error=str(err)[:2000]))
            if not retryable:
                _publish(conn, row, "failed")
            return Delivery(event_id, state, min(300, 2 ** min(attempts, 9)) if retryable else 0)
        conn.execute(update(outbox).where(outbox.c.id == row["id"]).values(
            status=DeliveryState.SYNCED, attempts=attempts, erp_ref=json.dumps(refs),
            last_error=None, synced_at=func.clock_timestamp()))
        _publish(conn, row, "synced")
        return Delivery(event_id, DeliveryState.SYNCED)


def _publish(conn, row, state):
    payload = row["payload"] if isinstance(row["payload"], dict) else {}
    draft = payload.get("draft")
    draft = draft if isinstance(draft, dict) else {}
    bus.publish(conn, Event.ERP_SYNC, work_order_id=row["work_order_id"],
                correlation_id=row["event_id"], draft_id=draft.get("id"),
                version=draft.get("version"),
                data={"operation_id": payload.get("operation_id"), "state": state})


def authorise(erp: ErpAdapter, snapshot: Snapshot) -> dict:
    refs: dict = {"reservations": [], "unsupported_procurement": []}
    for line in snapshot.lines:
        if not line.reserve:
            refs["unsupported_procurement"].append(line.line_no)
            continue
        ref = erp.reserve(f"{snapshot.event_id}:reservation:{line.line_no}",
                          snapshot.work_order.id, line.part_id, line.warehouse_id, line.qty)
        refs["reservations"].append({"line_no": line.line_no, **vars(ref)})
    billable = [{**line.model_dump(), "client_id": snapshot.work_order.client_id}
                for line in snapshot.lines if line.billable]
    # No billable lines means there is no quotation to raise.
    if billable:
        refs["quotation"] = vars(erp.create_quotation(
            f"{snapshot.event_id}:quotation", snapshot.work_order.id, billable))
    refs["visit"] = vars(erp.upsert_visit(f"{snapshot.event_id}:visit", snapshot.work_order.id,
                                         snapshot.model_dump(by_alias=True)))
    return refs
