"""Live ERP acceptance script: E01 to E06 and the three M2/M3 claims against one ERP site.

Rerunnable. It reports PASS, FAIL, SKIP or INFO per check and exits non-zero on any FAIL.

    python -m erp.live_gate                            # fake target, in memory (default)
    python -m erp.live_gate --target erpnext --label local-v15            # read-only preflight
    python -m erp.live_gate --target erpnext --label live-cloud --write   # creates records, then cleans up

Rules it keeps:
- Default is dry-run. On an ERPNext target nothing is written without `--write`.
- Credentials come only from the environment (ERP_BASE_URL, ERP_API_KEY, ERP_API_SECRET,
  ERP_RESERVATION_BINDINGS_JSON, ERP_WAREHOUSE_MAP_JSON) and are never printed.
- Every record it creates has a `fieldsure_event_id` starting with `LIVEGATE-<run id>:`. Cleanup
  touches only records with that prefix, then checks that none is left.
- The report names its target (`--label`), so a local result is never mistaken for a live one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol
from urllib.parse import quote, urlparse

import httpx

from services.worker.erp.base import (
    ErpAdapter,
    ErpError,
    ErpRef,
    ErpRejected,
    ErpUnavailable,
)
from services.worker.erp.erpnext import ErpAccounts, ErpNextAdapter
from services.worker.erp.fake import FakeErpAdapter

DOCTYPES = ("Stock Reservation Entry", "Quotation", "Maintenance Visit")
# Every doctype a run can create, in the order cleanup must remove them (dependants first):
# credit note and invoice, stock entry, reservations, quotation, visit, then the Sales Order.
CLEANUP_ORDER = ("Material Request", "Sales Invoice", "Stock Entry", "Stock Reservation Entry",
                 "Quotation", "Maintenance Visit", "Sales Order")
# A site may not have fieldsure_event_id on these yet (change request 37). A lookup that the site
# refuses is skipped, so the older groups still run and clean up; the procurement group fails by name.
OPTIONAL_DOCTYPES = ("Material Request",)
# ERPNext refuses to delete these once cancelled ("linked with GL Entry"), so cleanup only cancels them.
CANCEL_ONLY = ("Sales Invoice", "Stock Entry")
# A Sales Order is deleted when it can be; once an invoice was billed on it, ERPNext refuses and
# cleanup leaves it cancelled (the same rule as CANCEL_ONLY).
GROUPS = ("base", "sales-order", "completion", "pickup", "procurement")
# Opt-in only: never part of a default run, because it adds a permanent cancelled Sales Invoice
# (change request 41). Name it with --only invoice-review.
OPT_IN_GROUPS = ("invoice-review", "labour-invoice")
IR_SUBTOTAL_PAISE, IR_TAX_PAISE = 96000, 17280  # 300 g at 320 paise, 18 percent
MAX_RECORDS = 20  # hard cap on records one run may create
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
SO_QTY, CO_QTY, CREDIT_PAISE = 200, 300, 30000  # grams
PASS, FAIL, SKIP, INFO = "PASS", "FAIL", "SKIP", "INFO"
GAS, SENSOR = "RF-410A", "PT-01"
GAS_WAREHOUSE, SENSOR_WAREHOUSE = "V-17", "DEPOT-MADHAPUR"
GAS_QTY, GAS_KEEP = 1000, 400  # grams reserved, grams still reserved after the cancel
GAS_RATE_PAISE, SENSOR_RATE_PAISE = 320, 120000


@dataclass
class Check:
    id: str
    title: str
    status: str
    detail: str = ""
    records: list[str] = field(default_factory=list)


class Probe(Protocol):
    """What the script needs beyond the adapter: raw reads, direct edits and cleanup."""

    def preflight(self, bindings: Mapping[str, dict]) -> list[Check]: ...
    def count(self, event_id: str) -> int: ...
    def reservation(self, ref: ErpRef) -> tuple[int, int]: ...  # (docstatus, reserved_qty)
    def bin_reserved(self, part_id: str, warehouse_id: str) -> int: ...  # Bin.reserved_stock
    def invoice(self, ref: ErpRef) -> tuple[int, int, bool]: ...  # (docstatus, grand_total paise, is_return)
    def invoice_order(self, ref: ErpRef) -> str | None: ...  # Sales Order the first line is billed on
    def quotation(self, ref: ErpRef) -> dict[str, int]: ...  # part_id to qty
    def edit_reservation_directly(self, ref: ErpRef, qty: int) -> None: ...
    def edit_quotation_directly(self, ref: ErpRef, part_id: str, qty: int) -> None: ...
    def cleanup(self, prefix: str) -> int: ...
    def leftovers(self, prefix: str) -> int: ...  # records not cleaned (cancelled CANCEL_ONLY ones do not count)
    def kept_cancelled(self, prefix: str) -> list[str]: ...  # "Doctype NAME" of cancelled records left behind


class LostReply(ErpUnavailable):
    pass


@dataclass
class Target:
    label: str
    kind: str  # "fake" or "erpnext"
    adapter: ErpAdapter
    probe: Probe
    # Returns an adapter whose next write is saved by the ERP but whose reply is lost, plus a
    # function that arms it.
    lossy: Callable[[], tuple[ErpAdapter, Callable[[], None]]]
    bindings: Mapping[str, dict]
    work_order_id: str = "WO-4412"


# ----------------------------------------------------------------------------------------------
# The checks


def _lines(gas_qty: int) -> list[dict]:
    return [
        {"part_id": GAS, "qty": gas_qty, "rate_paise": GAS_RATE_PAISE,
         "amount_paise": gas_qty * GAS_RATE_PAISE, "client_id": "CL-01"},
        {"part_id": SENSOR, "qty": 1, "rate_paise": SENSOR_RATE_PAISE,
         "amount_paise": SENSOR_RATE_PAISE, "client_id": "CL-01"},
    ]


def _visit_data(op: str) -> dict:
    return {"work_order": {"client_id": "CL-01", "serial_no": "VRF-02",
                           "service_person": "Sales Team"},
            "committed_at": "2026-12-04T10:00:00+00:00", "operation_id": op,
            "outcome": "Authorised", "lines": [{"part_id": GAS}, {"part_id": SENSOR}]}


def _expect_reject(fn: Callable[[], object]) -> str | None:
    """Return None when the call was refused with ErpRejected, else a description of what happened."""
    try:
        fn()
    except ErpRejected:
        return None
    except ErpError as err:
        return f"raised {type(err).__name__} instead of ErpRejected"
    return "was accepted"


def run_base_checks(t: Target, run_id: str) -> list[Check]:
    op = f"LIVEGATE-{run_id}"
    wo = t.work_order_id
    ev = {
        "gas": f"{op}:authorise:reservation:1", "sensor": f"{op}:authorise:reservation:2",
        "quote": f"{op}:authorise:quotation", "visit": f"{op}:authorise:visit",
        "gas_lost": f"{op}B:authorise:reservation:1",
    }
    out: list[Check] = []
    a, p = t.adapter, t.probe

    def add(cid: str, title: str, ok: bool, detail: str = "", records: list[str] | None = None):
        out.append(Check(cid, title, PASS if ok else FAIL, detail, records or []))

    # E00 authorise creates the reservations, the quotation and the visit once.
    try:
        gas = a.reserve(ev["gas"], wo, GAS, GAS_WAREHOUSE, GAS_QTY)
        sensor = a.reserve(ev["sensor"], wo, SENSOR, SENSOR_WAREHOUSE, 1)
        quote_ref = a.create_quotation(ev["quote"], wo, _lines(GAS_QTY))
        visit = a.upsert_visit(ev["visit"], wo, _visit_data(op))
    except ErpError as err:
        out.append(Check("A1", "authorise creates reservations, quotation and visit once", FAIL,
                         f"{type(err).__name__}: {err}"))
        return out
    refs = [gas, sensor, quote_ref, visit]
    names = [f"{r.doctype} {r.name} <- {k}" for r, k in zip(refs, (ev["gas"], ev["sensor"],
                                                                     ev["quote"], ev["visit"]), strict=True)]
    counts = [p.count(ev[k]) for k in ("gas", "sensor", "quote", "visit")]
    add("A1", "authorise creates reservations, quotation and visit once",
        counts == [1, 1, 1, 1] and p.reservation(gas) == (1, GAS_QTY), f"counts per event id {counts}", names)

    # E-duplicate: the same event delivered twice finds the existing record.
    try:
        again = [a.reserve(ev["gas"], wo, GAS, GAS_WAREHOUSE, GAS_QTY),
                 a.reserve(ev["sensor"], wo, SENSOR, SENSOR_WAREHOUSE, 1),
                 a.create_quotation(ev["quote"], wo, _lines(GAS_QTY)),
                 a.upsert_visit(ev["visit"], wo, _visit_data(op))]
        counts2 = [p.count(ev[k]) for k in ("gas", "sensor", "quote", "visit")]
        add("A2", "same event delivered twice creates nothing new (lookup by fieldsure_event_id)",
            again == refs and counts2 == [1, 1, 1, 1], f"same refs {again == refs}, counts {counts2}")
    except ErpError as err:
        out.append(Check("A2", "same event delivered twice creates nothing new", FAIL, f"{type(err).__name__}: {err}"))

    # E03 lost reply after save: ERP saved, caller saw a timeout, the retry finds the record.
    lossy, arm = t.lossy()
    arm()
    try:
        lossy.reserve(ev["gas_lost"], wo, GAS, GAS_WAREHOUSE, 100)
        first = "no error raised"
    except ErpUnavailable:
        first = "ErpUnavailable"
    except ErpError as err:
        first = f"{type(err).__name__}: {err}"
    try:
        retry = a.reserve(ev["gas_lost"], wo, GAS, GAS_WAREHOUSE, 100)
        n = p.count(ev["gas_lost"])
        add("E03", "lost reply after save recovers by lookup, one record", first == "ErpUnavailable" and n == 1,
            f"first call: {first}; records with the event id: {n}", [f"{retry.doctype} {retry.name} <- {ev['gas_lost']}"])
    except ErpError as err:
        out.append(Check("E03", "lost reply after save recovers by lookup", FAIL, f"first call: {first}; retry {type(err).__name__}: {err}"))

    # E06 a cancellation can never run before the authorisation exists: unknown refs are refused.
    ghost_res = ErpRef("Stock Reservation Entry", f"LIVEGATE-NOPE-{run_id}")
    ghost_quote = ErpRef("Quotation", f"LIVEGATE-NOPE-{run_id}")
    before = [p.count(f"{op}Z:cancel:release:1"), p.count(f"{op}Z:cancel:quotation")]
    bad1 = _expect_reject(lambda: a.release_quantity(
        f"{op}Z:cancel:release:1", ghost_res, GAS_QTY, GAS_KEEP, part_id=GAS,
        warehouse_id=GAS_WAREHOUSE, original_event_id=f"{op}Z:authorise:reservation:1"))
    bad2 = _expect_reject(lambda: a.amend_quotation(
        f"{op}Z:cancel:quotation", ghost_quote, wo, _lines(GAS_KEEP), client_id="CL-01",
        original_event_id=f"{op}Z:authorise:quotation", expected_lines=_lines(GAS_QTY)))
    after = [p.count(f"{op}Z:cancel:release:1"), p.count(f"{op}Z:cancel:quotation")]
    add("E06a", "cancel before authorise is refused and creates nothing (adapter level)",
        bad1 is None and bad2 is None and before == after,
        f"release {bad1 or 'refused'}; amend {bad2 or 'refused'}. Queue ordering (PENDING predecessor "
        "blocks the cancel) is checked in the outbox end-to-end run, not here.")

    # Cancel: gas partly released (absolute reserved_qty), quotation amended, sensor stays.
    cancel_ev = {"release": f"{op}:cancel:release:1", "quote": f"{op}:cancel:quotation"}
    try:
        a.release_quantity(cancel_ev["release"], gas, GAS_QTY, GAS_KEEP, part_id=GAS,
                           warehouse_id=GAS_WAREHOUSE, original_event_id=ev["gas"])
        a.amend_quotation(cancel_ev["quote"], quote_ref, wo, _lines(GAS_KEEP), client_id="CL-01",
                          original_event_id=ev["quote"], expected_lines=_lines(GAS_QTY))
        res_state, sensor_state, qstate = p.reservation(gas), p.reservation(sensor), p.quotation(quote_ref)
        add("A3", "cancel releases unused gas to an absolute quantity, amends the quotation, sensor stays",
            res_state == (1, GAS_KEEP) and sensor_state == (1, 1) and qstate == {GAS: GAS_KEEP, SENSOR: 1},
            f"gas reservation (docstatus, qty) {res_state}; sensor {sensor_state}; quotation {qstate}")
        # Retry of the same cancel events must not release again.
        a.release_quantity(cancel_ev["release"], gas, GAS_QTY, GAS_KEEP, part_id=GAS,
                           warehouse_id=GAS_WAREHOUSE, original_event_id=ev["gas"])
        a.amend_quotation(cancel_ev["quote"], quote_ref, wo, _lines(GAS_KEEP), client_id="CL-01",
                          original_event_id=ev["quote"], expected_lines=_lines(GAS_QTY))
        add("A4", "duplicate cancel delivery changes nothing (no second release)",
            p.reservation(gas) == (1, GAS_KEEP) and p.quotation(quote_ref) == {GAS: GAS_KEEP, SENSOR: 1},
            f"gas {p.reservation(gas)}, quotation {p.quotation(quote_ref)}")
    except ErpError as err:
        out.append(Check("A3", "cancel releases gas partially and amends the quotation", FAIL, f"{type(err).__name__}: {err}"))
        return out

    # E05 a direct edit in the ERP is refused as a visible conflict.
    p.edit_reservation_directly(gas, GAS_KEEP + 50)
    p.edit_quotation_directly(quote_ref, GAS, GAS_KEEP + 50)
    r1 = _expect_reject(lambda: a.release_quantity(
        f"{op}:cancel2:release:1", gas, GAS_KEEP, 100, part_id=GAS, warehouse_id=GAS_WAREHOUSE,
        original_event_id=ev["gas"]))
    r2 = _expect_reject(lambda: a.amend_quotation(
        f"{op}:cancel2:quotation", quote_ref, wo, _lines(100), client_id="CL-01",
        original_event_id=ev["quote"], expected_lines=_lines(GAS_KEEP)))
    add("E05", "direct ERP edit is detected and refused, nothing overwritten",
        r1 is None and r2 is None and p.reservation(gas) == (1, GAS_KEEP + 50)
        and p.quotation(quote_ref).get(GAS) == GAS_KEEP + 50,
        f"release {r1 or 'refused'}; amend {r2 or 'refused'}; edited values kept: "
        f"{p.reservation(gas)}, {p.quotation(quote_ref)}")
    return out


def _fail(cid: str, title: str, err: Exception) -> Check:
    hint = ""
    if isinstance(err, ErpRejected):
        hint = " (refused: see the runbook section 'Live ERP step 3 gate' for how to read this)"
    return Check(cid, title, FAIL, f"{type(err).__name__}: {err}{hint}")


def _so_lines(qty: int, op: str, tag: str) -> list[dict]:
    return [{"part_id": GAS, "warehouse_id": GAS_WAREHOUSE, "qty": qty, "rate_paise": GAS_RATE_PAISE,
             "event_id": f"{op}:{tag}:reservation:1"}]


def _ensure_so(t: Target, wo: str, lines: list[dict]) -> ErpRef | None:
    ensure = getattr(t.adapter, "ensure_sales_order", None)
    if ensure is None:
        raise ErpRejected("this adapter has no ensure_sales_order")
    return ensure(wo, "CL-01", lines, "2026-12-31")


def run_sales_order_checks(t: Target, run_id: str) -> list[Check]:
    """S1 to S4: the Sales Order per work order, and Bin.reserved_stock moving with a reservation."""
    op = f"LIVEGATE-{run_id}"
    wo = f"{op}-SO"
    so_event = f"WORKORDER:{wo}:sales_order"
    res_event = f"{op}:so:reservation:1"
    a, p = t.adapter, t.probe
    out: list[Check] = []
    lines = _so_lines(SO_QTY, op, "so")
    try:
        so = _ensure_so(t, wo, lines)
        found = a.find_by_event_id(so_event)
        out.append(Check("S1", "Sales Order is created for the work order and found again by event id",
                         PASS if so is not None and so.doctype == "Sales Order" and found == so else FAIL,
                         f"created {so}, found {found}", [f"Sales Order {so.name if so else '?'} <- {so_event}"]))
        again = _ensure_so(t, wo, lines)
        n = p.count(so_event)
        out.append(Check("S2", "a second ensure_sales_order makes no duplicate",
                         PASS if again == so and n == 1 else FAIL, f"same ref {again == so}, records with the event id {n}"))
        before = p.bin_reserved(GAS, GAS_WAREHOUSE)
        res = a.reserve(res_event, wo, GAS, GAS_WAREHOUSE, SO_QTY)
        held = p.bin_reserved(GAS, GAS_WAREHOUSE)
        out.append(Check("S3", "Bin.reserved_stock rises by the reserved quantity", PASS if held == before + SO_QTY else FAIL,
                         f"before {before}, after reserve {held}, reserved {SO_QTY}",
                         [f"{res.doctype} {res.name} <- {res_event}"]))
        a.release_quantity(f"{op}:so:release:1", res, SO_QTY, 0, part_id=GAS, warehouse_id=GAS_WAREHOUSE,
                           original_event_id=res_event)
        back = p.bin_reserved(GAS, GAS_WAREHOUSE)
        out.append(Check("S4", "Bin.reserved_stock returns after the reservation is released",
                         PASS if back == before else FAIL, f"before {before}, after release {back}"))
    except ErpError as err:
        out.append(_fail("S1" if not out else f"S{len(out) + 1}", "Sales Order and reservation checks", err))
    return out


def run_completion_checks(t: Target, run_id: str) -> list[Check]:
    """C1 to C7: stock issue, invoice, partial credit note, refusal above what is left, lookups."""
    op = f"LIVEGATE-{run_id}"
    wo = f"{op}-CO"
    ev = {"res": f"{op}:co:reservation:1", "issue": f"{op}:co:issue", "invoice": f"{op}:co:invoice",
          "credit": f"{op}:co:credit:1", "credit2": f"{op}:co:credit:2"}
    a, p = t.adapter, t.probe
    out: list[Check] = []
    amount = CO_QTY * GAS_RATE_PAISE
    inv_lines = [{"part_id": GAS, "qty": CO_QTY, "rate_paise": GAS_RATE_PAISE, "amount_paise": amount,
                  "client_id": "CL-01", "warehouse_id": GAS_WAREHOUSE}]
    try:
        so = _ensure_so(t, wo, _so_lines(CO_QTY, op, "co"))
        before = p.bin_reserved(GAS, GAS_WAREHOUSE)
        res = a.reserve(ev["res"], wo, GAS, GAS_WAREHOUSE, CO_QTY)
        held = p.bin_reserved(GAS, GAS_WAREHOUSE)
        out.append(Check("C1", "completion setup: Sales Order and reservation exist", PASS if held == before + CO_QTY else FAIL,
                         f"reserved_stock {before} to {held}",
                         [f"Sales Order {so.name if so else '?'}", f"{res.doctype} {res.name} <- {ev['res']}"]))
        issue = a.issue_stock(ev["issue"], wo, [{"part_id": GAS, "warehouse_id": GAS_WAREHOUSE, "qty": CO_QTY}])
        after = p.bin_reserved(GAS, GAS_WAREHOUSE)
        out.append(Check("C2", "reservation reduced, then stock issued: Bin.reserved_stock is back to where it was",
                         PASS if after == before else FAIL, f"reserved_stock before {before}, after release and issue {after}",
                         [f"{issue.doctype} {issue.name} <- {ev['issue']}"]))
        inv = a.create_invoice(ev["invoice"], wo, inv_lines)
        status, total, is_return = p.invoice(inv)
        out.append(Check("C3", "Sales Invoice is created and submitted",
                         PASS if status == 1 and not is_return and total >= amount else FAIL,
                         f"docstatus {status}, grand total {total} paise (lines {amount}; more means tax was added)",
                         [f"{inv.doctype} {inv.name} <- {ev['invoice']}"]))
        billed_on = p.invoice_order(inv)
        out.append(Check("C3b", "the invoice line is billed on the work order's Sales Order",
                         PASS if billed_on else FAIL, f"Sales Order on the invoice line: {billed_on}",
                         [f"{inv.doctype} {inv.name}"]))
        credit = a.create_credit_note(ev["credit"], inv, CREDIT_PAISE, "live gate partial credit")
        c_status, c_total, c_return = p.invoice(credit)
        again = a.create_credit_note(ev["credit"], inv, CREDIT_PAISE, "live gate partial credit")
        out.append(Check("C4", "partial credit note is a submitted return invoice, once",
                         PASS if c_status == 1 and c_return and c_total == -CREDIT_PAISE and again == credit
                         and p.count(ev["credit"]) == 1 else FAIL,
                         f"docstatus {c_status}, is_return {c_return}, total {c_total} paise, same on retry {again == credit}",
                         [f"{credit.doctype} {credit.name} <- {ev['credit']}"]))
        over = total - CREDIT_PAISE + 100
        refused = _expect_reject(lambda: a.create_credit_note(ev["credit2"], inv, over, "above what is left"))
        out.append(Check("C5", "a second credit note above the remaining invoice total is refused",
                         PASS if refused is None and p.count(ev["credit2"]) == 0 else FAIL,
                         f"asked {over} paise, left {total - CREDIT_PAISE}: {refused or 'refused, nothing created'}"))
        looked = {"Sales Order": a.find_by_event_id(f"WORKORDER:{wo}:sales_order"),
                  "Stock Entry": a.find_by_event_id(ev["issue"]), "Sales Invoice": a.find_by_event_id(ev["invoice"])}
        ok = all(r is not None and r.doctype == dt for dt, r in looked.items())
        out.append(Check("C6", "lookup by event id works on Sales Order, Stock Entry and Sales Invoice",
                         PASS if ok and looked["Stock Entry"] == issue and looked["Sales Invoice"] == inv else FAIL,
                         f"found {looked}"))
        none = a.find_by_event_id(f"{op}:co:nothing")
        out.append(Check("C7", "lookup of an unknown event id finds nothing", PASS if none is None else FAIL, f"found {none}"))
    except ErpError as err:
        out.append(_fail(f"C{len(out) + 1}", "completion checks", err))
    return out


def run_pickup_checks(t: Target, run_id: str) -> list[Check]:
    """T1 to T4: collecting a depot part moves its reservation to the van (change request 35)."""
    op = f"LIVEGATE-{run_id}"
    wo = f"{op}-PU"
    res_event, pick = f"{op}:pu:reservation:1", f"{op}:pu:pickup"
    a, p = t.adapter, t.probe
    out: list[Check] = []
    line = {"part_id": SENSOR, "warehouse_id": SENSOR_WAREHOUSE, "qty": 1,
            "rate_paise": SENSOR_RATE_PAISE, "event_id": res_event}
    try:
        so = _ensure_so(t, wo, [line])
        depot_res = a.reserve(res_event, wo, SENSOR, SENSOR_WAREHOUSE, 1)
        depot_before = p.bin_reserved(SENSOR, SENSOR_WAREHOUSE)
        van_before = p.bin_reserved(SENSOR, GAS_WAREHOUSE)
        out.append(Check("T1", "pick-up setup: the depot reservation exists on the work order's Sales Order",
                         PASS if so is not None and depot_before >= 1 else FAIL,
                         f"depot reserved_stock {depot_before}, van {van_before}",
                         [f"Sales Order {so.name if so else '?'}", f"{depot_res.doctype} {depot_res.name} <- {res_event}"]))
        move = [{"line_no": 1, "part_id": SENSOR, "qty": 1, "from_warehouse_id": SENSOR_WAREHOUSE,
                 "to_warehouse_id": GAS_WAREHOUSE, "reservation": vars(depot_res),
                 "reservation_event_id": res_event}]
        entry = a.transfer_to_van(pick, wo, move)
        depot_after, van_after = p.bin_reserved(SENSOR, SENSOR_WAREHOUSE), p.bin_reserved(SENSOR, GAS_WAREHOUSE)
        out.append(Check("T2", "Material Transfer posted and the reservation moved: depot reserved_stock falls, van rises",
                         PASS if entry.doctype == "Stock Entry" and depot_after == depot_before - 1
                         and van_after == van_before + 1 else FAIL,
                         f"depot {depot_before} to {depot_after}, van {van_before} to {van_after}",
                         [f"{entry.doctype} {entry.name} <- {pick}:transfer"]))
        again = a.transfer_to_van(pick, wo, move)
        counts = (p.count(f"{pick}:transfer"), p.count(f"{pick}:reservation:1"))
        out.append(Check("T3", "a second pick-up makes no duplicate transfer or reservation",
                         PASS if again == entry and counts == (1, 1) else FAIL,
                         f"same entry {again == entry}, records with the event ids {counts}"))
        issue = a.issue_stock(f"{op}:pu:issue", wo, [{"part_id": SENSOR, "warehouse_id": GAS_WAREHOUSE, "qty": 1}])
        van_end = p.bin_reserved(SENSOR, GAS_WAREHOUSE)
        out.append(Check("T4", "completion issues the collected part from the van and consumes the van reservation",
                         PASS if van_end == van_before else FAIL, f"van reserved_stock after issue {van_end}, started {van_before}",
                         [f"{issue.doctype} {issue.name} <- {op}:pu:issue"]))
    except ErpError as err:
        out.append(_fail(f"T{len(out) + 1}", "pick-up checks", err))
    return out


def run_procurement_checks(t: Target, run_id: str) -> list[Check]:
    """M1 to M4: a purchase request is created once, found again, read and cancelled (change
    request 37). The ERP adapter looks up by fieldsure_event_id before it creates."""
    op = f"LIVEGATE-{run_id}"
    event = f"{op}:mr:procurement:1"
    a, p = t.adapter, t.probe
    out: list[Check] = []
    try:
        ref = a.request_part(event, f"{op}-MR", SENSOR, 1, required_by="2099-01-01", lead_time_days=3)
        out.append(Check("M1", "a purchase-type Material Request is created for the part",
                         PASS if ref.doctype == "Material Request" else FAIL, f"{ref.doctype} {ref.name}",
                         [f"{ref.doctype} {ref.name} <- {event}"]))
        again = a.request_part(event, f"{op}-MR", SENSOR, 1, required_by="2099-01-01", lead_time_days=3)
        count = p.count(event)
        out.append(Check("M2", "a second request for the same event id makes no duplicate",
                         PASS if again == ref and count == 1 else FAIL, f"same request {again == ref}, records {count}"))
        status = a.part_request_status(event)
        out.append(Check("M3", "a new request reads back as requested, not ordered or received",
                         PASS if status is not None and status.state == "requested" else FAIL,
                         f"state {status.state if status else None}, item lead time {status.lead_time_days if status else None}"))
        cancelled = a.cancel_part_request(event)
        gone = a.part_request_status(event)
        out.append(Check("M4", "a request nobody has ordered can be cancelled",
                         PASS if cancelled and gone is None else FAIL, f"cancelled {cancelled}, status after {gone}"))
    except ErpError as err:
        out.append(_fail(f"M{len(out) + 1}", "procurement checks", err))
    return out


def run_labour_invoice_checks(t: Target, run_id: str) -> list[Check]:
    """L1 (change request 42): Sales Invoice accepts a labour service Item with no warehouse."""
    op = f"LIVEGATE-{run_id}"
    wo, event = f"{op}-LAB", f"{op}:lab:invoice"
    a, p = t.adapter, t.probe
    out: list[Check] = []
    lines = [{"part_id": "LAB-REPAIR-HR", "qty": 2, "rate_paise": 60000,
              "amount_paise": 120000, "client_id": "CL-01", "line_kind": "labour"}]
    try:
        inv = a.create_invoice(event, wo, lines)
        status, total, _ = p.invoice(inv)
        out.append(Check("L1", "Sales Invoice bills a labour service Item without warehouse",
                         PASS if status == "Unpaid" and total == 120000 else FAIL,
                         f"{inv.name}: status={status} total_paise={total}"))
    except Exception as exc:
        out.append(Check("L1", "labour invoice line", FAIL, str(exc)))
    return out


def run_invoice_review_checks(t: Target, run_id: str) -> list[Check]:
    """I1 to I4 (change request 41): a finance-review invoice is a draft with one tax row, reads
    back as Draft, is submitted by the review step once, and then reads as submitted."""
    op = f"LIVEGATE-{run_id}"
    wo, event = f"{op}-IR", f"{op}:ir:invoice"
    a, p = t.adapter, t.probe
    out: list[Check] = []
    lines = [{"part_id": GAS, "qty": CO_QTY, "rate_paise": GAS_RATE_PAISE, "amount_paise": IR_SUBTOTAL_PAISE,
              "client_id": "CL-01", "warehouse_id": GAS_WAREHOUSE}]
    terms = {"mode": "finance_review", "tax_rate_bp": 1800, "tax_paise": IR_TAX_PAISE,
             "gstin": "29ABCDE1234F1Z5", "place_of_supply": "Karnataka"}
    try:
        _ensure_so(t, wo, _so_lines(CO_QTY, op, "ir"))
        inv = a.create_invoice(event, wo, lines, terms)
        status, total, _ = p.invoice(inv)
        out.append(Check("I1", "a finance-review invoice is a draft whose total is the lines plus the tax row",
                         PASS if status == 0 and total == IR_SUBTOTAL_PAISE + IR_TAX_PAISE else FAIL,
                         f"docstatus {status}, grand total {total} paise, expected {IR_SUBTOTAL_PAISE + IR_TAX_PAISE}",
                         [f"{inv.doctype} {inv.name} <- {event}"]))
        read = a.invoice_status(inv)
        out.append(Check("I2", "the status read says Draft and nothing is written",
                         PASS if read is not None and read.status == "Draft" and read.docstatus == 0 else FAIL,
                         f"status {read.status if read else None}"))
        a.submit_invoice(f"{op}:ir:invoice_submit", inv)
        after, _, _ = p.invoice(inv)
        read = a.invoice_status(inv)
        out.append(Check("I3", "the review step submits the draft and the status moves on",
                         PASS if after == 1 and read is not None and read.status != "Draft" else FAIL,
                         f"docstatus {after}, status {read.status if read else None}"))
        a.submit_invoice(f"{op}:ir:invoice_submit", inv)
        out.append(Check("I4", "a second submit changes nothing and makes no duplicate",
                         PASS if p.invoice(inv)[0] == 1 and p.count(event) == 1 else FAIL,
                         f"records {p.count(event)}"))
    except ErpError as err:
        out.append(_fail(f"I{len(out) + 1}", "invoice review checks", err))
    return out


def planned_records(run_id: str, groups: tuple[str, ...]) -> list[str]:
    """What a write run would create. Printed by the dry run and used for the cap."""
    op = f"LIVEGATE-{run_id}"
    plan: list[str] = []
    if "base" in groups:
        plan += [f"Stock Reservation Entry <- {op}:authorise:reservation:1", f"Stock Reservation Entry <- {op}:authorise:reservation:2",
                 f"Quotation <- {op}:authorise:quotation", f"Maintenance Visit <- {op}:authorise:visit",
                 f"Stock Reservation Entry <- {op}B:authorise:reservation:1"]
    if "sales-order" in groups:
        plan += [f"Sales Order <- WORKORDER:{op}-SO:sales_order", f"Stock Reservation Entry <- {op}:so:reservation:1"]
    if "completion" in groups:
        plan += [f"Sales Order <- WORKORDER:{op}-CO:sales_order", f"Stock Reservation Entry <- {op}:co:reservation:1",
                 f"Stock Entry <- {op}:co:issue", f"Sales Invoice <- {op}:co:invoice", f"Sales Invoice (credit note) <- {op}:co:credit:1"]
    if "pickup" in groups:
        plan += [f"Sales Order <- WORKORDER:{op}-PU:sales_order", f"Stock Reservation Entry <- {op}:pu:reservation:1",
                 f"Stock Entry (transfer) <- {op}:pu:pickup:transfer", f"Stock Reservation Entry <- {op}:pu:pickup:reservation:1",
                 f"Stock Entry (issue) <- {op}:pu:issue"]
    if "procurement" in groups:
        plan += [f"Material Request <- {op}:mr:procurement:1"]
    if "invoice-review" in groups:
        plan += [f"Sales Order <- WORKORDER:{op}-IR:sales_order",
                 f"Sales Invoice (draft, then submitted) <- {op}:ir:invoice"]
    if "labour-invoice" in groups:
        plan += [f"Sales Invoice (labour service item) <- {op}:lab:invoice"]
    return plan


def run_write_checks(t: Target, run_id: str, groups: tuple[str, ...] = GROUPS) -> list[Check]:
    runners = {"base": run_base_checks, "sales-order": run_sales_order_checks, "completion": run_completion_checks,
               "pickup": run_pickup_checks, "procurement": run_procurement_checks,
               "invoice-review": run_invoice_review_checks,
               "labour-invoice": run_labour_invoice_checks}
    prefix = f"LIVEGATE-{run_id}"
    out: list[Check] = []
    planned = len(planned_records(run_id, groups))
    if planned > MAX_RECORDS:
        return [Check("CAP", "record cap", FAIL, f"plan creates {planned} records, cap is {MAX_RECORDS}")]
    for g in groups:
        made = t.probe.leftovers(prefix)
        if made > MAX_RECORDS:
            out.append(Check("CAP", "record cap", FAIL, f"{made} records exist, cap is {MAX_RECORDS}; stopped before {g}"))
            break
        out += runners[g](t, run_id)
        if g == "base" and any(c.status == FAIL for c in out):
            break
    return out


def run_cleanup(t: Target, run_id: str) -> Check:
    prefix = f"LIVEGATE-{run_id}"
    try:
        removed = t.probe.cleanup(prefix)
    except httpx.HTTPError as err:
        left = t.probe.leftovers(prefix)
        return Check("CLEAN", "cleanup removed every record this run created", FAIL,
                     f"cleanup stopped: {type(err).__name__}: {err}; {left} records with prefix {prefix} are still in the ERP, "
                     "remove them by hand (cancel, then delete, dependants first)")
    left = t.probe.leftovers(prefix)
    kept = t.probe.kept_cancelled(prefix)
    note = (f"; {len(kept)} cancelled Sales Invoices and Stock Entries stay in the ERP for good "
            "(it will not delete them)") if kept else ""
    return Check("CLEAN", "no record of this run is left submitted and every other record is gone",
                 PASS if left == 0 else FAIL, f"handled {removed}, left {left}{note}", kept)


def run(t: Target, *, write: bool, run_id: str, groups: tuple[str, ...] = GROUPS) -> list[Check]:
    checks = t.probe.preflight(t.bindings)
    if t.kind == "erpnext" and not write:
        plan = planned_records(run_id, groups)
        checks.append(Check("WRITE", "write checks, cleanup", SKIP,
                            f"dry run: would create {len(plan)} records (cap {MAX_RECORDS}), then delete them all by prefix "
                            f"LIVEGATE-{run_id} in the order {' > '.join(CLEANUP_ORDER)}; pass --write to run"
                            + ("; WARNING: a write run of the completion group permanently adds 3 Sales Invoices "
                               "and 1 Stock Entry per run (cancelled, never deletable); name it with --only completion"
                               if "completion" in groups else "")
                            + ("; WARNING: a write run of the pickup group moves 1 unit of stock between two warehouses and "
                               "adds 2 Stock Entries per run (cancelled, never deletable); name it with --only pickup"
                               if "pickup" in groups else "")
                            + ("; WARNING: a write run of the invoice-review group permanently adds 1 submitted "
                               "Sales Invoice with a GST tax row per run (cancelled, never deletable); it needs "
                               "ERP_GST_ACCOUNT and is never part of a default run"
                               if "invoice-review" in groups else ""),
                            [f"would create {r}" for r in plan] + [f"would delete every record with prefix LIVEGATE-{run_id}"]))
        return checks
    try:
        checks += run_write_checks(t, run_id, groups)
    finally:
        checks.append(run_cleanup(t, run_id))
    return checks


def render(checks: list[Check], target: str, run_id: str) -> str:
    lines = [f"target: {target}   run: LIVEGATE-{run_id}"]
    for c in checks:
        lines.append(f"[{c.status}] {c.id}: {c.title}" + (f" | {c.detail}" if c.detail else ""))
        lines += [f"        {r}" for r in c.records]
    bad = sum(c.status == FAIL for c in checks)
    lines.append(f"result: {'FAIL' if bad else 'OK'} ({sum(c.status == PASS for c in checks)} pass, {bad} fail, "
                 f"{sum(c.status == SKIP for c in checks)} skipped)")
    return "\n".join(lines)


# ----------------------------------------------------------------------------------------------
# Fake target


class _LossyFake(FakeErpAdapter):
    armed = False

    def reserve(self, *args, **kwargs):
        ref = super().reserve(*args, **kwargs)
        if self.armed:
            self.armed = False
            raise LostReply("reply lost after save")
        return ref


def _owned_event(event_id: str, prefix: str) -> bool:
    """A run's records: its own ids, and the work order Sales Order ids built from its work orders."""
    return event_id.startswith(prefix) or event_id.startswith(f"WORKORDER:{prefix}")


