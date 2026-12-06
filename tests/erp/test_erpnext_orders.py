"""Sales Order per work order, stock issue links, invoice and credit note. No network."""
import json
from urllib.parse import unquote

import httpx
import pytest

from services.worker.erp.base import ErpRef, ErpRejected, ErpUnavailable
from services.worker.erp.erpnext import ErpAccounts, ErpNextAdapter

ACCOUNTS = ErpAccounts(company="CoolServ", cost_center="CoolServ - CS",
                       income_account="Sales - CS", debit_to="Debtors - CS")
WH = {"V-17": "V-17 - CS", "DEPOT-MADHAPUR": "DEPOT-MADHAPUR - CS"}
BINS = [{"item_code": "RF-410A", "warehouse": "V-17 - CS", "actual_qty": 5000.0,
         "reserved_qty": 5000.0, "reserved_stock": 500.0},
        {"item_code": "PT-01", "warehouse": "DEPOT-MADHAPUR - CS", "actual_qty": 1.0,
         "reserved_qty": 1.0, "reserved_stock": 0.0}]


class Frappe(httpx.BaseTransport):
    """Tiny in-memory Frappe: filters on equality, creates documents, records writes."""

    def __init__(self):
        self.docs: dict[str, dict[str, dict]] = {}
        self.writes: list[tuple[str, str, dict]] = []
        self.lose_reply = False

    def handle_request(self, request):
        path = unquote(request.url.path)
        if request.method == "GET":
            parts = path.removeprefix("/api/resource/").split("/")
            if parts[0] == "Bin":
                return _ok(BINS)
            store = self.docs.get(parts[0], {})
            if len(parts) > 1:
                return _ok(store[parts[1]]) if parts[1] in store else httpx.Response(404)
            rows = list(store.values())
            for field, op, value in json.loads(request.url.params.get("filters", "[]")):
                rows = [r for r in rows if op == "=" and r.get(field) == value]
            return _ok(rows)
        body = json.loads(request.content)
        self.writes.append((request.method, path, body))
        if request.method == "POST" and path.startswith("/api/resource/"):
            doctype = path.removeprefix("/api/resource/")
            store = self.docs.setdefault(doctype, {})
            name = f"{doctype[:3]}-{len(store) + 1}"
            doc = {**body, "name": name, "docstatus": body.get("docstatus", 0)}
            for i, item in enumerate(doc.get("items", []), 1):
                item.setdefault("name", f"{name}-row{i}")
                item.setdefault("stock_uom", "Gram" if item["item_code"] == "RF-410A" else "Nos")
            store[name] = doc
            if self.lose_reply:
                self.lose_reply = False
                raise httpx.ReadTimeout("lost", request=request)
            return _ok(doc)
        if request.method == "PUT":
            doctype, name = path.removeprefix("/api/resource/").split("/", 1)
            self.docs[doctype][name].update({k: v for k, v in body.items() if k != "modified"})
        return _ok({})


def _ok(data):
    return httpx.Response(200, json={"data": data})


def make(frappe, accounts=ACCOUNTS, bindings=None):
    return ErpNextAdapter("https://erp.test", "k", "s", transport=frappe, sleep=lambda _: None,
                          reservation_bindings=bindings, warehouse_map=WH, accounts=accounts)


GAS = {"part_id": "RF-410A", "warehouse_id": "V-17", "qty": 1000, "rate_paise": 320,
       "event_id": "E1:reservation:1"}
SENSOR = {"part_id": "PT-01", "warehouse_id": "DEPOT-MADHAPUR", "qty": 1, "rate_paise": 120000,
          "event_id": "E1:reservation:2"}
SO_EVENT = "WORKORDER:WO-1:sales_order"


def test_first_authorise_creates_one_submitted_sales_order_with_a_line_per_part():
    f = Frappe()
    ref = make(f).ensure_sales_order("WO-1", "CL-01", [GAS, SENSOR], "2026-12-06")
    assert ref == ErpRef("Sales Order", "Sal-1")
    (_, path, body), = f.writes
    assert path == "/api/resource/Sales Order"
    assert body["customer"] == "CL-01" and body["company"] == "CoolServ"
    assert body["reserve_stock"] == 0 and body["docstatus"] == 1
    assert body["fieldsure_event_id"] == SO_EVENT
    assert [(i["item_code"], i["warehouse"], i["qty"], i["rate"]) for i in body["items"]] == [
        ("RF-410A", "V-17 - CS", 1000, "3.20"), ("PT-01", "DEPOT-MADHAPUR - CS", 1, "1200.00")]


def test_retry_after_a_lost_reply_creates_nothing_new():
    f = Frappe()
    f.lose_reply = True
    adapter = make(f)
    with pytest.raises(ErpUnavailable):
        adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    ref = adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    assert ref.name == "Sal-1" and len(f.docs["Sales Order"]) == 1


