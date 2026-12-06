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
    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef: ...

    @abstractmethod
    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int, reason: str) -> ErpRef: ...

    @abstractmethod
    def find_by_event_id(self, event_id: str) -> ErpRef | None: ...
