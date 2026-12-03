"""ERPNext over its REST API (Frappe), through httpx.

M1 builds the read path, `get_stock`. The write methods arrive in M2 with the outbox dispatcher.
Reads are idempotent, so they are retried a few times on a timeout, a connection error, a 429 or a
5xx. Anything else is refused at once with `ErpRejected`. Writes will never be retried here: the
dispatcher retries them, and the event id lookup keeps that safe.

Names: an ERPNext item code is our part id, and an ERPNext warehouse name is our warehouse id.
Quantities are whole base units (grams, or pieces), so an item whose UOM is not our base unit
shows up as a fractional quantity and is refused rather than rounded.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable

import httpx

from services.worker.erp.base import (
    ErpAdapter,
    ErpRef,
    ErpRejected,
    ErpUnavailable,
    StockLevel,
)

TIMEOUT = httpx.Timeout(connect=3.0, read=5.0, write=5.0, pool=3.0)
READ_ATTEMPTS = 3
BACKOFF_SECONDS = 0.2
WRITES_LATER = "ERP writes are built in M2"


class ErpNextAdapter(ErpAdapter):
    def __init__(self, base_url: str, api_key: str, api_secret: str, *,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._client = httpx.Client(
            base_url=base_url, timeout=TIMEOUT, transport=transport,
            headers={"Authorization": f"token {api_key}:{api_secret}",
                     "Accept": "application/json"})
        self._sleep = sleep

    def close(self) -> None:
        self._client.close()

    def get_stock(self, part_ids: list[str]) -> list[StockLevel]:
        if not part_ids:
            return []
        params = {
            "fields": json.dumps(["item_code", "warehouse", "actual_qty", "reserved_qty"]),
            "filters": json.dumps([["item_code", "in", part_ids]]),
            "limit_page_length": "0",
        }
        rows = self._get("/api/resource/Bin", params)
        try:
            return [StockLevel(warehouse_id=row["warehouse"], part_id=row["item_code"],
                               actual_qty=_whole(row["actual_qty"]),
                               reserved_qty=_whole(row["reserved_qty"])) for row in rows]
        except (KeyError, TypeError) as err:
            raise ErpRejected("ERPNext Bin row is missing a field") from err

    def reserve(self, event_id: str, work_order_id: str, part_id: str, warehouse_id: str,
                qty: int) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def release(self, event_id: str, reservation: ErpRef) -> None:
        raise NotImplementedError(WRITES_LATER)

    def create_quotation(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def find_by_event_id(self, event_id: str) -> ErpRef | None:
        raise NotImplementedError(WRITES_LATER)

    def _get(self, path: str, params: dict[str, str]) -> list[dict]:
        """GET, retried when the failure can pass. Returns the `data` list of the reply."""
        for attempt in range(READ_ATTEMPTS - 1):
            try:
                return _data(self._send(path, params))
            except ErpUnavailable:
                self._sleep(BACKOFF_SECONDS * 2 ** attempt)
        return _data(self._send(path, params))

    def _send(self, path: str, params: dict[str, str]) -> httpx.Response:
        try:
            return self._client.get(path, params=params)
        except httpx.TransportError as err:
            raise ErpUnavailable(f"ERPNext did not answer: {err!r}") from err


def _data(response: httpx.Response) -> list[dict]:
    status = response.status_code
    if status == 429 or status >= 500:
        raise ErpUnavailable(f"ERPNext returned {status}")
    if status >= 400:
        raise ErpRejected(f"ERPNext refused the request with {status}")
    try:
        data = response.json()["data"]
    except (ValueError, KeyError, TypeError) as err:
        raise ErpRejected("ERPNext reply is not the expected JSON") from err
    if not isinstance(data, list):
        raise ErpRejected("ERPNext reply is not the expected JSON")
    return data


def _whole(qty: float | int) -> int:
    """Frappe sends quantities as floats. Whole numbers only; a fraction means a unit mismatch."""
    if qty != int(qty):
        raise ErpRejected(f"ERPNext quantity {qty} is not a whole base unit")
    return int(qty)
