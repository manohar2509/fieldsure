"""ErpNextAdapter against a mocked Frappe server. No network."""
import json

import httpx
import pytest

from services.worker.erp.base import ErpRejected, ErpUnavailable, StockLevel
from services.worker.erp.erpnext import READ_ATTEMPTS, ErpNextAdapter

BIN = {"data": [
    {"item_code": "RF-410A", "warehouse": "V-17", "actual_qty": 5000.0, "reserved_qty": 0.0},
    {"item_code": "PT-01", "warehouse": "DEPOT-MADHAPUR", "actual_qty": 1.0, "reserved_qty": 1.0},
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
    assert stock == [StockLevel("V-17", "RF-410A", 5000, 0),
                     StockLevel("DEPOT-MADHAPUR", "PT-01", 1, 1)]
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


def test_writes_are_not_built_yet():
    erp = adapter(lambda request: httpx.Response(200, json=BIN))
    with pytest.raises(NotImplementedError):
        erp.reserve("E1", "WO-4412", "RF-410A", "V-17", 1)
    with pytest.raises(NotImplementedError):
        erp.find_by_event_id("E1")