def test_a_retry_of_the_same_authorise_leaves_the_order_alone():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    f.writes.clear()
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    assert f.writes == []


def test_a_new_part_or_bigger_quantity_amends_the_existing_order():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    f.docs["Stock Reservation Entry"] = {"r": {
        "voucher_type": "Sales Order", "voucher_no": "Sal-1", "voucher_detail_no": "Sal-1-row1",
        "docstatus": 1, "reserved_qty": 1000, "fieldsure_event_id": "E1:reservation:1"}}
    f.writes.clear()
    later = {**GAS, "qty": 200, "event_id": "E2:reservation:1"}
    adapter.ensure_sales_order("WO-1", "CL-01", [later, SENSOR], "2026-12-07")
    (_, path, body), = f.writes
    assert path.endswith("update_child_qty_rate")
    items = json.loads(body["trans_items"])
    assert {"docname": "Sal-1-row1", "item_code": "RF-410A", "qty": 1200, "rate": "3.20"} in items
    assert any(i["item_code"] == "PT-01" and "docname" not in i for i in items)


def test_order_for_another_customer_is_refused():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    with pytest.raises(ErpRejected, match="identity"):
        adapter.ensure_sales_order("WO-1", "CL-02", [GAS], "2026-12-06")


def test_no_company_configured_refuses_before_any_request():
    f = Frappe()
    with pytest.raises(ErpRejected, match="ERP_COMPANY"):
        make(f, ErpAccounts()).ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    assert f.writes == [] and f.docs == {}


def test_static_binding_wins_and_no_order_is_made():
    f = Frappe()
    binding = {"WO-1:RF-410A:V-17": {"voucher_no": "SO-9", "voucher_detail_no": "row9",
               "company": "CoolServ", "stock_uom": "Gram", "available_qty": 5000,
               "voucher_qty": 5000}}
    adapter = make(f, bindings=binding)
    assert adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06") is None
    ref = adapter.reserve("E1:reservation:1", "WO-1", "RF-410A", "V-17", 1000)
    assert ref.doctype == "Stock Reservation Entry"
    assert "Sales Order" not in f.docs
    assert f.writes[0][2]["voucher_no"] == "SO-9"


def test_reserve_uses_the_work_orders_sales_order_line():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    adapter.reserve("E1:reservation:1", "WO-1", "RF-410A", "V-17", 1000)
    body = f.writes[-1][2]
    assert (body["voucher_no"], body["voucher_detail_no"], body["warehouse"]) == (
        "Sal-1", "Sal-1-row1", "V-17 - CS")
    assert body["reserved_qty"] == 1000 and body["docstatus"] == 1


def test_reserve_refuses_without_an_order_and_when_stock_is_short():
    f = Frappe()
    adapter = make(f)
    with pytest.raises(ErpRejected, match="no ERP Sales Order"):
        adapter.reserve("E1", "WO-1", "RF-410A", "V-17", 1)
    adapter.ensure_sales_order("WO-1", "CL-01", [{**GAS, "qty": 4600}], "2026-12-06")
    with pytest.raises(ErpRejected, match="binding missing or invalid"):
        adapter.reserve("E1", "WO-1", "RF-410A", "V-17", 4600)  # only 4500 available


def reserved(f, name="SRE-1", qty=1000, event="E1:reservation:1", line="Sal-1-row1", so="Sal-1"):
    f.docs.setdefault("Stock Reservation Entry", {})[name] = {
        "name": name, "voucher_type": "Sales Order", "voucher_no": so, "voucher_detail_no": line,
        "docstatus": 1, "reserved_qty": qty, "fieldsure_event_id": event, "item_code": "RF-410A",
        "warehouse": "V-17 - CS", "reservation_based_on": "Qty"}


def issue_setup():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    reserved(f)
    f.writes.clear()
    return f, adapter


def test_issue_stock_reduces_the_reservation_first_then_issues_with_the_order_link():
    f, adapter = issue_setup()
    adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 300}])
    (m1, p1, put), (m2, p2, entry) = f.writes
    assert m1 == "PUT" and p1.endswith("SRE-1")
    assert put["reserved_qty"] == 700 and put["fieldsure_last_event_id"] == "E1:issue:release:1"
    assert p2 == "/api/resource/Stock Entry"
    item = entry["items"][0]
    assert (item["sales_order"], item["sales_order_item"]) == ("Sal-1", "Sal-1-row1")


def test_issue_of_the_whole_reservation_cancels_it():
    f, adapter = issue_setup()
    adapter.issue_stock("E1:issue", "WO-1", [GAS])
    assert f.docs["Stock Reservation Entry"]["SRE-1"]["docstatus"] == 2


