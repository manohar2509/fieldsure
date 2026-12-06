"""Frozen ERP adapter interface (M0). ERPNext implements it; a fake implements it for tests.

Every write carries event_id (stored as fieldsure_event_id). Implementations must call
find_by_event_id first and return the existing record instead of creating a duplicate.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StockLevel:
    warehouse_id: str
    part_id: str
    actual_qty: int
    reserved_qty: int


@dataclass(frozen=True)
class ErpRef:
    doctype: str
    name: str


@dataclass(frozen=True)
class PartRequestStatus:
    """Where a purchase request is in the ERP: `requested`, `ordered` or `received`. The lead time
    is the item's, in days, when the ERP has one (CR37)."""
    state: str
    lead_time_days: int | None = None


@dataclass(frozen=True)
class InvoiceStatus:
    """A Sales Invoice as the ERP shows it (CR41): its own status word and money, read only."""
    status: str
    docstatus: int
    grand_total_paise: int
    outstanding_paise: int


class ErpError(Exception):
    """Base class. Subclasses say whether a retry can help."""
    retryable = True


class ErpRejected(ErpError):
    retryable = False


class ErpUnavailable(ErpError):
    retryable = True


class ErpAdapter(ABC):
    @abstractmethod
    def get_stock(self, part_ids: list[str]) -> list[StockLevel]: ...

    @abstractmethod
    def reserve(self, event_id: str, work_order_id: str, part_id: str, warehouse_id: str, qty: int) -> ErpRef: ...

    @abstractmethod
    def release(self, event_id: str, reservation: ErpRef) -> None: ...

    @abstractmethod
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
    ) -> ErpRef: ...

    @abstractmethod
    def create_quotation(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef: ...

    @abstractmethod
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
    ) -> ErpRef: ...

    @abstractmethod
    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef: ...

    @abstractmethod
    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef: ...

    @abstractmethod
    def transfer_to_van(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        """Move reserved depot parts to the van and move their reservation with them.

        Each line holds part_id, qty, from_warehouse_id, to_warehouse_id, line_no, reservation
        (doctype and name of the depot reservation) and reservation_event_id (the event id it was
        made with). Steps, each with its own event id derived from `event_id`: release the depot
        reservation, post one Material Transfer, reserve the same quantity on the van against the
        same order line. Returns the Material Transfer. Safe to call again after a partial run.
        """

    @abstractmethod
    def request_part(self, event_id: str, work_order_id: str, part_id: str, qty: int, *,
                     required_by: str, lead_time_days: int) -> ErpRef:
        """Create a purchase-type Material Request for one part of a work order. Lookup before
        create by `event_id`, so a retry returns the same request (CR37)."""

    @abstractmethod
    def part_request_status(self, event_id: str) -> PartRequestStatus | None:
        """The state of the request made with `event_id`: ordered once a Purchase Order exists,
        received once the Purchase Receipt covers it. None when the ERP has no such request."""

    @abstractmethod
    def cancel_part_request(self, event_id: str) -> bool:
        """Cancel the request if it is neither ordered nor received. True when it is cancelled,
        False when the ERP has no such request. Raises ErpRejected when it is already ordered."""

    @abstractmethod
    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict],
                       terms: dict | None = None) -> ErpRef:
        """Create the Sales Invoice. `terms` (CR41) holds `mode`, `tax_rate_bp`, `tax_paise`,
        `gstin` and `place_of_supply`. `finance_review` creates it as a draft (docstatus 0); `auto`
        submits it. A non-zero `tax_paise` becomes its own tax row. Without `terms` the invoice is
        submitted with no tax row, as before."""

    @abstractmethod
    def submit_invoice(self, event_id: str, invoice: ErpRef) -> ErpRef:
        """Submit a draft Sales Invoice after finance review. A submitted one is returned as is,
        so a retry is safe. Raises ErpRejected for a missing, cancelled or non-invoice record."""

    @abstractmethod
    def invoice_status(self, invoice: ErpRef) -> InvoiceStatus | None:
        """Read the invoice's status. None when the ERP has no such invoice. Never writes."""

    @abstractmethod
    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int, reason: str) -> ErpRef: ...

    @abstractmethod
    def find_by_event_id(self, event_id: str) -> ErpRef | None: ...
