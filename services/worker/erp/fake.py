"""In-memory ERP for tests and local runs. Same interface and same rules as the real adapter.

Stock starts as the demo fixture in `services.core.db.seed`, so a local stack agrees with the seeded
database. Every write looks up its event id first and returns the record it made before, as
`base.py` requires, so a retried call never makes a second record.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from services.core.db import seed
from services.worker.erp.base import (
    ErpAdapter,
    ErpRef,
    ErpRejected,
    InvoiceStatus,
    PartRequestStatus,
    StockLevel,
)


def demo_stock() -> list[StockLevel]:
    return [StockLevel(cast(str, row["warehouse_id"]), cast(str, row["part_id"]),
                       cast(int, row["on_hand"]), cast(int, row["reserved"]))
            for row in seed.INVENTORY]


class FakeErpAdapter(ErpAdapter):
    def __init__(self, stock: Iterable[StockLevel] | None = None) -> None:
        self.stock = list(demo_stock() if stock is None else stock)
        self.records: dict[str, ErpRef] = {}
        self.cancelled: set[ErpRef] = set()
        self.payloads: dict[str, dict] = {}
        self.reservations: dict[str, dict] = {}
        self.quotations: dict[str, dict] = {}
        self.invoice_totals: dict[str, int] = {}
        self.invoice_states: dict[str, dict] = {}
        self.submits: list[str] = []
        self.credited: dict[str, int] = {}
        self.part_requests: dict[str, dict] = {}

    def get_stock(self, part_ids: list[str]) -> list[StockLevel]:
        return [level for level in self.stock if level.part_id in part_ids]

    def reserve(self, event_id: str, work_order_id: str, part_id: str, warehouse_id: str,
                qty: int) -> ErpRef:
        self.payloads.setdefault(event_id, {"work_order_id": work_order_id, "part_id": part_id,
                                            "warehouse_id": warehouse_id, "qty": qty})
        ref = self._create(event_id, "Stock Reservation Entry")
        self.reservations.setdefault(
            ref.name,
            {
                "work_order_id": work_order_id,
                "part_id": part_id,
                "warehouse_id": warehouse_id,
                "qty": qty,
                "original_event_id": event_id,
                "docstatus": 1,
                "last_event_id": None,
            },
        )
        return ref

    def ensure_sales_order(self, work_order_id: str, client_id: str, lines: list[dict],
                           delivery_date: str) -> ErpRef | None:
        if not lines:
            return None
        event_id = f"WORKORDER:{work_order_id}:sales_order"
        self.payloads.setdefault(event_id, {"client_id": client_id, "lines": lines})
        return self._create(event_id, "Sales Order")

    def release(self, event_id: str, reservation: ErpRef) -> None:
        self.cancelled.add(reservation)

    def release_quantity(
        self,
        event_id: str,
        reservation: ErpRef,
        expected_qty: int,
        remaining_qty: int,
        *,
        part_id: str,
        warehouse_id: str,
        original_event_id: str,
    ) -> ErpRef:
        if type(expected_qty) is not int or type(remaining_qty) is not int:
            raise ErpRejected("quantities must be strict integers")
        if expected_qty <= 0 or remaining_qty < 0 or remaining_qty >= expected_qty:
            raise ErpRejected("invalid release quantity target")
        if reservation.doctype != "Stock Reservation Entry":
            raise ErpRejected("reservation ref must be Stock Reservation Entry")
        state = self.reservations.get(reservation.name)
        if state is None:
            raise ErpRejected(f"unknown reservation {reservation.name}")
        target_docstatus = 2 if remaining_qty == 0 else 1
        if state["last_event_id"] == event_id:
            if state["qty"] != remaining_qty or state["docstatus"] != target_docstatus:
                raise ErpRejected("reservation state disagrees with retry")
            return reservation
        if (
            state["docstatus"] != 1
            or state["part_id"] != part_id
            or state["warehouse_id"] != warehouse_id
            or state["original_event_id"] != original_event_id
            or state["qty"] != expected_qty
        ):
            raise ErpRejected("reservation state does not match expected release")
        state["qty"] = remaining_qty
        state["docstatus"] = target_docstatus
        state["last_event_id"] = event_id
        if remaining_qty == 0:
            self.cancelled.add(reservation)
        return reservation

    def create_quotation(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        self.payloads.setdefault(event_id, {"lines": lines})
        ref = self._create(event_id, "Quotation")
        self.quotations.setdefault(
            ref.name,
            {
                "work_order_id": work_order_id,
                "client_id": lines[0]["client_id"] if lines else "",
                "lines": [dict(line) for line in lines],
                "original_event_id": event_id,
                "docstatus": 0,
                "last_event_id": None,
            },
        )
        return ref

    def amend_quotation(
        self,
        event_id: str,
        quotation: ErpRef,
        work_order_id: str,
        lines: list[dict],
        *,
        client_id: str,
        original_event_id: str,
        expected_lines: list[dict],
    ) -> ErpRef:
        if quotation.doctype != "Quotation":
            raise ErpRejected("quotation ref must be Quotation")
        state = self.quotations.get(quotation.name)
        if state is None:
            raise ErpRejected(f"unknown quotation {quotation.name}")

        def norm(items: list[dict]) -> list[tuple[str, int, int, int]]:
            return [
                (
                    item["part_id"],
                    int(item["qty"]),
                    int(item["rate_paise"]),
                    int(item["amount_paise"]),
                )
                for item in items
            ]

        if not lines:
            if state["last_event_id"] == event_id and state["docstatus"] == 2:
                return quotation
            if (
                state["docstatus"] != 0
                or state["client_id"] != client_id
                or state["original_event_id"] != original_event_id
                or norm(state["lines"]) != norm(expected_lines)
            ):
                raise ErpRejected("quotation state does not match expected withdrawal")
            state["lines"] = []
            state["docstatus"] = 2
            state["last_event_id"] = event_id
            return quotation

        if state["last_event_id"] == event_id:
            if norm(state["lines"]) != norm(lines):
                raise ErpRejected("quotation state disagrees with retry")
            return quotation
        if (
            state["docstatus"] != 0
            or state["client_id"] != client_id
            or state["original_event_id"] != original_event_id
            or norm(state["lines"]) != norm(expected_lines)
        ):
            raise ErpRejected("quotation state does not match expected amendment")
        state["lines"] = [dict(line) for line in lines]
        state["last_event_id"] = event_id
        return quotation

    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef:
        self.payloads.setdefault(event_id, data)
        return self._create(event_id, "Maintenance Visit")

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        self.payloads.setdefault(event_id, {"work_order_id": work_order_id, "lines": lines})
        for line in lines:
            for state in self.reservations.values():
                if (state["work_order_id"] == work_order_id and state["part_id"] == line["part_id"]
                        and state["warehouse_id"] == line["warehouse_id"]):
                    state["consumed"] = True
        return self._create(event_id, "Stock Entry")

    def transfer_to_van(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("transfer needs at least one line")
        for line in lines:
            if type(line["qty"]) is not int or line["qty"] <= 0:
                raise ErpRejected("transfer quantity must be positive integer base units")
            if line["from_warehouse_id"] == line["to_warehouse_id"]:
                raise ErpRejected("transfer needs two different warehouses")
        for line in lines:
            self.release_quantity(
                f"{event_id}:release:{line['line_no']}", ErpRef(**line["reservation"]),
                line["qty"], 0, part_id=line["part_id"], warehouse_id=line["from_warehouse_id"],
                original_event_id=line["reservation_event_id"])
        transfer_id = f"{event_id}:transfer"
        if transfer_id not in self.records:
            for line in lines:
                self._move_stock(line["part_id"], line["from_warehouse_id"],
                                 line["to_warehouse_id"], line["qty"])
        self.payloads.setdefault(transfer_id, {"work_order_id": work_order_id, "lines": lines})
        ref = self._create(transfer_id, "Stock Entry")
        for line in lines:
            self.reserve(f"{event_id}:reservation:{line['line_no']}", work_order_id,
                         line["part_id"], line["to_warehouse_id"], line["qty"])
        return ref

    def _move_stock(self, part_id: str, source: str, target: str, qty: int) -> None:
        moved = False
        for index, level in enumerate(self.stock):
            if level.part_id != part_id:
                continue
            if level.warehouse_id == source:
                if level.actual_qty < qty:
                    raise ErpRejected(f"not enough {part_id} in {source} to transfer")
                self.stock[index] = StockLevel(source, part_id, level.actual_qty - qty,
                                               level.reserved_qty)
            elif level.warehouse_id == target:
                self.stock[index] = StockLevel(target, part_id, level.actual_qty + qty,
                                               level.reserved_qty)
                moved = True
        if not moved:
            self.stock.append(StockLevel(target, part_id, qty, 0))

    def request_part(self, event_id: str, work_order_id: str, part_id: str, qty: int, *,
                     required_by: str, lead_time_days: int) -> ErpRef:
        if type(qty) is not int or qty <= 0:
            raise ErpRejected("a purchase request needs a positive integer quantity")
        ref = self._create(event_id, "Material Request")
        self.part_requests.setdefault(event_id, {
            "work_order_id": work_order_id, "part_id": part_id, "qty": qty,
            "required_by": required_by, "state": "requested", "lead_time_days": None,
            "cancelled": False})
        return ref

    def set_part_request(
        self, event_id: str, state: str, lead_time_days: int | None = None
    ) -> None:
        """Test helper: purchasing orders or receives the part."""
        self.part_requests[event_id]["state"] = state
        if lead_time_days is not None:
            self.part_requests[event_id]["lead_time_days"] = lead_time_days

    def part_request_status(self, event_id: str) -> PartRequestStatus | None:
        request = self.part_requests.get(event_id)
        if request is None or request["cancelled"]:
            return None
        return PartRequestStatus(request["state"], request["lead_time_days"])

    def cancel_part_request(self, event_id: str) -> bool:
        request = self.part_requests.get(event_id)
        if request is None:
            return False
        if request["cancelled"]:
            return True
        if request["state"] != "requested":
            raise ErpRejected("the part is already ordered or received")
        request["cancelled"] = True
        return True

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict],
                       terms: dict | None = None) -> ErpRef:
        self.payloads.setdefault(event_id, {"work_order_id": work_order_id, "lines": lines,
                                            "terms": terms})
        ref = self._create(event_id, "Sales Invoice")
        subtotal = sum(int(line["amount_paise"]) for line in lines)
        tax = int(terms["tax_paise"]) if terms else 0
        self.invoice_totals.setdefault(ref.name, subtotal)
        self.invoice_states.setdefault(
            ref.name, {"docstatus": 0 if terms and terms["mode"] == "finance_review" else 1,
                       "status": "Draft" if terms and terms["mode"] == "finance_review"
                       else "Unpaid", "grand_total": subtotal + tax,
                       "outstanding": subtotal + tax})
        return ref

    def submit_invoice(self, event_id: str, invoice: ErpRef) -> ErpRef:
        state = self.invoice_states.get(invoice.name)
        if invoice.doctype != "Sales Invoice" or state is None:
            raise ErpRejected("no such Sales Invoice to submit")
        if state["status"] == "Cancelled":
            raise ErpRejected("a cancelled invoice cannot be submitted")
        if state["docstatus"] == 0:
            state.update(docstatus=1, status="Unpaid")
            self.submits.append(event_id)
        return invoice

    def invoice_status(self, invoice: ErpRef) -> InvoiceStatus | None:
        state = self.invoice_states.get(invoice.name)
        if state is None:
            return None
        return InvoiceStatus(state["status"], state["docstatus"], state["grand_total"],
                             state["outstanding"])

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
        if event_id in self.records:
            return self.records[event_id]
        total = self.invoice_totals.get(invoice.name)
        if total is not None and amount_paise > total - self.credited.get(invoice.name, 0):
            raise ErpRejected("credit note is above what is left of the invoice")
        self.credited[invoice.name] = self.credited.get(invoice.name, 0) + amount_paise
        self.payloads.setdefault(
            event_id, {"invoice": vars(invoice), "amount_paise": amount_paise, "reason": reason}
        )
        return self._create(event_id, "Sales Invoice")

    def find_by_event_id(self, event_id: str) -> ErpRef | None:
        return self.records.get(event_id)

    def _create(self, event_id: str, doctype: str) -> ErpRef:
        existing = self.find_by_event_id(event_id)
        if existing is not None:
            return existing
        ref = ErpRef(doctype, f"{doctype.upper().replace(' ', '-')}-{len(self.records) + 1:05d}")
        self.records[event_id] = ref
        return ref