def test_a_retry_after_a_refused_issue_does_not_release_twice():
    f, adapter = issue_setup()
    real = f.handle_request

    def refuse_entry(request):
        if request.method == "POST" and "Stock Entry" in unquote(request.url.path):
            return httpx.Response(417, json={})
        return real(request)

    f.handle_request = refuse_entry
    with pytest.raises(ErpRejected):
        adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 300}])
    f.handle_request = real
    f.writes.clear()
    adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 300}])
    assert [m for m, _, _ in f.writes] == ["POST"]  # no second release
    assert f.docs["Stock Reservation Entry"]["SRE-1"]["reserved_qty"] == 700


def test_a_retry_after_the_issue_was_saved_changes_nothing():
    f, adapter = issue_setup()
    first = adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 300}])
    f.writes.clear()
    assert adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 300}]) == first
    assert f.writes == []


def test_issue_is_refused_when_the_reservation_is_missing_short_or_ambiguous():
    f, adapter = issue_setup()
    with pytest.raises(ErpRejected, match="does not cover"):
        adapter.issue_stock("E1:issue", "WO-1", [{**GAS, "qty": 1001}])
    reserved(f, "SRE-2", 50, "E9")
    with pytest.raises(ErpRejected, match="expected one active"):
        adapter.issue_stock("E2:issue", "WO-1", [GAS])
    f.docs["Stock Reservation Entry"].clear()
    with pytest.raises(ErpRejected, match="expected one active"):
        adapter.issue_stock("E3:issue", "WO-1", [GAS])
    assert "Stock Entry" not in f.docs


def test_issue_with_a_static_binding_link_reduces_that_lines_reservation():
    g = Frappe()
    reserved(g, line="row9", so="SO-9")
    static = make(g, bindings={"WO-2:PT-01:DEPOT-MADHAPUR": {
        "voucher_no": "SO-9", "voucher_detail_no": "row9"}})
    g.docs["Stock Reservation Entry"]["SRE-1"]["item_code"] = "PT-01"
    g.docs["Stock Reservation Entry"]["SRE-1"]["warehouse"] = "DEPOT-MADHAPUR - CS"
    g.docs["Stock Reservation Entry"]["SRE-1"]["reserved_qty"] = 1
    static.issue_stock("E2:issue", "WO-2", [SENSOR])
    item = g.writes[-1][2]["items"][0]
    assert (item["sales_order"], item["sales_order_item"]) == ("SO-9", "row9")
    assert g.docs["Stock Reservation Entry"]["SRE-1"]["docstatus"] == 2


def test_issue_stock_without_any_known_order_sends_no_link():
    f = Frappe()
    make(f).issue_stock("E1:issue", "WO-1", [GAS])
    assert "sales_order" not in f.writes[-1][2]["items"][0]


def test_find_by_event_id_sees_sales_orders():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [GAS], "2026-12-06")
    assert adapter.find_by_event_id(SO_EVENT) == ErpRef("Sales Order", "Sal-1")
    assert adapter.find_by_event_id("nothing") is None


LINE = {"part_id": "PT-01", "qty": 1, "rate_paise": 120000, "amount_paise": 120000,
        "client_id": "CL-01"}


def test_invoice_sends_company_cost_center_and_accounts():
    f = Frappe()
    make(f).create_invoice("E1:invoice", "WO-1", [LINE])
    body = f.writes[-1][2]
    assert body["company"] == "CoolServ" and body["debit_to"] == "Debtors - CS"
    assert body["items"][0]["cost_center"] == "CoolServ - CS"
    assert body["items"][0]["income_account"] == "Sales - CS"


def test_invoice_without_company_or_cost_center_is_refused_without_a_request():
    f = Frappe()
    for accounts in (ErpAccounts(), ErpAccounts(company="CoolServ")):
        with pytest.raises(ErpRejected, match="ERP_COMPANY|ERP_COST_CENTER"):
            make(f, accounts).create_invoice("E1:invoice", "WO-1", [LINE])
    assert f.writes == []


GAS_INVOICE = {"part_id": "RF-410A", "warehouse_id": "V-17", "qty": 300, "rate_paise": 320,
               "amount_paise": 96000, "client_id": "CL-01"}


def test_invoice_line_is_linked_to_its_sales_order_line():
    f, adapter = issue_setup()
    adapter.create_invoice("E1:invoice", "WO-1", [GAS_INVOICE])
    item = f.writes[-1][2]["items"][0]
    assert item["sales_order"] == "Sal-1" and item["so_detail"]


def test_invoice_line_above_the_order_quantity_is_billed_unlinked():
    f, adapter = issue_setup()
    adapter.create_invoice("E1:invoice", "WO-1", [{**GAS_INVOICE, "qty": 1001}])
    item = f.writes[-1][2]["items"][0]
    assert "sales_order" not in item and "so_detail" not in item


