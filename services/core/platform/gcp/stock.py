"""Call the worker's protected stock-refresh route with this service's Cloud Run identity."""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from services.core.platform.stock import StockRefreshError


@dataclass(frozen=True)
class WorkerStockRefresher:
    worker_url: str

    def refresh(self, work_order_id: str) -> bool:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token

        audience = self.worker_url.rstrip("/")
        try:
            token = id_token.fetch_id_token(Request(), audience)
            response = httpx.post(
                f"{audience}/tasks/stock-refresh",
                headers={"Authorization": f"Bearer {token}"},
                json={"work_order_id": work_order_id},
                timeout=10.0,
            )
        except Exception as exc:
            raise StockRefreshError(
                "Live stock could not be checked. Please wait and try again.") from exc
        if response.status_code != 200:
            raise StockRefreshError("Live stock could not be checked. Please wait and try again.")
        try:
            result = response.json()
            if (not isinstance(result.get("from_mirror"), bool)
                    or not isinstance(result.get("stock"), list)):
                raise ValueError("invalid stock refresh reply")
            return result["from_mirror"]
        except (ValueError, TypeError, AttributeError) as exc:
            raise StockRefreshError(
                "Live stock returned an invalid reply. Please wait and try again.") from exc


def make_stock_refresher() -> WorkerStockRefresher | None:
    import os

    worker_url = os.environ.get("STOCK_REFRESH_WORKER_URL", "").strip()
    return WorkerStockRefresher(worker_url) if worker_url else None
