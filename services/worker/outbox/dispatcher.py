"""Hold an outbox row lock through external writes; ERP lookup keys cover crash recovery.

Only the earliest unsynced row per work order is eligible. FAILED and SUPERSEDED predecessors
also block successors: only SYNCED proves that ERP accepted the preceding operation.

One exception (change request 34, option B): a full cancellation of a FAILED authorisation may
go ahead when the ERP holds no record of that authorisation. There is nothing to undo, so the
cancellation ends SYNCED with a note saying nothing was in the ERP. The failed row stays FAILED.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import Connection, Engine, exists, func, select, update

from services.core.db.repo import actions, bus
from services.core.db.repo import invoices as invoices_repo
from services.core.db.tables import outbox
from services.core.domain.events import Event
from services.core.domain.vocab import InvoiceMode, InvoiceState, OutboxStatus
from services.worker.erp.base import ErpAdapter, ErpError, ErpRef, ErpRejected
from services.worker.erp.sales_order import SalesOrderProvider
from services.worker.outbox.payload import (
    CancelSnapshot,
    CompleteSnapshot,
    CreditNoteSnapshot,
    InvoiceSubmitSnapshot,
    PickupSnapshot,
    ProcurementSnapshot,
    Snapshot,
    parse_snapshot,
)


@dataclass(frozen=True)
class Delivery:
    event_id: str
    state: str
    retry_seconds: int = 0


def pending_events(conn: Connection, limit: int = 100) -> list[str]:
    previous = outbox.alias("previous")
    # A cancel row may also be picked up behind a FAILED authorisation; deliver() decides whether
    # that cancellation really clears it (full cancel, nothing in the ERP) or still waits.
    blocked = exists(select(previous.c.id).where(
        previous.c.work_order_id == outbox.c.work_order_id,
        previous.c.seq < outbox.c.seq, previous.c.status != OutboxStatus.SYNCED,
        ~((outbox.c.kind == "cancel") & (previous.c.kind == "authorise")
          & (previous.c.status == OutboxStatus.FAILED))))
    return list(conn.execute(select(outbox.c.event_id).where(
        outbox.c.status == OutboxStatus.PENDING, ~blocked,
    ).order_by(outbox.c.id).limit(limit)).scalars())


def deliver(engine: Engine, erp: ErpAdapter, event_id: str) -> Delivery:
    with engine.begin() as conn:
        row = conn.execute(select(outbox).where(outbox.c.event_id == event_id)
                           .with_for_update(skip_locked=True)).mappings().first()
        if row is None:
            exists_row = conn.execute(select(outbox.c.id).where(
                outbox.c.event_id == event_id)).first()
            return Delivery(event_id, "busy", 5) if exists_row else Delivery(event_id, "missing")
        if row["status"] != OutboxStatus.PENDING:
            return Delivery(event_id, row["status"])
        waiting = conn.execute(select(outbox.c.event_id, outbox.c.kind, outbox.c.status,
                                      outbox.c.payload).where(
            outbox.c.work_order_id == row["work_order_id"], outbox.c.seq < row["seq"],
            outbox.c.status != OutboxStatus.SYNCED)).mappings().all()
        refused = False
        if waiting:
            if not _cancels_refused_authorisation(erp, row, waiting):
                return Delivery(event_id, "blocked", 5)
            refused = True
        attempts = row["attempts"] + 1
        try:
            snapshot = parse_snapshot(row["payload"])
            if (snapshot.event_id != event_id or snapshot.seq != row["seq"]
                    or snapshot.work_order.id != row["work_order_id"]
                    or snapshot.kind != row["kind"]):
                raise ErpRejected("outbox identity differs from its snapshot")
            if isinstance(snapshot, CancelSnapshot):
                refs = ({"nothing_in_erp": True, "original_event_id": snapshot.original_event_id,
                         "releases": [], "unsupported_procurement": []}
                        if refused else cancel(conn, erp, snapshot))
            elif isinstance(snapshot, CompleteSnapshot):
                refs = complete(erp, snapshot)
                _record_invoice(conn, snapshot, refs)
            elif isinstance(snapshot, CreditNoteSnapshot):
                refs = credit_note(conn, erp, snapshot)
            elif isinstance(snapshot, PickupSnapshot):
                refs = pickup(conn, erp, snapshot)
            elif isinstance(snapshot, InvoiceSubmitSnapshot):
                refs = submit_invoice(conn, erp, snapshot)
            elif isinstance(snapshot, ProcurementSnapshot):
                refs = procurement(erp, snapshot)
            else:
                refs = authorise(erp, snapshot)
        except (ErpError, ValidationError) as err:
            retryable = isinstance(err, ErpError) and err.retryable
            state = OutboxStatus.PENDING if retryable else OutboxStatus.FAILED
            conn.execute(update(outbox).where(outbox.c.id == row["id"]).values(
                status=state, attempts=attempts, last_error=str(err)[:2000]))
            if not retryable:
                _publish(conn, row, "failed")
            return Delivery(event_id, state, min(300, 2 ** min(attempts, 9)) if retryable else 0)
        conn.execute(update(outbox).where(outbox.c.id == row["id"]).values(
            status=OutboxStatus.SYNCED, attempts=attempts, erp_ref=json.dumps(refs),
            last_error=None, synced_at=func.clock_timestamp()))
        _publish(conn, row, "synced")
        return Delivery(event_id, OutboxStatus.SYNCED)


def _cancels_refused_authorisation(erp: ErpAdapter, row, waiting) -> bool:
    """True when the only rows ahead are one FAILED authorisation that this row fully cancels
    and the ERP holds no record of it. Anything else (a partial cancel, a partly delivered
    authorisation, an unreachable ERP) keeps the row waiting."""
    if row["kind"] != "cancel" or len(waiting) != 1:
        return False
    failed = waiting[0]
    if failed["kind"] != "authorise" or failed["status"] != OutboxStatus.FAILED:
        return False
    try:
        cancel_snapshot = parse_snapshot(row["payload"])
        original = parse_snapshot(failed["payload"])
    except ValidationError:
        return False
    if (not isinstance(cancel_snapshot, CancelSnapshot) or not isinstance(original, Snapshot)
            or cancel_snapshot.original_event_id != failed["event_id"]
            or cancel_snapshot.remaining_lines or original.event_id != failed["event_id"]):
        return False
    keys = [f"{failed['event_id']}:reservation:{line.line_no}"
            for line in original.lines if line.reserve]
    keys += [f"{failed['event_id']}:quotation", f"{failed['event_id']}:visit"]
    try:
        return all(erp.find_by_event_id(key) is None for key in keys)
    except ErpError:
        return False


def _publish(conn, row, state):
    payload = row["payload"] if isinstance(row["payload"], dict) else {}
    draft = payload.get("draft")
    draft = draft if isinstance(draft, dict) else {}
    bus.publish(conn, Event.ERP_SYNC, work_order_id=row["work_order_id"],
                correlation_id=row["event_id"], draft_id=draft.get("id"),
                version=draft.get("version"),
                data={"operation_id": payload.get("operation_id"), "state": state})
    actions.record(
        conn, work_order_id=row["work_order_id"], actor="worker", kind=actions.Kind.ERP,
        draft_id=draft.get("id"), version=draft.get("version"), correlation_id=row["event_id"],
        summary=f"The office system update is {state}")


def authorise(erp: ErpAdapter, snapshot: Snapshot) -> dict:
    refs: dict = {"reservations": [], "unsupported_procurement": []}
    if isinstance(erp, SalesOrderProvider):
        order = erp.ensure_sales_order(
            snapshot.work_order.id, snapshot.work_order.client_id,
            [{**line.model_dump(),
              "event_id": f"{snapshot.event_id}:reservation:{line.line_no}"}
             for line in snapshot.lines if line.reserve],
            snapshot.committed_at[:10])
        if order is not None:
            refs["sales_order"] = vars(order)
    for line in snapshot.lines:
        if not line.reserve:
            if line.line_kind != "labour":
                refs["unsupported_procurement"].append(line.line_no)
            continue
        ref = erp.reserve(f"{snapshot.event_id}:reservation:{line.line_no}",
                          snapshot.work_order.id, line.part_id, line.warehouse_id or "", line.qty)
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


def cancel(conn: Connection, erp: ErpAdapter, snapshot: CancelSnapshot) -> dict:
    orig_row = (
        conn.execute(
            select(outbox).where(
                outbox.c.event_id == snapshot.original_event_id,
                outbox.c.work_order_id == snapshot.work_order.id,
            )
        )
        .mappings()
        .first()
    )
    if orig_row is None or orig_row["status"] != OutboxStatus.SYNCED or not orig_row["erp_ref"]:
        raise ErpRejected("original authorisation outbox row is not synced")
    orig_refs = json.loads(orig_row["erp_ref"])
    res_by_line = {
        item["line_no"]: ErpRef(item["doctype"], item["name"])
        for item in orig_refs.get("reservations", [])
    }

    refs: dict = {"releases": [], "unsupported_procurement": []}
    for rel in snapshot.releases:
        if not rel.reserve:
            if rel.remaining_qty == 0:
                # The purchase request goes only while purchasing has not ordered it (CR37).
                erp.cancel_part_request(
                    f"{snapshot.original_operation_id}:procurement:{rel.original_line_no}")
                refs.setdefault("part_requests_cancelled", []).append(rel.original_line_no)
            else:
                refs["unsupported_procurement"].append(rel.original_line_no)
            continue
        orig_ref = res_by_line.get(rel.original_line_no)
        if orig_ref is None:
            raise ErpRejected(f"missing original ERP reservation for line {rel.original_line_no}")
        updated = erp.release_quantity(
            f"{snapshot.event_id}:release:{rel.original_line_no}",
            orig_ref,
            rel.expected_qty,
            rel.remaining_qty,
            part_id=rel.part_id,
            warehouse_id=rel.warehouse_id,
            original_event_id=rel.original_reservation_event_id,
        )
        refs["releases"].append(
            {
                "original_line_no": rel.original_line_no,
                "remaining_qty": rel.remaining_qty,
                **vars(updated),
            }
        )

    if orig_refs.get("quotation"):
        expected_billable = [
            {**ln.model_dump(), "client_id": snapshot.work_order.client_id}
            for ln in snapshot.before_lines
            if ln.billable
        ]
        after_billable = [
            {**ln.model_dump(), "client_id": snapshot.work_order.client_id}
            for ln in snapshot.remaining_lines
            if ln.billable
        ]
        if after_billable:
            after_lines = after_billable
        elif snapshot.remaining_lines:
            # Hero quotation retains remaining covered lines at zero price.
            after_lines = [
                {**ln.model_dump(), "client_id": snapshot.work_order.client_id}
                for ln in snapshot.remaining_lines
            ]
        else:
            raise ErpRejected("cannot remove every remaining quotation item")
        refs["quotation"] = vars(
            erp.amend_quotation(
                f"{snapshot.event_id}:quotation",
                ErpRef(**orig_refs["quotation"]),
                snapshot.work_order.id,
                after_lines,
                client_id=snapshot.work_order.client_id,
                original_event_id=f"{snapshot.original_event_id}:quotation",
                expected_lines=expected_billable,
            )
        )

    visit_data = {
        **snapshot.model_dump(by_alias=True),
        "lines": [
            {
                "part_id": rel.part_id,
                "qty": rel.qty,
                "warehouse_id": rel.warehouse_id,
                "reason": snapshot.reason,
            }
            for rel in snapshot.releases
        ],
    }
    refs["visit"] = vars(
        erp.upsert_visit(f"{snapshot.event_id}:visit", snapshot.work_order.id, visit_data)
    )
    return refs


def procurement(erp: ErpAdapter, snapshot: ProcurementSnapshot) -> dict:
    """One purchase-type Material Request per procurement line, linked by event id."""
    committed = datetime.fromisoformat(snapshot.committed_at)
    refs: dict = {"requests": []}
    for line in snapshot.lines:
        needed = (committed + timedelta(days=line.lead_days_max)).date().isoformat()
        ref = erp.request_part(
            f"{snapshot.operation_id}:procurement:{line.line_no}", snapshot.work_order.id,
            line.part_id, line.qty, required_by=needed, lead_time_days=line.lead_days_max)
        refs["requests"].append({"line_no": line.line_no, **vars(ref)})
    return refs


def pickup(conn: Connection, erp: ErpAdapter, snapshot: PickupSnapshot) -> dict:
    """Material Transfer depot to van. The depot reservation is read from the authorisation row,
    which is SYNCED because every earlier row of the work order is."""
    orig_row = conn.execute(select(outbox).where(
        outbox.c.event_id == snapshot.original_event_id,
        outbox.c.work_order_id == snapshot.work_order.id)).mappings().first()
    if orig_row is None or orig_row["status"] != OutboxStatus.SYNCED or not orig_row["erp_ref"]:
        raise ErpRejected("original authorisation outbox row is not synced")
    held = {item["line_no"]: item
            for item in json.loads(orig_row["erp_ref"]).get("reservations", [])}
    lines = []
    for line in snapshot.lines:
        reservation = held.get(line.original_line_no)
        if reservation is None:
            raise ErpRejected(f"missing original ERP reservation for line {line.original_line_no}")
        lines.append({
            "line_no": line.original_line_no, "part_id": line.part_id, "qty": line.qty,
            "from_warehouse_id": line.from_warehouse_id, "to_warehouse_id": line.to_warehouse_id,
            "reservation": {"doctype": reservation["doctype"], "name": reservation["name"]},
            "reservation_event_id": line.reservation_event_id})
    transfer = erp.transfer_to_van(f"{snapshot.event_id}", snapshot.work_order.id, lines)
    return {"stock_entry": vars(transfer),
            "van_reservations": [f"{snapshot.event_id}:reservation:{ln['line_no']}"
                                 for ln in lines]}


def _terms(snapshot: CompleteSnapshot) -> dict:
    """The invoice terms of a completion. A row from before CR41 has none: it is submitted at
    once with no tax row, exactly as it was."""
    if snapshot.invoice is None:
        return {"mode": InvoiceMode.AUTO.value, "subtotal_paise": snapshot.total_paise,
                "tax_rate_bp": 0, "tax_paise": 0, "total_paise": snapshot.total_paise,
                "gstin": None, "place_of_supply": None}
    return snapshot.invoice.model_dump()


def _record_invoice(conn: Connection, snapshot: CompleteSnapshot, refs: dict) -> None:
    ref = refs.get("invoice")
    if ref:
        invoices_repo.record_created(
            conn, work_order_id=snapshot.work_order.id, operation_id=snapshot.operation_id,
            terms=_terms(snapshot), erp_doctype=ref["doctype"], erp_name=ref["name"])


def submit_invoice(conn: Connection, erp: ErpAdapter, snapshot: InvoiceSubmitSnapshot) -> dict:
    """Finance review is done. The draft is the invoice of the completion row, which is SYNCED
    because every earlier row of the work order is."""
    row = conn.execute(select(outbox).where(
        outbox.c.event_id == snapshot.completion_event_id,
        outbox.c.work_order_id == snapshot.work_order.id)).mappings().first()
    if row is None or row["status"] != OutboxStatus.SYNCED or not row["erp_ref"]:
        raise ErpRejected("completion outbox row is not synced")
    invoice = json.loads(row["erp_ref"]).get("invoice")
    if not invoice:
        raise ErpRejected("completion has no ERP invoice to submit")
    ref = erp.submit_invoice(snapshot.event_id, ErpRef(**invoice))
    invoices_repo.set_state(conn, snapshot.work_order.id, InvoiceState.INVOICED)
    return {"invoice": vars(ref)}


def complete(erp: ErpAdapter, snapshot: CompleteSnapshot) -> dict:
    refs: dict = {"unsupported_procurement": []}
    physical = [
        line.model_dump()
        for line in snapshot.lines
        if line.reserve
    ]
    for line in snapshot.lines:
        if not line.reserve and line.line_kind != "labour":
            refs["unsupported_procurement"].append(line.line_no)
    if physical:
        refs["stock_entry"] = vars(
            erp.issue_stock(f"{snapshot.event_id}:issue", snapshot.work_order.id, physical)
        )
    billable = [
        {**line.model_dump(), "client_id": snapshot.work_order.client_id}
        for line in snapshot.lines
        if line.billable
    ]
    if billable:
        refs["invoice"] = vars(
            erp.create_invoice(f"{snapshot.event_id}:invoice", snapshot.work_order.id, billable,
                               _terms(snapshot))
        )
    refs["visit"] = vars(
        erp.upsert_visit(f"{snapshot.event_id}:visit", snapshot.work_order.id,
                         snapshot.model_dump(by_alias=True))
    )
    return refs


def credit_note(conn: Connection, erp: ErpAdapter, snapshot: CreditNoteSnapshot) -> dict:
    comp_row = (
        conn.execute(
            select(outbox).where(
                outbox.c.event_id == snapshot.completion_event_id,
                outbox.c.work_order_id == snapshot.work_order.id,
            )
        )
        .mappings()
        .first()
    )
    if comp_row is None or comp_row["status"] != OutboxStatus.SYNCED or not comp_row["erp_ref"]:
        raise ErpRejected("completion outbox row is not synced")
    comp_refs = json.loads(comp_row["erp_ref"])
    inv = comp_refs.get("invoice")
    if not inv:
        raise ErpRejected("completion has no ERP invoice to credit")
    return {
        "credit_note": vars(
            erp.create_credit_note(
                f"{snapshot.event_id}:credit_note",
                ErpRef(**inv),
                snapshot.amount_paise,
                snapshot.reason,
            )
        )
    }
