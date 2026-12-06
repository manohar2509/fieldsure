"""S1b worker side: purchase requests in the fake and the ERPNext adapter. No network."""
import pytest

from services.worker.erp.base import ErpRejected
from services.worker.erp.fake import FakeErpAdapter
from tests.erp.test_erpnext_orders import Frappe, make

KEY = "OP-1:procurement:2"


def test_fake_makes_one_request_and_a_retry_makes_no_second():
    erp = FakeErpAdapter()
    first = erp.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10", lead_time_days=3)
    again = erp.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10", lead_time_days=3)
    assert first == again and first.doctype == "Material Request"
    assert len(erp.part_requests) == 1
    assert erp.part_request_status(KEY).state == "requested"


def test_fake_cancel_works_before_the_order_and_refuses_after():
    erp = FakeErpAdapter()
    erp.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10", lead_time_days=3)
    assert erp.cancel_part_request(KEY) is True and erp.part_request_status(KEY) is None
    assert erp.cancel_part_request("missing") is False
    erp.request_part("OP-2:procurement:1", "WO-1", "PT-01", 1, required_by="x", lead_time_days=1)
    erp.set_part_request("OP-2:procurement:1", "ordered")
    with pytest.raises(ErpRejected):
        erp.cancel_part_request("OP-2:procurement:1")


def test_fake_refuses_a_zero_quantity():
    with pytest.raises(ErpRejected):
        FakeErpAdapter().request_part(KEY, "WO-1", "PT-01", 0, required_by="x", lead_time_days=1)


def test_erpnext_creates_a_submitted_purchase_request_with_the_event_id():
    f = Frappe()
    adapter = make(f)
    ref = adapter.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10", lead_time_days=3)
    (_, path, body), = f.writes
    assert ref.doctype == "Material Request" and path == "/api/resource/Material Request"
    assert body["material_request_type"] == "Purchase" and body["docstatus"] == 1
    assert body["fieldsure_event_id"] == KEY and "WO-1" in body["remarks"]
    assert body["items"][0]["item_code"] == "PT-01" and body["items"][0]["qty"] == 1
    f.writes.clear()
    assert adapter.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10",
                                lead_time_days=3) == ref
    assert f.writes == []


def seed_request(f, adapter, **fields):
    adapter.request_part(KEY, "WO-1", "PT-01", 1, required_by="2026-12-10", lead_time_days=3)
    doc, = f.docs["Material Request"].values()
    doc.update(fields)
    f.docs["Item"] = {"PT-01": {"name": "PT-01", "lead_time_days": 4}}
    f.writes.clear()
    return doc


@pytest.mark.parametrize("fields,state", [
    ({}, "requested"),
    ({"per_ordered": 100.0}, "ordered"),
    ({"per_ordered": 100.0, "per_received": 100.0}, "received"),
    ({"status": "Received"}, "received")])
def test_erpnext_status_reads_ordered_and_received_and_the_item_lead_time(fields, state):
    f = Frappe()
    adapter = make(f)
    seed_request(f, adapter, **fields)
    status = adapter.part_request_status(KEY)
    assert (status.state, status.lead_time_days) == (state, 4)


def test_erpnext_status_is_none_for_a_missing_or_cancelled_request():
    f = Frappe()
    adapter = make(f)
    assert adapter.part_request_status(KEY) is None
    seed_request(f, adapter, docstatus=2)
    assert adapter.part_request_status(KEY) is None


def test_erpnext_cancel_when_not_ordered_and_refuses_when_ordered():
    f = Frappe()
    adapter = make(f)
    doc = seed_request(f, adapter)
    assert adapter.cancel_part_request(KEY) is True and doc["docstatus"] == 2
    f2 = Frappe()
    adapter2 = make(f2)
    seed_request(f2, adapter2, per_ordered=100.0)
    with pytest.raises(ErpRejected):
        adapter2.cancel_part_request(KEY)
    assert make(Frappe()).cancel_part_request(KEY) is False