class FakeProbe:
    def __init__(self, fake: FakeErpAdapter) -> None:
        self.f = fake

    def preflight(self, bindings: Mapping[str, dict]) -> list[Check]:
        return [Check("P0", "fake adapter in memory", INFO, "no network, no ERP site")]

    def count(self, event_id: str) -> int:
        return 1 if event_id in self.f.records else 0

    def reservation(self, ref: ErpRef) -> tuple[int, int]:
        s = self.f.reservations[ref.name]
        return s["docstatus"], s["qty"]

    def quotation(self, ref: ErpRef) -> dict[str, int]:
        return {line["part_id"]: int(line["qty"]) for line in self.f.quotations[ref.name]["lines"]}

    def bin_reserved(self, part_id: str, warehouse_id: str) -> int:
        return sum(s["qty"] for s in self.f.reservations.values()
                   if s["part_id"] == part_id and s["warehouse_id"] == warehouse_id
                   and s["docstatus"] == 1 and not s.get("consumed"))

    def invoice(self, ref: ErpRef) -> tuple[int, int, bool]:
        payload = next((p for e, p in self.f.payloads.items() if self.f.records.get(e) == ref), {})
        state = self.f.invoice_states.get(ref.name)
        if state is not None:
            return state["docstatus"], state["grand_total"], False
        if "amount_paise" in payload:
            return 1, -int(payload["amount_paise"]), True
        return 1, sum(int(line["amount_paise"]) for line in payload.get("lines", [])), False

    def invoice_order(self, ref: ErpRef) -> str | None:
        return "FAKE-SALES-ORDER"

    def edit_reservation_directly(self, ref: ErpRef, qty: int) -> None:
        self.f.reservations[ref.name]["qty"] = qty

    def edit_quotation_directly(self, ref: ErpRef, part_id: str, qty: int) -> None:
        for line in self.f.quotations[ref.name]["lines"]:
            if line["part_id"] == part_id:
                line["qty"] = qty

    def cleanup(self, prefix: str) -> int:
        gone = [k for k in self.f.records if _owned_event(k, prefix)]
        for k in gone:
            ref = self.f.records.pop(k)
            self.f.reservations.pop(ref.name, None)
            self.f.quotations.pop(ref.name, None)
        return len(gone)

    def leftovers(self, prefix: str) -> int:
        return sum(_owned_event(k, prefix) for k in self.f.records)

    def kept_cancelled(self, prefix: str) -> list[str]:
        return []


