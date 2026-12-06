"""Seed the LOCAL ERPNext (infra/erpnext) with the FieldSure demo setup. Synthetic data only.

    python infra/erpnext/seed.py --env-out /path/to/erp-local.env

Run after `docker compose -f infra/erpnext/docker-compose.yml up -d` has finished and the setup
wizard has been completed once (company CoolServ, abbreviation CS, India, INR). It refuses any site
that is not on localhost. It writes the ERP_* environment lines (including the new API key and
secret) to --env-out and never prints them. Keep that file outside git.

It creates: custom fields (unique fieldsure_event_id, allow_on_submit, deliberately NOT unique, fieldsure_last_event_id), the
reserved_qty allow_on_submit property setter, stock reservation switched on, warehouses V-17 and
DEPOT-MADHAPUR, items RF-410A (Gram), PT-01 and EV-01 (Nos), customer CL-01, serial VRF-02, opening
stock, and one submitted Sales Order with reserve_stock off (FieldSure owns the reservations).
"""
from __future__ import annotations

import argparse
import json
import sys
from urllib.parse import urlparse

import httpx

COMPANY, ABBR = "CoolServ", "CS"
# Sales Order is needed by the adapter's Sales Order per work order. On the live site this field is
# added by the owner in step 2 of docs/erp-real-integration-plan.md; this script only seeds the local site.
EVENT_DOCTYPES = ["Stock Reservation Entry", "Quotation", "Maintenance Visit", "Stock Entry", "Sales Invoice",
                  "Sales Order"]
LAST_DOCTYPES = ["Stock Reservation Entry", "Quotation"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--admin-password", default="admin")
    ap.add_argument("--env-out", required=True)
    args = ap.parse_args()
    if urlparse(args.url).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("seed.py only seeds a local site")
    c = httpx.Client(base_url=args.url, timeout=60)

    def call(method: str, path: str, **kw) -> dict:
        r = c.request(method, path, **kw)
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json()

    def ensure(doctype: str, name: str, body: dict) -> None:
        r = c.get(f"/api/resource/{doctype}/{name}")
        if r.status_code == 200:
            return
        call("POST", f"/api/resource/{doctype}", json={"doctype": doctype, **body})

    call("POST", "/api/method/login", json={"usr": "Administrator", "pwd": args.admin_password})
    for dt in EVENT_DOCTYPES:
        ensure("Custom Field", f"{dt}-fieldsure_event_id", {
            "dt": dt, "fieldname": "fieldsure_event_id", "label": "FieldSure event id",
            "fieldtype": "Data", "unique": 1, "read_only": 1})
    for dt in LAST_DOCTYPES:
        ensure("Custom Field", f"{dt}-fieldsure_last_event_id", {
            "dt": dt, "fieldname": "fieldsure_last_event_id", "label": "FieldSure last event id",
            "fieldtype": "Data", "allow_on_submit": 1, "read_only": 1})
    ensure("Property Setter", "Stock Reservation Entry-reserved_qty-allow_on_submit", {
        "doctype_or_field": "DocField", "doc_type": "Stock Reservation Entry",
        "field_name": "reserved_qty", "property": "allow_on_submit", "property_type": "Check", "value": "1"})
    call("PUT", "/api/resource/Stock Settings/Stock Settings", json={"enable_stock_reservation": 1})

    wh = {"V-17": f"V-17 - {ABBR}", "DEPOT-MADHAPUR": f"DEPOT-MADHAPUR - {ABBR}"}
    for short, full in wh.items():
        ensure("Warehouse", full, {"warehouse_name": short, "company": COMPANY})
    for code, uom, serial in (("RF-410A", "Gram", 0), ("PT-01", "Nos", 0), ("EV-01", "Nos", 1)):
        ensure("Item", code, {"item_code": code, "item_name": code, "item_group": "All Item Groups",
                              "stock_uom": uom, "is_stock_item": 1, "has_serial_no": serial,
                              "valuation_rate": 1})
    ensure("Customer", "CL-01", {"customer_name": "CL-01", "customer_type": "Company",
                                 "customer_group": "Commercial", "territory": "India"})
    ensure("Serial No", "VRF-02", {"serial_no": "VRF-02", "item_code": "EV-01", "company": COMPANY})

    stock = call("GET", "/api/resource/Bin", params={
        "fields": json.dumps(["item_code", "actual_qty"]),
        "filters": json.dumps([["item_code", "in", ["RF-410A", "PT-01"]]])})["data"]
    if not stock:
        call("POST", "/api/resource/Stock Entry", json={
            "stock_entry_type": "Material Receipt", "company": COMPANY, "docstatus": 1,
            "items": [{"item_code": "RF-410A", "t_warehouse": wh["V-17"], "qty": 5000, "basic_rate": 1},
                      {"item_code": "PT-01", "t_warehouse": wh["DEPOT-MADHAPUR"], "qty": 1, "basic_rate": 1000}]})

    existing = call("GET", "/api/resource/Sales Order", params={
        "filters": json.dumps([["customer", "=", "CL-01"], ["docstatus", "=", 1]]), "limit_page_length": "1"})["data"]
    if existing:
        so = call("GET", f"/api/resource/Sales Order/{existing[0]['name']}")["data"]
    else:
        so = call("POST", "/api/resource/Sales Order", json={
            "customer": "CL-01", "company": COMPANY, "transaction_date": "2026-12-04",
            "delivery_date": "2026-12-31", "reserve_stock": 0, "docstatus": 1,
            "items": [{"item_code": "RF-410A", "qty": 5000, "uom": "Gram", "rate": 3.2,
                       "warehouse": wh["V-17"], "delivery_date": "2026-12-31"},
                      {"item_code": "PT-01", "qty": 1, "uom": "Nos", "rate": 1200,
                       "warehouse": wh["DEPOT-MADHAPUR"], "delivery_date": "2026-12-31"}]})["data"]
    rows = {i["item_code"]: i["name"] for i in so["items"]}
    bindings = {
        "WO-4412:RF-410A:V-17": {"voucher_no": so["name"], "voucher_detail_no": rows["RF-410A"],
                                 "company": COMPANY, "warehouse": wh["V-17"], "stock_uom": "Gram",
                                 "available_qty": 5000, "voucher_qty": 5000},
        "WO-4412:PT-01:DEPOT-MADHAPUR": {"voucher_no": so["name"], "voucher_detail_no": rows["PT-01"],
                                         "company": COMPANY, "warehouse": wh["DEPOT-MADHAPUR"],
                                         "stock_uom": "Nos", "available_qty": 1, "voucher_qty": 1}}

    secret = call("POST", "/api/method/frappe.core.doctype.user.user.generate_keys",
                  params={"user": "Administrator"})["message"]["api_secret"]
    key = call("GET", "/api/resource/User/Administrator")["data"]["api_key"]
    with open(args.env_out, "w") as fh:
        fh.write(f"ERP_MODE=erpnext\nERP_BASE_URL={args.url}\nERP_API_KEY={key}\nERP_API_SECRET={secret}\n")
        fh.write(f"ERP_WAREHOUSE_MAP_JSON='{json.dumps(wh)}'\n")
        fh.write(f"ERP_RESERVATION_BINDINGS_JSON='{json.dumps(bindings)}'\n")
    print(f"seeded site; sales order {so['name']}; env written to {args.env_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
