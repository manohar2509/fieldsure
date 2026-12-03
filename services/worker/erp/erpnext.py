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
                 reservation_bindings: dict | None = None,
                 warehouse_map: dict[str, str] | None = None) -> None:
        self._client = httpx.Client(
            base_url=base_url, timeout=TIMEOUT, transport=transport,
            headers={"Authorization": f"token {api_key}:{api_secret}",
                     "Accept": "application/json"})
        self._sleep = sleep
        self._reservation_bindings = reservation_bindings or {}
        self._warehouse_map = dict(warehouse_map or {})
        self._reverse_warehouse_map = {v: k for k, v in self._warehouse_map.items()}

    def _erp_warehouse(self, warehouse_id: str) -> str:
        return self._warehouse_map.get(warehouse_id, warehouse_id)

    def _fs_warehouse(self, erp_warehouse: str) -> str:
        return self._reverse_warehouse_map.get(erp_warehouse, erp_warehouse)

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
            return [
                StockLevel(
                    warehouse_id=self._fs_warehouse(row["warehouse"]),
                    part_id=row["item_code"],
                    actual_qty=_whole(row["actual_qty"]),
                    reserved_qty=_whole(row["reserved_qty"]),
                )
                for row in rows
            ]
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
        wh_name = (
            binding["warehouse"]
            if isinstance(binding.get("warehouse"), str) and binding.get("warehouse")
            else self._erp_warehouse(warehouse_id)
        )
        return self._create(event_id, "Stock Reservation Entry", {
            **{k: binding[k] for k in (*required_text, "available_qty", "voucher_qty")},
            "item_code": part_id, "warehouse": wh_name, "reserved_qty": qty,
            "voucher_type": "Sales Order", "reservation_based_on": "Qty", "docstatus": 1,
        })

    def release(self, event_id: str, reservation: ErpRef) -> None:
        raise NotImplementedError(WRITES_LATER)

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
        doc = self._get_doc(reservation.doctype, reservation.name)
        self._check_reservation_identity(doc, part_id, warehouse_id, original_event_id)
        target_docstatus = 2 if remaining_qty == 0 else 1
        if doc.get("fieldsure_last_event_id") == event_id:
            if (
                doc.get("docstatus") != target_docstatus
                or (remaining_qty > 0 and _whole(doc.get("reserved_qty", -1)) != remaining_qty)
            ):
                raise ErpRejected("ERPNext reservation state disagrees with retry")
            return reservation
        if doc.get("docstatus") != 1 or _whole(doc.get("reserved_qty", -1)) != expected_qty:
            raise ErpRejected("ERPNext reservation quantity or status changed")
        patch: dict[str, object] = {
            "fieldsure_last_event_id": event_id,
            "modified": doc.get("modified"),
        }
        if remaining_qty == 0:
            patch["docstatus"] = 2
        else:
            patch["reserved_qty"] = remaining_qty
        self._put_doc(reservation, patch, lambda updated: (
            updated.get("fieldsure_last_event_id") == event_id
            and updated.get("docstatus") == target_docstatus
            and (remaining_qty == 0 or _whole(updated.get("reserved_qty", -1)) == remaining_qty)
        ))
        return reservation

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
        if not lines:
            raise ErpRejected("cannot remove every remaining quotation item")
        if quotation.doctype != "Quotation":
            raise ErpRejected("quotation ref must be Quotation")
        doc = self._get_doc(quotation.doctype, quotation.name)
        if (
            doc.get("docstatus") != 0
            or doc.get("party_name") != client_id
            or doc.get("fieldsure_event_id") != original_event_id
            or doc.get("currency", "INR") != "INR"
        ):
            raise ErpRejected("ERPNext quotation identity or status mismatch")

        def norm_expected(items: list[dict]) -> list[tuple[str, int, str, str]]:
            return [
                (
                    item["part_id"],
                    int(item["qty"]),
                    _currency(int(item["rate_paise"])),
                    _currency(int(item["amount_paise"])),
                )
                for item in items
            ]

        def norm_doc(items: object) -> list[tuple[str, int, str, str]]:
            if not isinstance(items, list):
                raise ErpRejected("ERPNext quotation items missing")
            out = []
            for item in items:
                if not isinstance(item, dict):
                    raise ErpRejected("ERPNext quotation item malformed")
                rate_val = item.get("rate")
                amount_val = item.get("amount")
                out.append((
                    str(item.get("item_code", "")),
                    _whole(item.get("qty", -1)),
                    f"{float(rate_val):.2f}"
                    if isinstance(rate_val, (int, float))
                    else str(rate_val),
                    f"{float(amount_val):.2f}"
                    if isinstance(amount_val, (int, float))
                    else str(amount_val),
                ))
            return out

        target_norm = norm_expected(lines)
        if doc.get("fieldsure_last_event_id") == event_id:
            if norm_doc(doc.get("items")) != target_norm:
                raise ErpRejected("ERPNext quotation state disagrees with retry")
            return quotation
        if norm_doc(doc.get("items")) != norm_expected(expected_lines):
            raise ErpRejected("ERPNext quotation items changed outside FieldSure")
        erp_items = [
            {
                "item_code": line["part_id"],
                "qty": line["qty"],
                "rate": _currency(line["rate_paise"]),
                "amount": _currency(line["amount_paise"]),
            }
            for line in lines
        ]
        self._put_doc(
            quotation,
            {
                "items": erp_items,
                "fieldsure_last_event_id": event_id,
                "modified": doc.get("modified"),
            },
            lambda updated: (
                updated.get("fieldsure_last_event_id") == event_id
                and updated.get("docstatus") == 0
                and norm_doc(updated.get("items")) == target_norm
            ),
        )
        return quotation

    def upsert_visit(self, event_id: str, work_order_id: str, data: dict) -> ErpRef:
        work_order = data["work_order"]
        summary = f"{data.get('outcome', 'Authorised')} ({data['operation_id']})"
        service_person = work_order.get("service_person") or "Sales Team"
        return self._create(event_id, "Maintenance Visit", {
            "customer": work_order["client_id"],
            "mntc_date": data["committed_at"][:10],
            "maintenance_type": "Unscheduled", "completion_status": "Partially Completed",
            "purposes": [{"item_code": line["part_id"],
                          "serial_no": work_order["serial_no"],
                          "service_person": service_person,
                          "work_done": summary,
                          "description": f"Authorised by {data['operation_id']}"}
                         for line in data["lines"]],
        })

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("stock issue needs at least one line")
        items = [
            {
                "item_code": line["part_id"],
                "s_warehouse": self._erp_warehouse(line["warehouse_id"]),
                "qty": line["qty"],
            }
            for line in lines
        ]
        return self._create(
            event_id,
            "Stock Entry",
            {"stock_entry_type": "Material Issue", "docstatus": 1, "items": items},
        )

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("invoice needs at least one billable line")
        items = [
            {
                "item_code": line["part_id"],
                "qty": line["qty"],
                "rate": _currency(line["rate_paise"]),
                "amount": _currency(line["amount_paise"]),
            }
            for line in lines
        ]
        return self._create(
            event_id,
            "Sales Invoice",
            {"customer": lines[0]["client_id"], "currency": "INR", "docstatus": 1, "items": items},
        )

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
        if invoice.doctype != "Sales Invoice":
            raise ErpRejected("credit note requires a Sales Invoice reference")
        if type(amount_paise) is not int or amount_paise <= 0:
            raise ErpRejected("credit note amount must be positive integer paise")
        return self._create(
            event_id,
            "Sales Invoice",
            {
                "is_return": 1,
                "return_against": invoice.name,
                "docstatus": 1,
                "grand_total": f"-{_currency(amount_paise)}",
                "remarks": reason,
            },
        )

    def find_by_event_id(self, event_id: str) -> ErpRef | None:
        matches: list[ErpRef] = []
        for doctype in (
            "Stock Reservation Entry",
            "Quotation",
            "Maintenance Visit",
            "Stock Entry",
            "Sales Invoice",
        ):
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

    def _get_doc(self, doctype: str, name: str) -> dict:
        path = f"/api/resource/{quote(doctype, safe='')}/{quote(name, safe='')}"
        for attempt in range(READ_ATTEMPTS - 1):
            try:
                return _doc_data(self._send(path, {}))
            except ErpUnavailable:
                self._sleep(BACKOFF_SECONDS * 2 ** attempt)
        return _doc_data(self._send(path, {}))

    def _check_reservation_identity(
        self, doc: dict, part_id: str, warehouse_id: str, original_event_id: str
    ) -> None:
        if (
            doc.get("reservation_based_on") != "Qty"
            or doc.get("item_code") != part_id
            or doc.get("warehouse") not in (warehouse_id, self._erp_warehouse(warehouse_id))
            or doc.get("fieldsure_event_id") != original_event_id
        ):
            raise ErpRejected("ERPNext reservation identity mismatch")
        if _whole(doc.get("delivered_qty", 0)) != 0 or _whole(doc.get("picked_qty", 0)) != 0:
            raise ErpRejected("ERPNext reservation already picked or delivered")

    def _put_doc(self, ref: ErpRef, patch: dict, verify_retry) -> None:
        path = f"/api/resource/{quote(ref.doctype, safe='')}/{quote(ref.name, safe='')}"
        try:
            response = self._client.put(path, json=patch)
        except httpx.TransportError as err:
            raise ErpUnavailable("ERPNext update did not answer; lookup on retry") from err
        if response.status_code in (409, 417):
            current = self._get_doc(ref.doctype, ref.name)
            if verify_retry(current):
                return
            raise ErpRejected(f"ERPNext update conflict ({response.status_code})")
        _check_status(response)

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


def _doc_data(response: httpx.Response) -> dict:
    _check_status(response)
    try:
        data = response.json()["data"]
    except (ValueError, KeyError, TypeError) as err:
        raise ErpRejected("ERPNext reply is not the expected JSON") from err
    if not isinstance(data, dict):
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