def fake_target() -> Target:
    fake = _LossyFake()
    lossy = _LossyFake()
    # One shared store so the lossy adapter's records are visible to the main adapter.
    lossy.records, lossy.payloads = fake.records, fake.payloads
    lossy.reservations, lossy.quotations, lossy.stock = fake.reservations, fake.quotations, fake.stock

    def make() -> tuple[ErpAdapter, Callable[[], None]]:
        def arm() -> None:
            lossy.armed = True
        return lossy, arm

    return Target("fake", "fake", fake, FakeProbe(fake), make, {})


# ----------------------------------------------------------------------------------------------
# ERPNext target


class LostReplyTransport(httpx.BaseTransport):
    """Sends the request through, then raises a timeout instead of returning the reply."""

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self.inner = inner
        self.armed = False

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        if self.armed and request.method in ("POST", "PUT"):
            self.armed = False
            response.close()
            raise httpx.ReadTimeout("reply lost after save", request=request)
        return response


META_DOCTYPES = ("Stock Reservation Entry", "Quotation", "Maintenance Visit", "Stock Entry", "Sales Invoice", "Sales Order")


class _MetaRefused(Exception):
    pass


class ErpNextProbe:
    def __init__(self, base_url: str, key: str, secret: str,
                 transport: httpx.BaseTransport | None = None,
                 warehouse_map: Mapping[str, str] | None = None) -> None:
        self._warehouse_names = dict(warehouse_map or {})
        self.c = httpx.Client(base_url=base_url, timeout=30, transport=transport, headers={
            "Authorization": f"token {key}:{secret}", "Accept": "application/json"})

    def _get(self, path: str, **params: object) -> dict:
        r = self.c.get(path, params={k: v if isinstance(v, str) else json.dumps(v) for k, v in params.items()})
        r.raise_for_status()
        return r.json()

    def _doc(self, ref: ErpRef) -> dict:
        return self._get(f"/api/resource/{quote(ref.doctype, safe='')}/{quote(ref.name, safe='')}")["data"]

    def _list(self, doctype: str, event_filter: list) -> list[dict]:
        return self._get(f"/api/resource/{quote(doctype, safe='')}", fields=["name", "docstatus"],
                         filters=[event_filter], limit_page_length=0)["data"]

    def _field_flags(self) -> tuple[dict[tuple[str, str], dict], bool | None, str]:
        """Flags of the fieldsure custom fields, and whether reserved_qty is editable after submit.

        Uses the Custom Field and Property Setter lists when this key may read them (admin keys);
        otherwise the doctype metadata (`getdoctype`), which any role with read access can use and
        which already includes custom fields and property setters.
        """
        try:
            rows = self._get("/api/resource/Custom Field", fields=["dt", "fieldname", "unique", "allow_on_submit"],
                             filters=[["fieldname", "like", "fieldsure%"]], limit_page_length=0)["data"]
        except httpx.HTTPStatusError as err:
            if err.response.status_code != 403:
                raise
            return self._flags_from_metadata()
        have = {(f["dt"], f["fieldname"]): f for f in rows}
        try:
            ps = self._get("/api/resource/Property Setter", fields=["value"], filters=[
                ["doc_type", "=", "Stock Reservation Entry"], ["field_name", "=", "reserved_qty"],
                ["property", "=", "allow_on_submit"]], limit_page_length=0)["data"]
        except httpx.HTTPStatusError as err:
            if err.response.status_code != 403:
                raise
            return have, self._flags_from_metadata()[1], "Custom Field list, reserved_qty from getdoctype"
        return have, bool(ps and str(ps[0]["value"]) == "1"), "Custom Field and Property Setter lists"

    def _flags_from_metadata(self) -> tuple[dict[tuple[str, str], dict], bool | None, str]:
        have: dict[tuple[str, str], dict] = {}
        reserved: bool | None = None
        for dt in META_DOCTYPES:
            try:
                body = self._get("/api/method/frappe.desk.form.load.getdoctype", doctype=dt, with_parent=1)
            except httpx.HTTPStatusError as err:
                raise _MetaRefused(
                    f"cannot read the field list of {dt} (HTTP {err.response.status_code} from frappe.desk.form.load.getdoctype). "
                    "The preflight key needs read access on Stock Reservation Entry, Quotation, Maintenance Visit, Stock Entry, "
                    "Sales Invoice and Sales Order (roles Stock User, Sales User, Maintenance User, Accounts User), "
                    "or an admin key for the Custom Field list.") from err
            docs = body.get("docs") or body.get("message") or []
            main = next((d for d in docs if d.get("name") == dt), None)
            if main is None:
                raise _MetaRefused(f"getdoctype for {dt} returned no field list")
            for f in main.get("fields", []):
                if str(f.get("fieldname", "")).startswith("fieldsure"):
                    have[(dt, f["fieldname"])] = {"unique": f.get("unique", 0), "allow_on_submit": f.get("allow_on_submit", 0)}
                if dt == "Stock Reservation Entry" and f.get("fieldname") == "reserved_qty":
                    reserved = bool(f.get("allow_on_submit"))
        return have, reserved, "doctype metadata (getdoctype)"

    def preflight(self, bindings: Mapping[str, dict]) -> list[Check]:
        out: list[Check] = []
        try:
            versions = self._get("/api/method/frappe.utils.change_log.get_versions")["message"]
            ver = {k: v.get("version") for k, v in versions.items() if k in ("frappe", "erpnext")}
            major = str(ver.get("erpnext", "")).split(".")[0]
            out.append(Check("P1", "ERPNext version", INFO,
                             f"{ver}. The adapter was written and unit-tested against v15 source."
                             + ("" if major == "15" else " This site is not v15: results below are for that version.")))
            try:
                have, reserved_editable, source = self._field_flags()
            except _MetaRefused as err:
                out.append(Check("P0", "preflight read", FAIL, str(err)))
                return out
            missing = [f"{dt}.{fn}" for dt in DOCTYPES[:2] for fn in ("fieldsure_event_id", "fieldsure_last_event_id")
                       if (dt, fn) not in have]
            missing += [f"{dt}.fieldsure_event_id" for dt in ("Maintenance Visit", "Sales Order", "Stock Entry", "Sales Invoice")
                        if (dt, "fieldsure_event_id") not in have]
            notes = [f"{dt}.{fn} not unique" for (dt, fn), f in have.items()
                     if fn == "fieldsure_event_id" and not f["unique"]]
            notes += [f"{dt}.fieldsure_last_event_id not allow_on_submit" for (dt, fn), f in have.items()
                      if fn == "fieldsure_last_event_id" and not f["allow_on_submit"]]
            unique_last = [f"{dt}.fieldsure_last_event_id is not unique (by design: the marker is only read from a document fetched by name)"
                           for (dt, fn), f in have.items() if fn == "fieldsure_last_event_id" and not f["unique"]]
            out.append(Check("P2", "custom fields exist with the right flags", FAIL if missing or notes else PASS,
                             f"missing {missing or 'none'}; problems {notes or 'none'}; read through {source}"))
            if unique_last:
                out.append(Check("P2b", "fieldsure_last_event_id uniqueness", INFO, "; ".join(unique_last)))
            if reserved_editable is None:
                out.append(Check("P3", "Stock Reservation Entry.reserved_qty is editable after submit", SKIP,
                                 "not checked: this key cannot read Property Setter and the doctype has no reserved_qty field "
                                 "in the metadata. This is a permission gap, not a result; an admin can read the property setter."))
            else:
                out.append(Check("P3", "Stock Reservation Entry.reserved_qty is editable after submit",
                                 PASS if reserved_editable else FAIL, f"allow_on_submit, read through {source}"))
            for key, b in bindings.items():
                wh, item = b.get("warehouse", ""), key.split(":")[1]
                bins = self._get("/api/resource/Bin", fields=["actual_qty", "reserved_qty"],
                                 filters=[["item_code", "=", item], ["warehouse", "=", wh]], limit_page_length=0)["data"]
                active = self._get("/api/resource/Stock Reservation Entry", fields=["name", "reserved_qty"], filters=[
                    ["voucher_detail_no", "=", b["voucher_detail_no"]], ["docstatus", "=", 1]], limit_page_length=0)["data"]
                held = sum(int(r["reserved_qty"]) for r in active)
                out.append(Check("P4", f"binding {key}", INFO,
                                 f"warehouse {wh}; bin {bins}; active reservations on the sales order line: "
                                 f"{[r['name'] for r in active]} holding {held}; binding says available {b.get('available_qty')}"))
        except (httpx.HTTPError, KeyError, ValueError) as err:
            out.append(Check("P0", "preflight read", FAIL, f"{type(err).__name__}: {err}"))
        return out

    def count(self, event_id: str) -> int:
        return sum(len(self._list_optional(dt, ["fieldsure_event_id", "=", event_id])) for dt in CLEANUP_ORDER)

    def _list_optional(self, doctype: str, event_filter: list) -> list[dict]:
        try:
            return self._list(doctype, event_filter)
        except httpx.HTTPStatusError:
            if doctype in OPTIONAL_DOCTYPES:
                return []
            raise

    def reservation(self, ref: ErpRef) -> tuple[int, int]:
        d = self._doc(ref)
        return int(d["docstatus"]), int(d["reserved_qty"])

    def quotation(self, ref: ErpRef) -> dict[str, int]:
        return {i["item_code"]: int(i["qty"]) for i in self._doc(ref)["items"]}

    def bin_reserved(self, part_id: str, warehouse_id: str) -> int:
        wh = self._warehouse_names.get(warehouse_id, warehouse_id)
        rows = self._get("/api/resource/Bin", fields=["reserved_stock"],
                         filters=[["item_code", "=", part_id], ["warehouse", "=", wh]], limit_page_length=0)["data"]
        return sum(int(r["reserved_stock"]) for r in rows)

    def invoice(self, ref: ErpRef) -> tuple[int, int, bool]:
        d = self._doc(ref)
        return int(d["docstatus"]), round(Decimal(str(d["grand_total"])) * 100), bool(d.get("is_return"))

    def invoice_order(self, ref: ErpRef) -> str | None:
        items = self._doc(ref).get("items") or []
        return items[0].get("sales_order") if items else None

    def _put(self, ref: ErpRef, patch: dict) -> None:
        d = self._doc(ref)
        r = self.c.put(f"/api/resource/{quote(ref.doctype, safe='')}/{quote(ref.name, safe='')}",
                       json={**patch, "modified": d["modified"]})
        r.raise_for_status()

    def edit_reservation_directly(self, ref: ErpRef, qty: int) -> None:
        self._put(ref, {"reserved_qty": qty})

    def edit_quotation_directly(self, ref: ErpRef, part_id: str, qty: int) -> None:
        items = self._doc(ref)["items"]
        for i in items:
            if i["item_code"] == part_id:
                i["qty"] = qty
        self._put(ref, {"items": items})

    def _owned(self, prefix: str) -> list[tuple[str, dict]]:
        """Every record of this run, dependants first (see CLEANUP_ORDER); credit notes before invoices."""
        found = []
        for dt in CLEANUP_ORDER:
            fields = ["name", "docstatus"] + (["is_return"] if dt == "Sales Invoice" else [])
            rows: dict[str, dict] = {}
            for pattern in (f"{prefix}%", f"WORKORDER:{prefix}%"):
                try:
                    listed = self._get(f"/api/resource/{quote(dt, safe='')}", fields=fields,
                                       filters=[["fieldsure_event_id", "like", pattern]],
                                       limit_page_length=0)["data"]
                except httpx.HTTPStatusError:
                    if dt in OPTIONAL_DOCTYPES:
                        continue
                    raise
                for row in listed:
                    rows[row["name"]] = row
            ordered = sorted(rows.values(), key=lambda r: not r.get("is_return"))
            found += [(dt, row) for row in ordered]
        return found

    @staticmethod
    def _kept(dt: str, row: dict, billed: bool) -> bool:
        """A cancelled record cleanup leaves behind: ERPNext refuses to delete it."""
        return row["docstatus"] == 2 and (dt in CANCEL_ONLY or (dt == "Sales Order" and billed))

    def cleanup(self, prefix: str) -> int:
        n = 0
        owned = self._owned(prefix)
        billed = any(dt == "Sales Invoice" for dt, _ in owned)
        for dt, row in owned:
            path = f"/api/resource/{quote(dt, safe='')}/{quote(row['name'], safe='')}"
            if row["docstatus"] == 1:
                self.c.post("/api/method/frappe.client.cancel",
                            json={"doctype": dt, "name": row["name"]}).raise_for_status()
            elif self._kept(dt, row, billed):
                continue
            if dt in CANCEL_ONLY:
                n += 1
                continue
            response = self.c.delete(path)
            if dt == "Sales Order" and billed and response.status_code == 417:
                n += 1
                continue
            response.raise_for_status()
            n += 1
        return n

    def leftovers(self, prefix: str) -> int:
        owned = self._owned(prefix)
        billed = any(dt == "Sales Invoice" for dt, _ in owned)
        return sum(1 for dt, row in owned if not self._kept(dt, row, billed))

    def kept_cancelled(self, prefix: str) -> list[str]:
        owned = self._owned(prefix)
        billed = any(dt == "Sales Invoice" for dt, _ in owned)
        return [f"{dt} {row['name']}" for dt, row in owned if self._kept(dt, row, billed)]


