"""Optional adapter capability: one Sales Order per work order.

Not part of the frozen `base.py` interface. The dispatcher calls it only when the adapter has it.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from services.worker.erp.base import ErpRef


@runtime_checkable
class SalesOrderProvider(Protocol):
    def ensure_sales_order(self, work_order_id: str, client_id: str, lines: list[dict],
                           delivery_date: str) -> ErpRef | None: ...
