"""ERPNext over its REST API (Frappe), through httpx.

M2 writes use stable per-record lookup keys before every create.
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
from urllib.parse import quote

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
WRITES_LATER = "This ERP operation is not implemented in M2"


class ErpNextAdapter(ErpAdapter):
    def __init__(self, base_url: str, api_key: str, api_secret: str, *,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 reservation_bindings: dict | None = None) -> None:
        self._client = httpx.Client(
            base_url=base_url, timeout=TIMEOUT, transport=transport,
            headers={"Authorization": f"token {api_key}:{api_secret}",
                     "Accept": "application/json"})
        self._sleep = sleep
        self._reservation_bindings = reservation_bindings or {}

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
        if type(qty) is not int or qty <= 0:
            raise ErpRejected("reservation quantity must be positive integer base units")
        # ERPNext only reserves against a real Sales Order item. Bindings come from
        # the ERP setup, never from Core table reads or a model-provided voucher id.
        key = f"{work_order_id}:{part_id}:{warehouse_id}"
        binding = self._reservation_bindings.get(key)
        required_text = ("voucher_no", "voucher_detail_no", "company", "stock_uom")
        if (not isinstance(binding, dict)
                or any(not isinstance(binding.get(k), str) or not binding[k]
                       for k in required_text)
                or any(type(binding.get(k)) is not int or binding[k] < qty
                       for k in ("available_qty", "voucher_qty"))):
            raise ErpRejected(f"ERP reservation binding missing or invalid for {key}")
        return self._create(event_id, "Stock Reservation Entry", {
            **{k: binding[k] for k in (*required_text, "available_qty", "voucher_qty")},
            "item_code": part_id, "warehouse": warehouse_id, "reserved_qty": qty,
            "voucher_type": "Sales Order", "reservation_based_on": "Qty", "docstatus": 1,
        })

    def release(self, event_id: str, reservation: ErpRef) -> None:
        raise NotImplementedError(WRITES_LATER)

    def create_quotation(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("quotation needs at least one billable line")
        # Strings preserve paise exactly in Frappe's currency fields; never binary floats.
        items = [{"item_code": line["part_id"], "qty": line["qty"],
                  "rate": _currency(line["rate_paise"]),
                  "amount": _currency(line["amount_paise"])} for line in lines]
        return self._create(event_id, "Quotation", {
            "quotation_to": "Customer", "party_name": lines[0]["client_id"],
            "items": items, "currency": "INR",
        })

    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef:
        work_order = data["work_order"]
        return self._create(event_id, "Maintenance Visit", {
            "customer": work_order["client_id"],
            "mntc_date": data["committed_at"][:10],
            "maintenance_type": "Unscheduled", "completion_status": "Partially Completed",
            "purposes": [{"item_code": line["part_id"],
                          "serial_no": work_order["serial_no"],
                          "description": f"Authorised by {data['operation_id']}"}
                         for line in data["lines"]],
        })

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
        raise NotImplementedError(WRITES_LATER)

    def find_by_event_id(self, event_id: str) -> ErpRef | None:
        matches: list[ErpRef] = []
        for doctype in ("Stock Reservation Entry", "Quotation", "Maintenance Visit"):
            rows = self._get(f"/api/resource/{quote(doctype, safe='')}", {
                "fields": json.dumps(["name"]),
                "filters": json.dumps([["fieldsure_event_id", "=", event_id]]),
                "limit_page_length": "2",
            })
            if any(not isinstance(row, dict) or not isinstance(row.get("name"), str)
                   or not row["name"] for row in rows):
                raise ErpRejected("ERPNext lookup reply has no record name")
            matches.extend(ErpRef(doctype, row["name"]) for row in rows)
        if len(matches) > 1:
            raise ErpRejected("ERPNext contains duplicate fieldsure_event_id records")
        return matches[0] if matches else None

    def _create(self, event_id: str, doctype: str, data: dict) -> ErpRef:
        existing = self.find_by_event_id(event_id)
        if existing:
            if existing.doctype != doctype:
                raise ErpRejected("event id belongs to another ERP record type")
            return existing
        try:
            response = self._client.post(f"/api/resource/{quote(doctype, safe='')}",
                                         json={**data, "fieldsure_event_id": event_id})
        except httpx.TransportError as err:
            raise ErpUnavailable("ERPNext write did not answer; lookup on retry") from err
        if response.status_code in (409, 417):
            # A prior timed-out request may have committed between our lookup and POST.
            # The ERP unique field rejects our duplicate; return that existing record.
            existing = self.find_by_event_id(event_id)
            if existing and existing.doctype == doctype:
                return existing
        _check_status(response)
        try:
            name = response.json()["data"]["name"]
            if not isinstance(name, str) or not name:
                raise ValueError("missing name")
        except (ValueError, KeyError, TypeError) as err:
            raise ErpUnavailable("ERPNext create outcome is unknown; lookup on retry") from err
        return ErpRef(doctype, name)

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


def _check_status(response: httpx.Response) -> None:
    status = response.status_code
    if status == 429 or status >= 500:
        raise ErpUnavailable(f"ERPNext returned {status}")
    if status >= 400:
        raise ErpRejected(f"ERPNext refused the request with {status}")


def _data(response: httpx.Response) -> list[dict]:
    _check_status(response)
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


def _currency(paise: int) -> str:
    if type(paise) is not int or paise < 0:
        raise ErpRejected("money must be nonnegative integer paise")
    return f"{paise // 100}.{paise % 100:02d}"
