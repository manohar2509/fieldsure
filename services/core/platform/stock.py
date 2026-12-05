"""Portable interface for refreshing the worker-owned ERP stock mirror."""
from __future__ import annotations

from typing import Protocol


class StockRefreshError(Exception):
    """A live stock read failed and no complete fresh mirror was available."""


class StockRefresher(Protocol):
    def refresh(self, work_order_id: str) -> bool:
        """Refresh the shared mirror; return True when it answered from the fresh mirror."""
