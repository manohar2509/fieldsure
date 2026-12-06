"""ErpNextAdapter against a mocked Frappe server. No network."""
import json

import httpx
import pytest

from services.worker.erp.base import ErpRejected, ErpUnavailable, StockLevel
from services.worker.erp.erpnext import READ_ATTEMPTS, ErpNextAdapter

BIN = {"data": [
    {"item_code": "RF-410A", "warehouse": "V-17", "actual_qty": 5000.0, "reserved_qty": 5000.0,
     "reserved_stock": 500.0},
    {"item_code": "PT-01", "warehouse": "DEPOT-MADHAPUR", "actual_qty": 1.0, "reserved_qty": 1.0,
     "reserved_stock": 0.0},
]}


def adapter(handler, sleeps=None):
    return ErpNextAdapter("https://erp.test", "key", "secret",
                          transport=httpx.MockTransport(handler),
                          sleep=(sleeps if sleeps is not None else []).append)


def test_get_stock_reads_bins_as_whole_units():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=BIN)

    stock = adapter(handler).get_stock(["RF-410A", "PT-01"])
    assert stock == [StockLevel("V-17", "RF-410A", 5000, 500),
                     StockLevel("DEPOT-MADHAPUR", "PT-01", 1, 0)]
    assert all(isinstance(s.actual_qty, int) for s in stock)
    request = seen[0]
    assert request.url.path == "/api/resource/Bin"
    assert request.headers["authorization"] == "token key:secret"
    assert json.loads(request.url.params["filters"]) == [["item_code", "in", ["RF-410A", "PT-01"]]]
    assert request.url.params["limit_page_length"] == "0"


def test_no_parts_means_no_request():
    def handler(request):
        raise AssertionError("must not call ERPNext")

    assert adapter(handler).get_stock([]) == []


def test_a_server_error_is_retried_then_succeeds():
    replies = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, json=BIN)])
    sleeps = []
    stock = adapter(lambda request: next(replies), sleeps).get_stock(["PT-01"])
    assert len(stock) == 2
    assert sleeps == [0.2, 0.4]


def test_a_timeout_is_retried_then_reported_as_unavailable():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ErpUnavailable) as err:
        adapter(handler).get_stock(["PT-01"])
    assert err.value.retryable
    assert len(calls) == READ_ATTEMPTS


def test_a_connection_error_is_unavailable():
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(ErpUnavailable):
        adapter(handler).get_stock(["PT-01"])


@pytest.mark.parametrize("status", [400, 401, 403, 404, 417])
def test_a_refusal_is_not_retried(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status)

    with pytest.raises(ErpRejected) as err:
        adapter(handler).get_stock(["PT-01"])
    assert not err.value.retryable
    assert len(calls) == 1


@pytest.mark.parametrize("body", [
    "not json",
    {"message": "no data key"},
    {"data": {"not": "a list"}},
    {"data": [{"item_code": "PT-01"}]},
])
def test_an_unexpected_reply_is_rejected(body):
    reply = httpx.Response(200, text=body) if isinstance(body, str) else httpx.Response(200, json=body)
    with pytest.raises(ErpRejected):
        adapter(lambda request: reply).get_stock(["PT-01"])


def test_a_fractional_quantity_is_rejected_not_rounded():
    row = {"item_code": "RF-410A", "warehouse": "V-17", "actual_qty": 2.5, "reserved_qty": 0}
    with pytest.raises(ErpRejected):
        adapter(lambda request: httpx.Response(200, json={"data": [row]})).get_stock(["RF-410A"])



BINDING = {"WO-4412:PT-01:DEPOT-MADHAPUR": {
    "voucher_no": "SO-001", "voucher_detail_no": "so-item-1", "company": "CoolServ",
    "stock_uom": "Nos", "available_qty": 2, "voucher_qty": 2}}


def writing_adapter(handler, bindings=None):
    return ErpNextAdapter("https://erp.test", "key", "secret",
                          transport=httpx.MockTransport(handler), sleep=lambda _: None,
                          reservation_bindings=BINDING if bindings is None else bindings)


