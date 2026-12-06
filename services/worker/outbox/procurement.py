"""Follow purchase requests in the ERP and update the part's state in FieldSure (CR37).

The ERP Purchase Receipt is the source of truth for "received". Only lines whose Material Request
row is SYNCED are asked about. States only move forward, so a later Ops tap or a stale ERP read
never undoes a receipt. The ERP's item lead time, when set, replaces the per-part default.
"""
from __future__ import annotations

import logging

from sqlalchemy import Engine, and_, select, update

from services.core.db.repo import procurement as procurement_repo
from services.core.db.repo import store
from services.core.db.tables import outbox, reservation_lines, work_orders
from services.core.domain import procurement
from services.core.domain.vocab import Fulfilment, OutboxStatus, ReceivedVia, WorkOrderStatus
from services.worker.erp.base import ErpAdapter, ErpError

log = logging.getLogger(__name__)
ACTOR = "worker"


def reconcile(engine: Engine, erp: ErpAdapter) -> int:
    """Returns how many lines changed."""
    r = reservation_lines.c
    with engine.connect() as conn:
        rows = conn.execute(
            select(r.reservation_id, r.original_operation_id, r.original_line_no, r.fulfilment,
                   r.eta_days_min, r.eta_days_max)
            .select_from(
                reservation_lines
                .join(work_orders, work_orders.c.id == r.work_order_id)
                .join(outbox, and_(
                    outbox.c.event_id == r.original_operation_id + ":procurement",
                    outbox.c.status == OutboxStatus.SYNCED)))
            .where(r.fulfilment.in_([Fulfilment.REQUESTED.value, Fulfilment.ORDERED.value]),
                   r.remaining_qty > 0, work_orders.c.status == WorkOrderStatus.AUTHORISED)
        ).all()
    changed = 0
    for row in rows:
        event_id = f"{row.original_operation_id}:procurement:{row.original_line_no}"
        try:
            status = erp.part_request_status(event_id)
        except ErpError:
            log.exception("could not read purchase request %s", event_id)
            continue
        if status is None:
            continue
        eta = procurement.erp_lead_range(status.lead_time_days) if status.lead_time_days else None
        with engine.begin() as conn:
            work_order_id = conn.execute(select(r.work_order_id).where(
                r.reservation_id == row.reservation_id)).scalar_one()
            store.lock_work_order(conn, work_order_id)
            if procurement_repo.advance(
                    conn, row.reservation_id, Fulfilment(status.state), actor=ACTOR,
                    via=ReceivedVia.ERP, eta=eta):
                changed += 1
            elif eta is not None and status.state == row.fulfilment and eta != (
                    row.eta_days_min, row.eta_days_max):
                conn.execute(update(reservation_lines).where(
                    r.reservation_id == row.reservation_id, r.fulfilment == row.fulfilment
                ).values(eta_days_min=eta[0], eta_days_max=eta[1]))
    return changed
