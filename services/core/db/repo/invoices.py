"""The invoice row of a work order (CR41). The ERP is the source of truth for the state; this row
holds the numbers the server computed at completion and the last state read from the ERP.

The row appears when the worker has created the Sales Invoice. "Not invoiced" is its absence.
Nothing here is written by the model or by a technician.
"""
from __future__ import annotations

from sqlalchemy import Connection, func, insert, select, update

from services.core.db.tables import clients, invoices, work_orders
from services.core.domain import invoice as invoice_domain
from services.core.domain.results import InvoiceView
from services.core.domain.vocab import InvoiceMode, InvoiceState, WorkOrderStatus


def get(conn: Connection, work_order_id: str, lock: bool = False):
    query = select(invoices).where(invoices.c.work_order_id == work_order_id)
    return conn.execute(query.with_for_update() if lock else query).mappings().first()


def record_created(conn: Connection, *, work_order_id: str, operation_id: str, terms: dict,
                   erp_doctype: str, erp_name: str) -> bool:
    """Called by the worker in the delivery transaction. A second call changes nothing."""
    if get(conn, work_order_id) is not None:
        return False
    draft = terms["mode"] == InvoiceMode.FINANCE_REVIEW
    conn.execute(insert(invoices).values(
        work_order_id=work_order_id, operation_id=operation_id, mode=terms["mode"],
        state=(InvoiceState.DRAFT_PENDING_REVIEW if draft else InvoiceState.INVOICED).value,
        subtotal_paise=terms["subtotal_paise"], tax_rate_bp=terms["tax_rate_bp"],
        tax_paise=terms["tax_paise"], total_paise=terms["total_paise"], gstin=terms["gstin"],
        place_of_supply=terms["place_of_supply"], erp_doctype=erp_doctype, erp_name=erp_name))
    return True


def set_state(conn: Connection, work_order_id: str, state: InvoiceState) -> bool:
    """Returns True when the state changed. The check time is written either way."""
    row = get(conn, work_order_id, lock=True)
    if row is None:
        return False
    conn.execute(update(invoices).where(invoices.c.work_order_id == work_order_id).values(
        erp_checked_at=func.clock_timestamp(),
        **({"state": state.value, "updated_at": func.clock_timestamp()}
           if row["state"] != state.value else {})))
    return row["state"] != state.value


def mark_reviewed(conn: Connection, work_order_id: str, reviewer_id: str) -> None:
    conn.execute(update(invoices).where(invoices.c.work_order_id == work_order_id).values(
        reviewed_by=reviewer_id, reviewed_at=func.clock_timestamp()))


def listing(conn: Connection, state: str, limit: int) -> list[dict]:
    query = (select(invoices, clients.c.id.label("client_id"), clients.c.name.label("client_name"))
             .select_from(invoices.join(work_orders, work_orders.c.id == invoices.c.work_order_id)
                          .join(clients, clients.c.id == work_orders.c.client_id))
             .order_by(invoices.c.created_at.desc()).limit(limit))
    if state != "all":
        query = query.where(invoices.c.state == state)
    return [dict(row) for row in conn.execute(query).mappings()]


def client_tax(conn: Connection, client_id: str) -> tuple[str | None, str | None]:
    row = conn.execute(select(clients.c.gstin, clients.c.place_of_supply)
                       .where(clients.c.id == client_id)).first()
    return (row.gstin, row.place_of_supply) if row else (None, None)


def set_client_tax(conn: Connection, client_id: str, gstin: str | None,
                   place_of_supply: str | None) -> bool:
    if gstin is not None and not invoice_domain.valid_gstin(gstin):
        raise ValueError("GSTIN must be 15 characters in the GST format")
    result = conn.execute(update(clients).where(clients.c.id == client_id).values(
        gstin=gstin, place_of_supply=place_of_supply))
    return result.rowcount == 1


def view_for(conn: Connection, work_order_id: str, work_order_status: str):
    """The read-only InvoiceView of a job: None until it is completed, `not_invoiced` until the
    worker has made the invoice."""
    if work_order_status != WorkOrderStatus.COMPLETED:
        return None
    row = get(conn, work_order_id)
    if row is None:
        return InvoiceView(state=InvoiceState.NOT_INVOICED.value)
    return InvoiceView(
        state=row["state"], mode=row["mode"], subtotal_paise=row["subtotal_paise"],
        tax_rate_bp=row["tax_rate_bp"], tax_paise=row["tax_paise"],
        total_paise=row["total_paise"], gstin=row["gstin"],
        place_of_supply=row["place_of_supply"],
        checked_at=row["erp_checked_at"].isoformat() if row["erp_checked_at"] else None)