def test_reservation_supplies_real_sales_order_binding_and_is_submitted():
    writes = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        writes.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"name": "SRE-1"}})

    ref = writing_adapter(handler).reserve("E1:reservation:1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)
    assert ref.name == "SRE-1"
    assert writes == [{**BINDING["WO-4412:PT-01:DEPOT-MADHAPUR"],
                       "item_code": "PT-01", "warehouse": "DEPOT-MADHAPUR", "reserved_qty": 1,
                       "voucher_type": "Sales Order", "reservation_based_on": "Qty", "docstatus": 1,
                       "fieldsure_event_id": "E1:reservation:1"}]


@pytest.mark.parametrize("bindings", [{"WO-4412:PT-01:DEPOT-MADHAPUR": {"available_qty": 1.5}}])
def test_missing_or_malformed_binding_refuses_before_network(bindings):
    def handler(request):
        raise AssertionError("must not write invented voucher data")

    with pytest.raises(ErpRejected, match="binding missing or invalid"):
        writing_adapter(handler, bindings).reserve("E1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)


def test_timeout_after_erp_saved_is_recovered_by_lookup_without_second_post():
    records = {}
    posts = []

    def handler(request):
        doctype = request.url.path.rsplit("/", 1)[1]
        if request.method == "GET":
            event_id = json.loads(request.url.params["filters"])[0][2]
            value = records.get((doctype, event_id))
            return httpx.Response(200, json={"data": [{"name": value}] if value else []})
        body = json.loads(request.content)
        records[(doctype, body["fieldsure_event_id"])] = "SRE-1"
        posts.append(body)
        raise httpx.ReadTimeout("saved but lost response", request=request)

    erp = writing_adapter(handler)
    with pytest.raises(ErpUnavailable):
        erp.reserve("E1:reservation:1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)
    assert erp.reserve("E1:reservation:1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1).name == "SRE-1"
    assert len(posts) == 1


def test_quotation_money_is_decimal_text_without_float_rounding():
    writes = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        writes.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"name": "Q-1"}})

    erp = writing_adapter(handler)
    erp.create_quotation("E:quotation", "WO-4412", [{"part_id": "RF-410A", "qty": 2000,
                         "rate_paise": 320, "amount_paise": 640000, "client_id": "CL-01"}])
    assert writes[0]["items"] == [{"item_code": "RF-410A", "qty": 2000,
                                   "rate": "3.20", "amount": "6400.00"}]
    assert writes[0]["party_name"] == "CL-01"


@pytest.mark.parametrize("status,exception", [(417, ErpRejected), (503, ErpUnavailable)])
def test_write_refusal_is_classified_without_inline_retry(status, exception):
    posts = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        posts.append(request)
        return httpx.Response(status)

    with pytest.raises(exception):
        writing_adapter(handler).reserve("E", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)
    assert len(posts) == 1


def test_duplicate_lookup_records_are_refused():
    def handler(request):
        return httpx.Response(200, json={"data": [{"name": "A"}, {"name": "B"}]})

    with pytest.raises(ErpRejected, match="duplicate"):
        writing_adapter(handler).find_by_event_id("E")


def test_visit_uses_snapshot_customer_date_serial_and_operation():
    writes = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        writes.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"name": "VISIT-1"}})

    writing_adapter(handler).upsert_visit("E:visit", "WO-4412", {
        "work_order": {"client_id": "CL-01", "serial_no": "VRF-02"},
        "committed_at": "2026-12-03T10:15:00+00:00", "operation_id": "OP-1",
        "lines": [{"part_id": "PT-01"}],
    })
    assert writes[0]["customer"] == "CL-01"
    assert writes[0]["mntc_date"] == "2026-12-03"
    assert writes[0]["purposes"][0]["serial_no"] == "VRF-02"
    assert writes[0]["fieldsure_event_id"] == "E:visit"


def test_completion_visit_is_fully_completed_and_says_completed():
    writes = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        writes.append(json.loads(request.content))
        return httpx.Response(200, json={"data": {"name": "VISIT-2"}})

    writing_adapter(handler).upsert_visit("E:visit", "WO-4412", {
        "kind": "complete", "work_order": {"client_id": "CL-01", "serial_no": "VRF-02"},
        "committed_at": "2026-12-04T10:15:00+00:00", "operation_id": "OP-2",
        "lines": [{"part_id": "PT-01"}],
    })
    assert writes[0]["completion_status"] == "Fully Completed"
    assert writes[0]["purposes"][0]["work_done"] == "Completed (OP-2)"
    assert writes[0]["purposes"][0]["description"] == "Completed by OP-2"


def test_malformed_lookup_name_is_rejected():
    with pytest.raises(ErpRejected, match="no record name"):
        writing_adapter(lambda _: httpx.Response(200, json={"data": [{}]})).find_by_event_id("E")


def test_success_without_name_is_unknown_outcome_then_recovered_by_lookup():
    saved = False
    posts = []

    def handler(request):
        nonlocal saved
        if request.method == "GET":
            rows = [{"name": "SRE-1"}] if saved and request.url.path.endswith("Stock Reservation Entry") else []
            return httpx.Response(200, json={"data": rows})
        posts.append(request)
        saved = True
        return httpx.Response(200, json={"data": {}})

    erp = writing_adapter(handler)
    with pytest.raises(ErpUnavailable, match="outcome is unknown"):
        erp.reserve("E1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)
    assert erp.reserve("E1", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1).name == "SRE-1"
    assert len(posts) == 1


@pytest.mark.parametrize("status", [409, 417])
def test_unique_field_conflict_looks_up_concurrent_saved_record(status):
    posts = []

    def handler(request):
        if request.method == "GET":
            rows = [{"name": "SRE-original"}] if posts and request.url.path.endswith("Stock Reservation Entry") else []
            return httpx.Response(200, json={"data": rows})
        posts.append(request)
        return httpx.Response(status)

    ref = writing_adapter(handler).reserve("E", "WO-4412", "PT-01", "DEPOT-MADHAPUR", 1)
    assert ref.name == "SRE-original"
    assert len(posts) == 1
