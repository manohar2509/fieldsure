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
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import httpx

from services.worker.erp.base import (
    ErpAdapter,
    ErpRef,
    ErpRejected,
    ErpUnavailable,
    InvoiceStatus,
    PartRequestStatus,
    StockLevel,
)

TIMEOUT = httpx.Timeout(connect=3.0, read=5.0, write=5.0, pool=3.0)
READ_ATTEMPTS = 3
BACKOFF_SECONDS = 0.2
WRITES_LATER = "This ERP operation is not implemented in M2"


@dataclass(frozen=True)
class ErpAccounts:
    """Company and accounting names the ERP needs on sales documents. Never guessed.

    All values come from the environment (ERP_COMPANY, ERP_COST_CENTER, ERP_INCOME_ACCOUNT,
    ERP_DEBIT_TO). Company and cost center are required to bill; the two accounts are optional and
    sent only when set (the site default is used otherwise).
    """
    company: str = ""
    cost_center: str = ""
    income_account: str = ""
    debit_to: str = ""
    gst_account: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> ErpAccounts:
        return cls(env.get("ERP_COMPANY", ""), env.get("ERP_COST_CENTER", ""),
                   env.get("ERP_INCOME_ACCOUNT", ""), env.get("ERP_DEBIT_TO", ""),
                   env.get("ERP_GST_ACCOUNT", ""))

    def require_billing(self) -> None:
        missing = [name for name, value in (("ERP_COMPANY", self.company),
                                            ("ERP_COST_CENTER", self.cost_center)) if not value]
        if missing:
            raise ErpRejected(f"ERP billing needs {', '.join(missing)} to be set")

    def item_fields(self) -> dict[str, str]:
        fields = {"cost_center": self.cost_center}
        if self.income_account:
            fields["income_account"] = self.income_account
        return fields

    def header_fields(self) -> dict[str, str]:
        fields = {"company": self.company}
        if self.debit_to:
            fields["debit_to"] = self.debit_to
        return fields


def sales_order_event_id(work_order_id: str) -> str:
    """One Sales Order per work order: its event id is fixed, so any later step can find it."""
    return f"WORKORDER:{work_order_id}:sales_order"


