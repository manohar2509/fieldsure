"""Finance review of the invoice (CR41). Ops only.

In `finance_review` mode the ERP holds the Sales Invoice as a draft. Ops checks the amounts, the
tax line and the client's GSTIN, then submits it. The submit is an outbox row: the worker does the
ERP write, with the event id `<completion operation>:invoice_submit`, so a second tap or a retry
is the same write. Ops never approves repairs and a manager never reviews invoices (separation of
duties): the guard below is the role check, and no other role has a route to this.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Connection, func, insert, select

from services.core.db.repo import actions, audit, store
from services.core.db.repo import invoices as invoices_repo
from services.core.db.tables import outbox
from services.core.domain import invoice as invoice_domain
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import ClientTax, InvoiceReview, InvoiceSubmitted
from services.core.domain.vocab import InvoiceState, OutboxKind, OutboxStatus, Role


def _illegal(message: str) -> ToolError:
    return ToolError(code=ErrorCode.ILLEGAL_STATE, message=message)


def listing(conn: Connection, state: str, limit: int) -> list[InvoiceReview]:
    names = {s.value: s for s in InvoiceState}
    rows = invoices_repo.listing(conn, state if state in names else "all", limit)
    return [InvoiceReview(
        work_order_id=r["work_order_id"], client_id=r["client_id"],
        client_name=r["client_name"], state=r["state"],
        mode=r["mode"], subtotal_paise=r["subtotal_paise"], tax_rate_bp=r["tax_rate_bp"],
        tax_paise=r["tax_paise"], total_paise=r["total_paise"], gstin=r["gstin"],
        place_of_supply=r["place_of_supply"], erp_name=r["erp_name"],
        reviewed_by=r["reviewed_by"], created_at=r["created_at"].isoformat()) for r in rows]


def submit(conn: Connection, actor_id: str, work_order_id: str) -> InvoiceSubmitted | ToolError:
    user = store.get_user(conn, actor_id)
    if user is None or user.role != Role.OPS:
        return ToolError(code=ErrorCode.FORBIDDEN,
                         message="Only the office can review and submit an invoice")
    wo = store.lock_work_order(conn, work_order_id)
    if wo is None:
        return ToolError(code=ErrorCode.NOT_ASSIGNED, message="No such job")
    invoice = invoices_repo.get(conn, work_order_id, lock=True)
    if invoice is None:
        return _illegal("There is no invoice for this job yet")
    event_id = f"{invoice['operation_id']}:invoice_submit"
    queued = conn.execute(select(outbox.c.id).where(outbox.c.event_id == event_id)).first()
    if queued is not None or invoice["state"] != InvoiceState.DRAFT_PENDING_REVIEW:
        if queued is not None or invoice["reviewed_by"] is not None:
            return InvoiceSubmitted(replayed=True, work_order_id=work_order_id,
                                    state=invoice["state"])
        return _illegal("This invoice is not waiting for review")
    now = datetime.now(UTC)
    seq = conn.execute(select(func.coalesce(func.max(outbox.c.seq), 0) + 1)
                       .where(outbox.c.work_order_id == wo.id)).scalar_one()
    conn.execute(insert(outbox).values(
        event_id=event_id, work_order_id=wo.id, seq=seq, kind=OutboxKind.INVOICE_SUBMIT.value,
        status=OutboxStatus.PENDING, payload={
            "schema": 1, "event_id": event_id, "operation_id": invoice["operation_id"],
            "receipt_id": invoice["operation_id"],
            "completion_event_id": f"{invoice['operation_id']}:complete",
            "kind": OutboxKind.INVOICE_SUBMIT.value, "seq": seq, "committed_at": now.isoformat(),
            "work_order": {"id": wo.id, "client_id": wo.client_id, "serial_no": wo.serial_no,
                           "contract_id": None, "assigned_to": wo.assigned_to},
            "reviewed_by": actor_id}))
    invoices_repo.mark_reviewed(conn, wo.id, actor_id)
    audit.record(conn, f"invoice:{wo.id}", actor_id, "invoice.review_submitted",
                 {"work_order_id": wo.id, "operation_id": invoice["operation_id"]})
    actions.record(
        conn, work_order_id=wo.id, actor=actor_id, kind=actions.Kind.COMMIT,
        outcome=actions.Outcome.ALLOWED, correlation_id=event_id,
        summary="The office reviewed the invoice and sent it to be submitted")
    return InvoiceSubmitted(replayed=False, work_order_id=wo.id, state=invoice["state"])


def set_client_tax(conn: Connection, actor_id: str, client_id: str, gstin: str | None,
                   place_of_supply: str | None) -> ClientTax | ToolError:
    user = store.get_user(conn, actor_id)
    if user is None or user.role != Role.OPS:
        return ToolError(code=ErrorCode.FORBIDDEN,
                         message="Only the office can edit client tax details")
    clean = gstin.strip().upper() if gstin else None
    if clean is not None and not invoice_domain.valid_gstin(clean):
        return ToolError(code=ErrorCode.ILLEGAL_STATE,
                         message="GSTIN must be 15 characters in the GST format")
    place = place_of_supply.strip() if place_of_supply else None
    if place is not None and not 2 <= len(place) <= 60:
        return ToolError(code=ErrorCode.ILLEGAL_STATE,
                         message="Place of supply must be 2 to 60 characters")
    if not invoices_repo.set_client_tax(conn, client_id, clean, place):
        return ToolError(code=ErrorCode.NOT_ASSIGNED, message="No such client")
    audit.record(conn, f"client:{client_id}", actor_id, "client.tax_edit",
                 {"client_id": client_id, "gstin_set": clean is not None,
                  "place_set": place is not None})
    return ClientTax(client_id=client_id, gstin=clean, place_of_supply=place)