def erpnext_target(label: str, env: Mapping[str, str],
                   transport: httpx.BaseTransport | None = None) -> Target:
    missing = [n for n in ("ERP_BASE_URL", "ERP_API_KEY", "ERP_API_SECRET") if not env.get(n)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")
    bindings = json.loads(env.get("ERP_RESERVATION_BINDINGS_JSON", "{}"))
    wh_map = json.loads(env.get("ERP_WAREHOUSE_MAP_JSON", "{}"))
    base, key, secret = env["ERP_BASE_URL"], env["ERP_API_KEY"], env["ERP_API_SECRET"]

    def adapter(wrap: Callable[[httpx.BaseTransport], httpx.BaseTransport] | None = None) -> ErpNextAdapter:
        inner = transport or httpx.HTTPTransport()
        return ErpNextAdapter(base, key, secret, transport=wrap(inner) if wrap else transport,
                              reservation_bindings=bindings, warehouse_map=wh_map,
                              accounts=ErpAccounts.from_env(env))

    def lossy() -> tuple[ErpAdapter, Callable[[], None]]:
        holder: list[LostReplyTransport] = []

        def wrap(inner: httpx.BaseTransport) -> httpx.BaseTransport:
            holder.append(LostReplyTransport(inner))
            return holder[0]

        def arm() -> None:
            holder[0].armed = True
        return adapter(wrap), arm

    work_order = next(iter(bindings)).split(":")[0] if bindings else "WO-4412"
    probe = ErpNextProbe(base, key, secret, transport, warehouse_map=wh_map)
    return Target(label, "erpnext", adapter(), probe, lossy, bindings, work_order)


ID_KINDS = (("Part", "Item"), ("Client", "Customer"), ("Serial", "Serial No"),
            ("Warehouse", "Warehouse"), ("Company", "Company"))


def fieldsure_ids(env: Mapping[str, str]) -> dict[str, set[str]]:
    """The ids FieldSure expects to find in the ERP, as the ERP names them (read from the seed)."""
    from services.core.db import seed
    wh_map = json.loads(env.get("ERP_WAREHOUSE_MAP_JSON", "{}"))
    return {
        "Part": {str(p["id"]) for p in seed.PARTS},
        "Client": {str(e["client_id"]) for e in seed.EQUIPMENT} | {str(w["client_id"]) for w in seed.WORK_ORDERS},
        "Serial": {str(e["serial_no"]) for e in seed.EQUIPMENT},
        "Warehouse": {wh_map.get(str(w["id"]), str(w["id"])) for w in seed.WAREHOUSES if w["kind"] != "procurement"},
        "Company": {env["ERP_COMPANY"]} if env.get("ERP_COMPANY") else set(),
    }


def id_preflight(fetch: Callable[[str], list[str]], expected: Mapping[str, set[str]]) -> list[tuple[str, str, str]]:
    """Read-only. Returns (kind, id, MISSING|EXTRA) rows: MISSING in the ERP, or in the ERP only."""
    rows: list[tuple[str, str, str]] = []
    for kind, doctype in ID_KINDS:
        have = set(fetch(doctype))
        rows += [(kind, i, "MISSING") for i in sorted(expected[kind] - have)]
        if kind != "Company":
            rows += [(kind, i, "EXTRA") for i in sorted(have - expected[kind])]
    return rows


def render_ids(rows: list[tuple[str, str, str]]) -> str:
    if not rows:
        return "All FieldSure ids exist in the ERP; no extra ids."
    lines = [f"{'KIND':<10}{'ID':<28}RESULT"] + [f"{k:<10}{i:<28}{r}" for k, i, r in rows]
    return "\n".join(lines)


def ids_main(argv: list[str], env: Mapping[str, str], transport: httpx.BaseTransport | None = None) -> int:
    ap = argparse.ArgumentParser(prog="erp.live_gate ids", description="Read-only: compare FieldSure ids with the ERP lists.")
    ap.add_argument("--label", required=True, help="names the site in the report")
    args = ap.parse_args(argv)
    missing = [n for n in ("ERP_BASE_URL", "ERP_API_KEY", "ERP_API_SECRET") if not env.get(n)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")
    probe = ErpNextProbe(env["ERP_BASE_URL"], env["ERP_API_KEY"], env["ERP_API_SECRET"], transport)

    def fetch(doctype: str) -> list[str]:
        data = probe._get(f"/api/resource/{quote(doctype, safe='')}", fields=["name"], limit_page_length=0)["data"]
        return [str(row["name"]) for row in data]

    rows = id_preflight(fetch, fieldsure_ids(env))
    print(f"ID preflight for {args.label} ({urlparse(env['ERP_BASE_URL']).netloc}), read-only")
    print(render_ids(rows))
    return 1 if any(r == "MISSING" for _, _, r in rows) else 0


BILLING_ENV = ("ERP_COMPANY", "ERP_COST_CENTER", "ERP_INCOME_ACCOUNT", "ERP_DEBIT_TO")


def is_local_host(host: str) -> bool:
    return host in LOCAL_HOSTS or host.endswith(".localhost")


def check_write_allowed(*, host: str, label: str, approved: bool, env: Mapping[str, str],
                        groups: tuple[str, ...]) -> None:
    """Refuse a write run unless every guard holds. Raises SystemExit with the reason."""
    if not is_local_host(host):
        if not approved:
            raise SystemExit(f"--write on a non-local site ({host}) also needs --i-have-owner-approval")
        site = host.split(".")[0]
        if site not in label and host not in label:
            raise SystemExit(f"--label must name the site: it has to contain '{site}' (got '{label}')")
    if "invoice-review" in groups and not env.get("ERP_GST_ACCOUNT"):
        raise SystemExit("the invoice-review checks need ERP_GST_ACCOUNT in the environment")
    if "completion" in groups or "invoice-review" in groups or "labour-invoice" in groups:
        missing = [n for n in BILLING_ENV if not env.get(n)]
        if missing:
            raise SystemExit(f"the completion checks need {', '.join(missing)} in the environment")


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "ids":
        return ids_main(argv[1:], os.environ if env is None else env)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", choices=("fake", "erpnext"), default="fake")
    ap.add_argument("--label", default="", help="names the site in the report, for example local-v15 or live-cloud")
    ap.add_argument("--write", action="store_true", help="create records on an ERPNext target (owner go-ahead needed)")
    ap.add_argument("--only", choices=GROUPS + OPT_IN_GROUPS, help="run one check group only (default: all groups)")
    ap.add_argument("--i-have-owner-approval", action="store_true", dest="approved",
                    help="required with --write on any site that is not localhost")
    ap.add_argument("--json", dest="json_path", help="also write the result as JSON to this path")
    args = ap.parse_args(argv)
    env = os.environ if env is None else env
    run_id = uuid.uuid4().hex[:8]
    groups = (args.only,) if args.only else GROUPS
    if args.target == "erpnext":
        if not args.label:
            raise SystemExit("--label is required with --target erpnext (say which site this is)")
        target = erpnext_target(args.label, env)
        host = urlparse(env["ERP_BASE_URL"]).netloc
        if args.write:
            check_write_allowed(host=urlparse(env["ERP_BASE_URL"]).hostname or "", label=args.label,
                                approved=args.approved, env=env, groups=groups)
        label = f"{args.label} ({host}){' WRITE' if args.write else ' dry-run'}"
    else:
        target, label = fake_target(), "fake (in memory)"
    checks = run(target, write=args.write, run_id=run_id, groups=groups)
    print(render(checks, label, run_id))
    if args.json_path:
        with open(args.json_path, "w") as fh:
            json.dump({"target": label, "run": run_id, "checks": [c.__dict__ for c in checks]}, fh, indent=2)
    return 1 if any(c.status == FAIL for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