class ErpNextAdapter(ErpAdapter):
    def __init__(self, base_url: str, api_key: str, api_secret: str, *,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 reservation_bindings: dict | None = None,
                 warehouse_map: dict[str, str] | None = None,
                 accounts: ErpAccounts | None = None) -> None:
        self._accounts = accounts or ErpAccounts()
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
            "fields": json.dumps(["item_code", "warehouse", "actual_qty", "reserved_stock"]),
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
                    # Bin.reserved_stock is stock held by Stock Reservation Entries; reserved_qty
                    # is open Sales Order demand and is not used. Missing is never zero.
                    reserved_qty=_whole(row["reserved_stock"]),
                )
                for row in rows
            ]
        except (KeyError, TypeError) as err:
            raise ErpRejected("ERPNext Bin row is missing a field") from err

    def reserve(self, event_id: str, work_order_id: str, part_id: str, warehouse_id: str,
                qty: int) -> ErpRef:
        if type(qty) is not int or qty <= 0:
            raise ErpRejected("reservation quantity must be positive integer base units")
        # ERPNext only reserves against a real Sales Order item. A static binding wins when it
        # exists (the live demo job); otherwise the work order's own Sales Order is used.
        binding = self._binding(work_order_id, part_id, warehouse_id, qty)
        required_text = ("voucher_no", "voucher_detail_no", "company", "stock_uom")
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

    def _static_binding(self, work_order_id: str, part_id: str, warehouse_id: str) -> object:
        return self._reservation_bindings.get(f"{work_order_id}:{part_id}:{warehouse_id}")

    def _static_binding_any(self, work_order_id: str, part_id: str, warehouse_id: str) -> object:
        """The static binding for this warehouse, else the job's only binding for the part (the
        part was collected from the depot, so the van no longer has a binding of its own)."""
        exact = self._static_binding(work_order_id, part_id, warehouse_id)
        if exact is not None:
            return exact
        prefix = f"{work_order_id}:{part_id}:"
        found = [b for key, b in self._reservation_bindings.items() if key.startswith(prefix)]
        return found[0] if len(found) == 1 else None

    def _binding(self, work_order_id: str, part_id: str, warehouse_id: str, qty: int) -> dict:
        key = f"{work_order_id}:{part_id}:{warehouse_id}"
        binding = self._static_binding(work_order_id, part_id, warehouse_id)
        if binding is None:
            binding = self._sales_order_binding(work_order_id, part_id, warehouse_id)
        required_text = ("voucher_no", "voucher_detail_no", "company", "stock_uom")
        if (not isinstance(binding, dict)
                or any(not isinstance(binding.get(k), str) or not binding[k]
                       for k in required_text)
                or any(type(binding.get(k)) is not int or binding[k] < qty
                       for k in ("available_qty", "voucher_qty"))):
            raise ErpRejected(f"ERP reservation binding missing or invalid for {key}")
        return binding

    def _sales_order_binding(self, work_order_id: str, part_id: str, warehouse_id: str) -> dict:
        ref = self.find_by_event_id(sales_order_event_id(work_order_id))
        if ref is None or ref.doctype != "Sales Order":
            raise ErpRejected(f"no ERP Sales Order for work order {work_order_id}")
        doc = self._get_doc(ref.doctype, ref.name)
        wh_name = self._erp_warehouse(warehouse_id)
        item = _so_item(doc, part_id, wh_name)
        if item is None or doc.get("docstatus") != 1:
            raise ErpRejected(f"Sales Order {ref.name} has no open line for {part_id}")
        bins = [b for b in self.get_stock([part_id]) if b.warehouse_id == warehouse_id]
        available = sum(b.actual_qty - b.reserved_qty for b in bins)
        return {"voucher_no": ref.name, "voucher_detail_no": item["name"],
                "company": doc.get("company"), "stock_uom": item.get("stock_uom"),
                "available_qty": available, "voucher_qty": _whole(item.get("qty", 0)),
                "warehouse": wh_name}

    def ensure_sales_order(self, work_order_id: str, client_id: str, lines: list[dict],
                           delivery_date: str) -> ErpRef | None:
        """Create or extend the work order's Sales Order. Only lines without a static binding count.

        Each line holds part_id, warehouse_id, qty, rate_paise and event_id (the reservation event
        id, so a retry does not count its own reservation twice). Returns None when every line
        has a static binding. UNVERIFIED against real ERPNext until the step 3 live gate.
        """
        todo = [ln for ln in lines
                if self._static_binding(work_order_id, ln["part_id"], ln["warehouse_id"]) is None]
        if not todo:
            return None
        if not self._accounts.company:
            raise ErpRejected("Sales Order creation needs ERP_COMPANY to be set")
        wanted: dict[tuple[str, str], dict] = {}
        for ln in todo:
            if type(ln["qty"]) is not int or ln["qty"] <= 0:
                raise ErpRejected("Sales Order quantity must be positive integer base units")
            key = (ln["part_id"], self._erp_warehouse(ln["warehouse_id"]))
            entry = wanted.setdefault(
                key, {"qty": 0, "rate_paise": ln["rate_paise"], "events": set()})
            entry["qty"] += ln["qty"]
            entry["events"].add(ln["event_id"])
        so_event = sales_order_event_id(work_order_id)
        existing = self.find_by_event_id(so_event)
        if existing is None:
            return self._create(so_event, "Sales Order", {
                "customer": client_id, "company": self._accounts.company, "currency": "INR",
                "order_type": "Sales", "transaction_date": delivery_date,
                "delivery_date": delivery_date, "reserve_stock": 0, "docstatus": 1,
                "items": [{"item_code": part, "warehouse": wh, "qty": e["qty"],
                           "rate": _currency(e["rate_paise"]), "delivery_date": delivery_date}
                          for (part, wh), e in wanted.items()],
            })
        if existing.doctype != "Sales Order":
            raise ErpRejected("event id belongs to another ERP record type")
        doc = self._get_doc(existing.doctype, existing.name)
        if doc.get("docstatus") != 1 or doc.get("customer") != client_id:
            raise ErpRejected("ERPNext Sales Order identity or status mismatch")
        changes: list[dict] = []
        for (part, wh), e in wanted.items():
            item = _so_item(doc, part, wh)
            held = 0
            if item is not None:
                held = self._reserved_on_line(existing.name, item["name"], e["events"])
            need = held + e["qty"]
            if item is None:
                changes.append({"item_code": part, "warehouse": wh, "qty": need,
                                "rate": _currency(e["rate_paise"]),
                                "delivery_date": delivery_date})
            elif _whole(item.get("qty", 0)) < need:
                changes.append({"docname": item["name"], "item_code": part, "qty": need,
                                "rate": _rate_text(item.get("rate"))})
        if changes:
            self._update_child_items(existing, doc, changes)
        return existing

    def _reserved_on_line(self, so_name: str, line_name: str, own_events: set[str]) -> int:
        rows = self._get("/api/resource/Stock%20Reservation%20Entry", {
            "fields": json.dumps(["reserved_qty", "fieldsure_event_id"]),
            "filters": json.dumps([["voucher_type", "=", "Sales Order"],
                                   ["voucher_no", "=", so_name],
                                   ["voucher_detail_no", "=", line_name], ["docstatus", "=", 1]]),
            "limit_page_length": "0",
        })
        try:
            return sum(_whole(r["reserved_qty"]) for r in rows
                       if r.get("fieldsure_event_id") not in own_events)
        except (KeyError, TypeError) as err:
            raise ErpRejected("ERPNext reservation row is missing a field") from err

    def _update_child_items(self, ref: ErpRef, doc: dict, changes: list[dict]) -> None:
        """Change a submitted order's lines through ERPNext's own child update method."""
        changed = {c.get("docname") for c in changes}
        keep = [{"docname": i["name"], "item_code": i["item_code"], "qty": i["qty"],
                 "rate": _rate_text(i.get("rate"))}
                for i in doc.get("items", []) if i["name"] not in changed]
        try:
            response = self._client.post(
                "/api/method/erpnext.controllers.accounts_controller.update_child_qty_rate",
                json={"parent_doctype": "Sales Order", "parent_doctype_name": ref.name,
                      "trans_items": json.dumps(keep + changes)})
        except httpx.TransportError as err:
            raise ErpUnavailable("ERPNext order update did not answer; retry is safe") from err
        _check_status(response)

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
        if quotation.doctype != "Quotation":
            raise ErpRejected("quotation ref must be Quotation")
        doc = self._get_doc(quotation.doctype, quotation.name)
        if (
            doc.get("party_name") != client_id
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

        if not lines:
            if doc.get("docstatus") == 2 and doc.get("fieldsure_last_event_id") == event_id:
                return quotation
            if doc.get("docstatus") not in (0, 1):
                raise ErpRejected("ERPNext quotation identity or status mismatch")
            if norm_doc(doc.get("items")) != norm_expected(expected_lines):
                raise ErpRejected("ERPNext quotation items changed outside FieldSure")
            modified = doc.get("modified")
            if doc.get("docstatus") == 0:
                self._put_doc(
                    quotation,
                    {
                        "docstatus": 1,
                        "fieldsure_last_event_id": event_id,
                        "modified": modified,
                    },
                    lambda updated: (
                        updated.get("fieldsure_last_event_id") == event_id
                        and updated.get("docstatus") == 1
                    ),
                )
                modified = self._get_doc(quotation.doctype, quotation.name).get("modified")
            self._put_doc(
                quotation,
                {
                    "docstatus": 2,
                    "fieldsure_last_event_id": event_id,
                    "modified": modified,
                },
                lambda updated: (
                    updated.get("fieldsure_last_event_id") == event_id
                    and updated.get("docstatus") == 2
                ),
            )
            return quotation

        if doc.get("docstatus") != 0:
            raise ErpRejected("ERPNext quotation identity or status mismatch")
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
        completed = data.get("kind") == "complete"
        summary = f"{data.get('outcome', 'Completed' if completed else 'Authorised')} " \
                  f"({data['operation_id']})"
        service_person = work_order.get("service_person") or "Sales Team"
        return self._create(event_id, "Maintenance Visit", {
            "customer": work_order["client_id"],
            "mntc_date": data["committed_at"][:10],
            "maintenance_type": "Unscheduled",
            "completion_status": "Fully Completed" if completed else "Partially Completed",
            "purposes": [{"item_code": line["part_id"],
                          "serial_no": work_order["serial_no"],
                          "service_person": service_person,
                          "work_done": summary,
                          "description": f"{'Completed' if completed else 'Authorised'} by "
                                         f"{data['operation_id']}"}
                         for line in data["lines"]],
        })

    def issue_stock(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("stock issue needs at least one line")
        # Retry safety: a Stock Entry that exists means the reservations were already reduced.
        existing = self.find_by_event_id(event_id)
        if existing is not None:
            if existing.doctype != "Stock Entry":
                raise ErpRejected("event id belongs to another ERP record type")
            return existing
        items = []
        for index, line in enumerate(lines, 1):
            item = {
                "item_code": line["part_id"],
                "s_warehouse": self._erp_warehouse(line["warehouse_id"]),
                "qty": line["qty"],
            }
            # Link the issue to the order line it reserved against so ERPNext consumes the
            # reservation. UNVERIFIED against real ERPNext until the step 3 live gate.
            link = self._issue_link(work_order_id, line["part_id"], line["warehouse_id"])
            if link:
                item["sales_order"], item["sales_order_item"] = link
                # A Material Issue does not consume the reservation (live gate, C2), so the
                # reservation is reduced first, once, with a fixed event id per line.
                self._release_for_issue(f"{event_id}:release:{index}", link, line)
            items.append(item)
        data: dict = {"stock_entry_type": "Material Issue", "docstatus": 1, "items": items}
        if self._accounts.company:
            data["company"] = self._accounts.company
        return self._create(event_id, "Stock Entry", data)

    def _release_for_issue(self, release_event: str, link: tuple[str, str], line: dict) -> None:
        """Reduce the line's one active reservation by the quantity about to be issued.

        Safe to retry: the entry carries `fieldsure_last_event_id` = the release event id once
        reduced, and then nothing more is released. Anything unclear is refused, never guessed.
        """
        qty = line["qty"]
        if type(qty) is not int or qty <= 0:
            raise ErpRejected("issue quantity must be positive integer base units")
        rows = self._get("/api/resource/Stock%20Reservation%20Entry", {
            "fields": json.dumps(["name", "docstatus", "reserved_qty", "fieldsure_event_id",
                                  "fieldsure_last_event_id"]),
            "filters": json.dumps([["voucher_type", "=", "Sales Order"],
                                   ["voucher_no", "=", link[0]],
                                   ["voucher_detail_no", "=", link[1]]]),
            "limit_page_length": "0",
        })
        if any(r.get("fieldsure_last_event_id") == release_event for r in rows):
            return
        active = [r for r in rows if r.get("docstatus") == 1]
        if len(active) != 1:
            raise ErpRejected(f"expected one active reservation for {line['part_id']}, "
                              f"found {len(active)}")
        entry = active[0]
        held = _whole(entry.get("reserved_qty", -1))
        if held < qty or not entry.get("fieldsure_event_id"):
            raise ErpRejected(f"reservation for {line['part_id']} does not cover the issue")
        self.release_quantity(
            release_event, ErpRef("Stock Reservation Entry", entry["name"]), held, held - qty,
            part_id=line["part_id"], warehouse_id=line["warehouse_id"],
            original_event_id=entry["fieldsure_event_id"])

    def _order_link(self, work_order_id: str, line: dict) -> dict[str, str]:
        """Link an invoice line to the Sales Order line it was authorised on.

        Only when the order line exists and covers the whole quantity: ERPNext refuses to bill
        more than the order, and a refused invoice would block the work order. A line the order
        does not cover is billed unlinked, as before.
        """
        warehouse_id = line.get("warehouse_id")
        if not warehouse_id:
            return {}
        static = self._static_binding_any(work_order_id, line["part_id"], warehouse_id)
        if isinstance(static, dict):
            order, row, held = (static.get("voucher_no"), static.get("voucher_detail_no"),
                                static.get("voucher_qty"))
        else:
            ref = self.find_by_event_id(sales_order_event_id(work_order_id))
            if ref is None or ref.doctype != "Sales Order":
                return {}
            doc = self._get_doc(ref.doctype, ref.name)
            item = (_so_item(doc, line["part_id"], self._erp_warehouse(warehouse_id))
                    or _so_item_by_part(doc, line["part_id"]))
            order, row, held = (ref.name, item["name"], _whole(item.get("qty", 0))) if item \
                else (None, None, 0)
        if not (isinstance(order, str) and isinstance(row, str) and isinstance(held, int)):
            return {}
        return {"sales_order": order, "so_detail": row} if line["qty"] <= held else {}

    def _issue_link(self, work_order_id: str, part_id: str,
                    warehouse_id: str) -> tuple[str, str] | None:
        static = self._static_binding_any(work_order_id, part_id, warehouse_id)
        if isinstance(static, dict):
            order, line = static.get("voucher_no"), static.get("voucher_detail_no")
            return (order, line) if isinstance(order, str) and isinstance(line, str) else None
        ref = self.find_by_event_id(sales_order_event_id(work_order_id))
        if ref is None or ref.doctype != "Sales Order":
            return None
        doc = self._get_doc(ref.doctype, ref.name)
        item = (_so_item(doc, part_id, self._erp_warehouse(warehouse_id))
                or _so_item_by_part(doc, part_id))
        return (ref.name, item["name"]) if item else None

    def transfer_to_van(self, event_id: str, work_order_id: str, lines: list[dict]) -> ErpRef:
        if not lines:
            raise ErpRejected("transfer needs at least one line")
        for line in lines:
            if type(line["qty"]) is not int or line["qty"] <= 0:
                raise ErpRejected("transfer quantity must be positive integer base units")
            if line["from_warehouse_id"] == line["to_warehouse_id"]:
                raise ErpRejected("transfer needs two different warehouses")
        # 1. Reduce the depot reservation first: ERPNext will not move reserved stock. Each line
        #    has its own event id, so a retry that finds it done moves on.
        for line in lines:
            self.release_quantity(
                f"{event_id}:release:{line['line_no']}", ErpRef(**line["reservation"]),
                line["qty"], 0, part_id=line["part_id"], warehouse_id=line["from_warehouse_id"],
                original_event_id=line["reservation_event_id"])
        # 2. One Material Transfer for the whole pick-up. `_create` looks the event id up first.
        data: dict = {"stock_entry_type": "Material Transfer", "docstatus": 1, "items": [
            {"item_code": ln["part_id"], "qty": ln["qty"],
             "s_warehouse": self._erp_warehouse(ln["from_warehouse_id"]),
             "t_warehouse": self._erp_warehouse(ln["to_warehouse_id"])} for ln in lines]}
        if self._accounts.company:
            data["company"] = self._accounts.company
        transfer = self._create(f"{event_id}:transfer", "Stock Entry", data)
        # 3. Reserve the same quantity on the van, against the order line the depot one held.
        for line in lines:
            reservation_id = f"{event_id}:reservation:{line['line_no']}"
            if self.find_by_event_id(reservation_id) is not None:
                continue  # made by an earlier attempt; its own hold would count against stock
            binding = self._van_binding(work_order_id, line)
            self._create(reservation_id, "Stock Reservation Entry", {
                **{k: binding[k] for k in ("voucher_no", "voucher_detail_no", "company",
                                           "stock_uom", "available_qty", "voucher_qty")},
                "item_code": line["part_id"],
                "warehouse": self._erp_warehouse(line["to_warehouse_id"]),
                "reserved_qty": line["qty"], "voucher_type": "Sales Order",
                "reservation_based_on": "Qty", "docstatus": 1})
        return transfer

    def _van_binding(self, work_order_id: str, line: dict) -> dict:
        """The order line the depot reservation was made on, with the van's stock as available."""
        part, source, target = line["part_id"], line["from_warehouse_id"], line["to_warehouse_id"]
        binding = self._static_binding(work_order_id, part, source)
        if binding is None:
            binding = self._sales_order_binding(work_order_id, part, source)
        if not isinstance(binding, dict):
            raise ErpRejected(f"ERP reservation binding missing for {work_order_id}:{part}")
        van = sum(b.actual_qty - b.reserved_qty for b in self.get_stock([part])
                  if b.warehouse_id == target)
        binding = {**binding, "available_qty": van}
        text = ("voucher_no", "voucher_detail_no", "company", "stock_uom")
        if (any(not isinstance(binding.get(k), str) or not binding[k] for k in text)
                or any(type(binding.get(k)) is not int or binding[k] < line["qty"]
                       for k in ("available_qty", "voucher_qty"))):
            raise ErpRejected(f"ERP van reservation binding invalid for {work_order_id}:{part}")
        return binding

    def request_part(self, event_id: str, work_order_id: str, part_id: str, qty: int, *,
                     required_by: str, lead_time_days: int) -> ErpRef:
        if type(qty) is not int or qty <= 0:
            raise ErpRejected("a purchase request needs a positive integer quantity")
        return self._create(event_id, "Material Request", {
            "material_request_type": "Purchase", "docstatus": 1,
            "transaction_date": required_by, "schedule_date": required_by,
            "remarks": f"FieldSure work order {work_order_id}. Needed for a repair; "
                       f"usual lead time {lead_time_days} days.",
            "items": [{"item_code": part_id, "qty": qty, "schedule_date": required_by}],
            **({"company": self._accounts.company} if self._accounts.company else {}),
        })

    def part_request_status(self, event_id: str) -> PartRequestStatus | None:
        ref = self.find_by_event_id(event_id)
        if ref is None:
            return None
        if ref.doctype != "Material Request":
            raise ErpRejected("event id belongs to another ERP record type")
        doc = self._get_doc(ref.doctype, ref.name)
        if doc.get("docstatus") == 2 or doc.get("status") in ("Cancelled", "Stopped"):
            return None
        received = _percent(doc.get("per_received")) >= 100 or doc.get("status") == "Received"
        ordered = (_percent(doc.get("per_ordered")) > 0 or _percent(doc.get("per_received")) > 0
                   or doc.get("status") in ("Ordered", "Partially Ordered", "Partially Received"))
        state = "received" if received else "ordered" if ordered else "requested"
        lead = None
        items = doc.get("items") or []
        if items and isinstance(items[0], dict) and items[0].get("item_code"):
            try:
                days = self._get_doc("Item", items[0]["item_code"]).get("lead_time_days")
            except ErpRejected:
                days = None  # no readable item: the per-part default in FieldSure stands
            lead = int(days) if isinstance(days, (int, float)) and days > 0 else None
        return PartRequestStatus(state, lead)

    def cancel_part_request(self, event_id: str) -> bool:
        ref = self.find_by_event_id(event_id)
        if ref is None:
            return False
        if ref.doctype != "Material Request":
            raise ErpRejected("event id belongs to another ERP record type")
        doc = self._get_doc(ref.doctype, ref.name)
        if doc.get("docstatus") == 2:
            return True
        if _percent(doc.get("per_ordered")) > 0 or _percent(doc.get("per_received")) > 0:
            raise ErpRejected("the part is already ordered or received")
        self._put_doc(ref, {"docstatus": 2, "modified": doc.get("modified")},
                      lambda updated: updated.get("docstatus") == 2)
        return True

    def create_invoice(self, event_id: str, work_order_id: str, lines: list[dict],
                       terms: dict | None = None) -> ErpRef:
        if not lines:
            raise ErpRejected("invoice needs at least one billable line")
        self._accounts.require_billing()
        items = [
            {
                "item_code": line["part_id"],
                "qty": line["qty"],
                "rate": _currency(line["rate_paise"]),
                "amount": _currency(line["amount_paise"]),
                **self._accounts.item_fields(),
                **self._order_link(work_order_id, line),
            }
            for line in lines
        ]
        extra: dict = {}
        draft = False
        if terms is not None:
            draft = terms["mode"] == "finance_review"
            tax = terms["tax_paise"]
            if type(tax) is not int or tax < 0:
                raise ErpRejected("invoice tax must be nonnegative integer paise")
            if tax:
                if not self._accounts.gst_account:
                    raise ErpRejected("ERP billing with GST needs ERP_GST_ACCOUNT to be set")
                # One tax row of a fixed amount, so the ERP total is the server's number to the
                # paisa and never its own rounding of a rate.
                extra["taxes"] = [{
                    "charge_type": "Actual", "account_head": self._accounts.gst_account,
                    "description": f"GST {terms['tax_rate_bp'] / 100:g} percent",
                    "tax_amount": _currency(tax), "cost_center": self._accounts.cost_center}]
            if terms.get("gstin"):
                extra["billing_address_gstin"] = terms["gstin"]
                extra["customer_gstin"] = terms["gstin"]
            if terms.get("place_of_supply"):
                extra["place_of_supply"] = terms["place_of_supply"]
        return self._create(
            event_id,
            "Sales Invoice",
            {"customer": lines[0]["client_id"], "currency": "INR",
             "docstatus": 0 if draft else 1, "items": items, **extra,
             **self._accounts.header_fields()},
        )

    def submit_invoice(self, event_id: str, invoice: ErpRef) -> ErpRef:
        """Submit the draft after finance review. UNVERIFIED against real ERPNext: a PUT of
        docstatus 1 on a draft is how Frappe submits; the live gate group `invoice_review`
        proves it."""
        if invoice.doctype != "Sales Invoice":
            raise ErpRejected("only a Sales Invoice can be submitted here")
        doc = self._get_doc(invoice.doctype, invoice.name)
        if doc.get("fieldsure_event_id") and not str(doc["fieldsure_event_id"]).endswith(
                ":invoice"):
            raise ErpRejected("this Sales Invoice is not a FieldSure completion invoice")
        if doc.get("docstatus") == 1:
            return invoice
        if doc.get("docstatus") != 0:
            raise ErpRejected("only a draft Sales Invoice can be submitted")
        self._put_doc(invoice, {"docstatus": 1},
                      lambda current: current.get("docstatus") == 1)
        return invoice

    def invoice_status(self, invoice: ErpRef) -> InvoiceStatus | None:
        if invoice.doctype != "Sales Invoice":
            raise ErpRejected("only a Sales Invoice has an invoice status")
        try:
            doc = self._get_doc(invoice.doctype, invoice.name)
        except ErpRejected as err:
            if str(err).endswith("with 404"):
                return None
            raise
        if doc.get("is_return"):
            raise ErpRejected("a return invoice has no payment status here")
        return InvoiceStatus(str(doc.get("status") or ""), int(doc.get("docstatus") or 0),
                             _to_paise(doc.get("grand_total") or 0),
                             _to_paise(doc.get("outstanding_amount") or 0))

    def create_credit_note(self, event_id: str, invoice: ErpRef, amount_paise: int,
                           reason: str) -> ErpRef:
        """Return Sales Invoice: one negative line for the credited amount.

        UNVERIFIED against real ERPNext until the step 3 live gate: ERPNext builds a return from
        negative item quantities and computes the total itself, so none is set here.
        """
        if invoice.doctype != "Sales Invoice":
            raise ErpRejected("credit note requires a Sales Invoice reference")
        if type(amount_paise) is not int or amount_paise <= 0:
            raise ErpRejected("credit note amount must be positive integer paise")
        self._accounts.require_billing()
        existing = self.find_by_event_id(event_id)  # a retry returns its record, not a refusal
        if existing is not None:
            if existing.doctype != "Sales Invoice":
                raise ErpRejected("event id belongs to another ERP record type")
            return existing
        original = self._get_doc(invoice.doctype, invoice.name)
        if original.get("docstatus") != 1 or original.get("is_return"):
            raise ErpRejected("credit note needs a submitted, non-return Sales Invoice")
        returns = self._get("/api/resource/Sales%20Invoice", {
            "fields": json.dumps(["name", "grand_total"]),
            "filters": json.dumps([["return_against", "=", invoice.name], ["is_return", "=", 1],
                                   ["docstatus", "=", 1]]),
            "limit_page_length": "0",
        })
        try:
            credited = sum(abs(_to_paise(r["grand_total"])) for r in returns)
        except (KeyError, TypeError) as err:
            raise ErpRejected("ERPNext return invoice has no total") from err
        if amount_paise > _to_paise(original.get("grand_total")) - credited:
            raise ErpRejected("credit note is above what is left of the invoice total")
        first = (original.get("items") or [{}])[0]
        if not isinstance(first, dict) or not first.get("item_code"):
            raise ErpRejected("original invoice has no item to credit")
        return self._create(
            event_id,
            "Sales Invoice",
            {
                "customer": original.get("customer"),
                "currency": "INR",
                "is_return": 1,
                "return_against": invoice.name,
                "docstatus": 1,
                "items": [{"item_code": first["item_code"], "qty": -1,
                           "rate": _currency(amount_paise), **self._accounts.item_fields()}],
                "remarks": reason,
                **self._accounts.header_fields(),
            },
        )

    def find_by_event_id(self, event_id: str) -> ErpRef | None:
        matches: list[ErpRef] = []
        for doctype in (
            "Stock Reservation Entry",
            "Sales Order",
            "Quotation",
            "Maintenance Visit",
            "Stock Entry",
            "Sales Invoice",
            "Material Request",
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


def _percent(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def _currency(paise: int) -> str:
    if type(paise) is not int or paise < 0:
        raise ErpRejected("money must be nonnegative integer paise")
    return f"{paise // 100}.{paise % 100:02d}"


def _so_item(doc: dict, part_id: str, erp_warehouse: str) -> dict | None:
    for item in doc.get("items") or []:
        if (isinstance(item, dict) and item.get("item_code") == part_id
                and item.get("warehouse") in (erp_warehouse, None, "")):
            return item
    return None


def _so_item_by_part(doc: dict, part_id: str) -> dict | None:
    """The one order line for a part, whatever warehouse it names. After a pick-up the reservation
    sits on the van while the order line still names the depot. Two lines: refuse to guess."""
    found = [item for item in doc.get("items") or []
             if isinstance(item, dict) and item.get("item_code") == part_id]
    return found[0] if len(found) == 1 else None


def _to_paise(value: object) -> int:
    """Exact paise from an ERPNext currency value (a number or a string)."""
    try:
        paise = Decimal(str(value)) * 100
    except (InvalidOperation, ValueError) as err:
        raise ErpRejected("ERPNext amount is not a number") from err
    if paise != paise.to_integral_value():
        raise ErpRejected("ERPNext amount has more than two decimals")
    return int(paise)


def _rate_text(value: object) -> str:
    return _currency(_to_paise(value))