def test_invoice_without_a_known_order_or_warehouse_is_unlinked():
    f = Frappe()
    adapter = make(f)
    adapter.create_invoice("E1:invoice", "WO-1", [GAS_INVOICE])
    adapter.create_invoice("E2:invoice", "WO-1", [LINE])
    assert all("sales_order" not in w[2]["items"][0] for w in f.writes)


def test_invoice_uses_a_static_binding_when_one_exists():
    f = Frappe()
    adapter = make(f, bindings={"WO-2:RF-410A:V-17": {
        "voucher_no": "SO-9", "voucher_detail_no": "row9", "voucher_qty": 1000}})
    adapter.create_invoice("E1:invoice", "WO-2", [GAS_INVOICE])
    item = f.writes[-1][2]["items"][0]
    assert (item["sales_order"], item["so_detail"]) == ("SO-9", "row9")


def invoice_in(f, total="1200.0"):
    f.docs.setdefault("Sales Invoice", {})["SIN-1"] = {
        "name": "SIN-1", "docstatus": 1, "is_return": 0, "customer": "CL-01",
        "grand_total": total, "items": [{"item_code": "PT-01", "qty": 1}]}


def test_credit_note_is_a_return_with_a_negative_line_and_no_hand_set_total():
    f = Frappe()
    invoice_in(f)
    make(f).create_credit_note("E1:cn", ErpRef("Sales Invoice", "SIN-1"), 50050, "worn part")
    body = f.writes[-1][2]
    assert body["is_return"] == 1 and body["return_against"] == "SIN-1"
    assert body["items"][0]["qty"] == -1 and body["items"][0]["rate"] == "500.50"
    assert body["items"][0]["cost_center"] == "CoolServ - CS"
    assert "grand_total" not in body and body["customer"] == "CL-01"


def test_credit_note_above_the_invoice_total_or_on_a_return_is_refused():
    f = Frappe()
    invoice_in(f)
    adapter = make(f)
    ref = ErpRef("Sales Invoice", "SIN-1")
    with pytest.raises(ErpRejected, match="above what is left"):
        adapter.create_credit_note("E1:cn", ref, 120001, "x")
    f.docs["Sales Invoice"]["SIN-1"]["is_return"] = 1
    with pytest.raises(ErpRejected, match="non-return"):
        adapter.create_credit_note("E2:cn", ref, 100, "x")
    assert f.writes == []


def earlier_return(f, total, docstatus=1, name="SIN-R1"):
    f.docs["Sales Invoice"][name] = {"name": name, "docstatus": docstatus, "is_return": 1,
                                     "return_against": "SIN-1", "grand_total": total}


def test_second_credit_note_within_the_remainder_is_accepted_and_above_it_refused():
    f = Frappe()
    invoice_in(f, "1200.0")
    earlier_return(f, "-540.00")  # 660.00 left
    adapter = make(f)
    ref = ErpRef("Sales Invoice", "SIN-1")
    with pytest.raises(ErpRejected, match="above what is left"):
        adapter.create_credit_note("E1:cn", ref, 66100, "x")
    assert f.writes == []
    assert adapter.create_credit_note("E2:cn", ref, 66000, "x").doctype == "Sales Invoice"


def test_a_cancelled_earlier_return_does_not_count():
    f = Frappe()
    invoice_in(f, "1200.0")
    earlier_return(f, "-540.00", docstatus=2)
    make(f).create_credit_note("E1:cn", ErpRef("Sales Invoice", "SIN-1"), 120000, "x")
    assert f.writes[-1][2]["items"][0]["rate"] == "1200.00"


def test_a_retry_of_a_credit_note_returns_the_same_record_even_when_nothing_is_left():
    f = Frappe()
    invoice_in(f, "1200.0")
    adapter = make(f)
    ref = ErpRef("Sales Invoice", "SIN-1")
    first = adapter.create_credit_note("E1:cn", ref, 120000, "x")
    f.docs["Sales Invoice"][first.name]["docstatus"] = 1
    f.docs["Sales Invoice"][first.name]["grand_total"] = "-1200.00"
    f.writes.clear()
    assert adapter.create_credit_note("E1:cn", ref, 120000, "x") == first
    assert f.writes == []


def test_a_bin_row_without_reserved_stock_is_rejected_not_read_as_zero():
    row = {"item_code": "PT-01", "warehouse": "V-17", "actual_qty": 1.0, "reserved_qty": 1.0}
    adapter = ErpNextAdapter("https://erp.test", "k", "s", sleep=lambda _: None,
                             transport=httpx.MockTransport(lambda r: _ok([row])))
    with pytest.raises(ErpRejected, match="missing a field"):
        adapter.get_stock(["PT-01"])
