"""Read the invoice state from the ERP and keep the job's copy current (CR41).

The ERP is the source of truth: draft, submitted, paid, overdue. The worker only reads it. A status
word we do not map (Cancelled, a return) leaves the state alone, and an unreachable ERP changes
nothing. Only invoices that are not yet paid are asked about.
"""
from __future__ import annotations

import logging

from sqlalchemy import Engine, select

from services.core.db.repo import invoices as invoices_repo
from services.core.db.repo import store
from services.core.db.tables import invoices
from services.core.domain import invoice as invoice_domain
from services.core.domain.vocab import InvoiceState
from services.worker.erp.base import ErpAdapter, ErpError, ErpRef

log = logging.getLogger(__name__)


def reconcile(engine: Engine, erp: ErpAdapter) -> int:
    """Returns how many invoices changed state."""
    with engine.connect() as conn:
        rows = conn.execute(select(invoices.c.work_order_id, invoices.c.erp_doctype,
                                   invoices.c.erp_name)
                            .where(invoices.c.state != InvoiceState.PAID.value)).all()
    changed = 0
    for row in rows:
        try:
            status = erp.invoice_status(ErpRef(row.erp_doctype, row.erp_name))
        except ErpError:
            log.exception("could not read invoice %s", row.erp_name)
            continue
        state = invoice_domain.state_from_erp(status.status) if status else None
        if state is None:
            continue
        with engine.begin() as conn:
            store.lock_work_order(conn, row.work_order_id)
            if invoices_repo.set_state(conn, row.work_order_id, state):
                changed += 1
    return changed
