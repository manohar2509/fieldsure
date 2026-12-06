"""S1c: the depot reservation moves to the van with the part. No network."""
from urllib.parse import unquote

import httpx
import pytest

from services.worker.erp.base import ErpRef, ErpRejected
from tests.erp import test_erpnext_orders as orders
from tests.erp.test_erpnext_orders import SENSOR, Frappe, make

LINE = {"line_no": 2, "part_id": "PT-01", "qty": 1, "from_warehouse_id": "DEPOT-MADHAPUR",
        "to_warehouse_id": "V-17", "reservation_event_id": "E1:reservation:2"}


@pytest.fixture(autouse=True)
def van_bin(monkeypatch):
    monkeypatch.setattr(orders, "BINS", [*orders.BINS, {
        "item_code": "PT-01", "warehouse": "V-17 - CS", "actual_qty": 1.0,
        "reserved_qty": 0.0, "reserved_stock": 0.0}])


def setup():
    f = Frappe()
    adapter = make(f)
    adapter.ensure_sales_order("WO-1", "CL-01", [SENSOR], "2026-12-06")
    depot = adapter.reserve("E1:reservation:2", "WO-1", "PT-01", "DEPOT-MADHAPUR", 1)
    f.writes.clear()
    return f, adapter, {**LINE, "reservation": vars(depot)}


def test_transfer_releases_the_depot_reservation_moves_stock_and_reserves_on_the_van():
    f, adapter, line = setup()
    ref = adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    assert ref.doctype == "Stock Entry"
    depot, = [d for d in f.docs["Stock Reservation Entry"].values()
              if d["fieldsure_event_id"] == "E1:reservation:2"]
    assert depot["docstatus"] == 2
    entry = f.docs["Stock Entry"][ref.name]
    assert entry["stock_entry_type"] == "Material Transfer"
    assert entry["fieldsure_event_id"] == "E1:pickup:transfer"
    assert entry["items"][0]["s_warehouse"] == "DEPOT-MADHAPUR - CS"
    assert entry["items"][0]["t_warehouse"] == "V-17 - CS"
    van, = [d for d in f.docs["Stock Reservation Entry"].values()
            if d["fieldsure_event_id"] == "E1:pickup:reservation:2"]
    assert (van["warehouse"], van["reserved_qty"], van["docstatus"]) == ("V-17 - CS", 1, 1)
    assert (van["voucher_no"], van["voucher_detail_no"]) == ("Sal-1", "Sal-1-row1")
    order = [m + " " + p.rsplit("/", 1)[-1] for m, p, _ in f.writes]
    assert order[0].startswith("PUT") and "Stock Entry" in order[1] and "Reservation" in order[2]


def test_a_second_run_makes_nothing_new():
    f, adapter, line = setup()
    first = adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    f.writes.clear()
    assert adapter.transfer_to_van("E1:pickup", "WO-1", [line]) == first
    assert f.writes == []


def test_a_run_that_stopped_after_the_transfer_finishes_without_a_second_transfer():
    f, adapter, line = setup()
    real = f.handle_request

    def refuse_reservation(request):
        if request.method == "POST" and "Stock Reservation Entry" in unquote(request.url.path):
            return httpx.Response(417, json={})
        return real(request)

    f.handle_request = refuse_reservation
    with pytest.raises(ErpRejected):
        adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    f.handle_request = real
    adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    assert len(f.docs["Stock Entry"]) == 1
    assert len([d for d in f.docs["Stock Reservation Entry"].values()
                if d["fieldsure_event_id"] == "E1:pickup:reservation:2"]) == 1


@pytest.mark.parametrize("change", [{"qty": 0}, {"qty": 1.0}, {"to_warehouse_id": "DEPOT-MADHAPUR"}])
def test_bad_lines_are_refused_before_any_write(change):
    f, adapter, line = setup()
    with pytest.raises(ErpRejected):
        adapter.transfer_to_van("E1:pickup", "WO-1", [{**line, **change}])
    with pytest.raises(ErpRejected):
        adapter.transfer_to_van("E1:pickup", "WO-1", [])
    assert f.writes == []


def test_a_depot_reservation_that_changed_is_refused():
    f, adapter, line = setup()
    next(iter(f.docs["Stock Reservation Entry"].values()))["reserved_qty"] = 5
    with pytest.raises(ErpRejected):
        adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    assert "Stock Entry" not in f.docs


def test_completion_issues_the_collected_part_from_the_van_and_consumes_its_reservation():
    f, adapter, line = setup()
    adapter.transfer_to_van("E1:pickup", "WO-1", [line])
    f.writes.clear()
    adapter.issue_stock("E1:issue", "WO-1", [{**SENSOR, "warehouse_id": "V-17"}])
    entry = f.writes[-1][2]["items"][0]
    assert entry["s_warehouse"] == "V-17 - CS"
    assert (entry["sales_order"], entry["sales_order_item"]) == ("Sal-1", "Sal-1-row1")
    van, = [d for d in f.docs["Stock Reservation Entry"].values()
            if d["fieldsure_event_id"] == "E1:pickup:reservation:2"]
    assert van["docstatus"] == 2


def test_the_reply_type_is_an_erp_ref():
    f, adapter, line = setup()
    assert isinstance(adapter.transfer_to_van("E1:pickup", "WO-1", [line]), ErpRef)
