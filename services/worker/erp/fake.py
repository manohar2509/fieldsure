"""In-memory ERP for tests and local runs. Same interface and same rules as the real adapter.

Stock starts as the demo fixture in `services.core.db.seed`, so a local stack agrees with the seeded
database. Every write looks up its event id first and returns the record it made before, as
`base.py` requires, so a retried call never makes a second record.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from services.core.db import seed
from services.worker.erp.base import ErpAdapter, ErpRef, StockLevel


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

    def get_stock(self, part_ids: list[str]) -> list[StockLevel]:
        return [level for level in self.stock if level.part_id in part_ids]

    def reserve(self, event_id: str, work_order_id: str, part_id: str, warehouse_id: str,
                qty: int) -> ErpRef:
        self.payloads.setdefault(event_id, {"work_order_id": work_order_id, "part_id": part_id,
                                            "warehouse_id": warehouse_id, "qty": qty})
        return self._create(event_id, "Stock Reservation Entry")

    def release(self, event_id: str, reservation: ErpRef) -> None:
        self.cancelled.add(reservation)

    def create_quotation(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        self.payloads.setdefault(event_id, {"lines": lines})
        return self._create(event_id, "Quotation")

    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef:
        self.payloads.setdefault(event_id, data)
        return self._create(event_id, "Maintenance Visit")

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        return self._create(event_id, "Stock Entry")

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        return self._create(event_id, "Sales Invoice")

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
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
