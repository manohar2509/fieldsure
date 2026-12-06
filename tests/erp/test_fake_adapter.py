import pytest

from services.core.db import seed
from services.worker.erp.base import ErpAdapter, ErpRef, StockLevel
from services.worker.erp.fake import FakeErpAdapter


def test_stock_matches_the_demo_seed():
    stock = FakeErpAdapter().get_stock(["RF-410A", "PT-01"])
    assert StockLevel("V-17", "RF-410A", 5000, 0) in stock
    assert StockLevel("DEPOT-MADHAPUR", "PT-01", 1, 0) in stock
    assert StockLevel("V-17", "PT-01", 0, 0) in stock
    assert len(stock) == len(seed.INVENTORY)


def test_only_the_asked_parts_come_back():
    assert {s.part_id for s in FakeErpAdapter().get_stock(["PT-01"])} == {"PT-01"}
    assert FakeErpAdapter().get_stock(["EV-01"]) == []
    assert FakeErpAdapter().get_stock([]) == []


def test_stock_can_be_replaced_for_a_test():
    level = StockLevel("V-17", "EV-01", 2, 1)
    assert FakeErpAdapter(stock=[level]).get_stock(["EV-01"]) == [level]


def test_it_implements_the_whole_interface():
    assert isinstance(FakeErpAdapter(), ErpAdapter)


def test_a_retried_write_returns_the_same_record():
    erp = FakeErpAdapter()
    first = erp.reserve("E1", "WO-4412", "RF-410A", "V-17", 3000)
    assert erp.reserve("E1", "WO-4412", "RF-410A", "V-17", 3000) == first
    assert erp.find_by_event_id("E1") == first
    assert len(erp.records) == 1


def test_different_events_make_different_records():
    erp = FakeErpAdapter()
    a = erp.create_quotation("E1", "WO-4412", [])
    b = erp.upsert_visit("E2", "WO-4412", {})
    assert a != b
    assert (a.doctype, b.doctype) == ("Quotation", "Maintenance Visit")


def test_an_unknown_event_is_not_found():
    assert FakeErpAdapter().find_by_event_id("nope") is None


def test_release_is_recorded():
    erp = FakeErpAdapter()
    ref = erp.reserve("E1", "WO-4412", "RF-410A", "V-17", 3000)
    erp.release("E2", ref)
    assert ref in erp.cancelled
    assert ErpRef("Quotation", "x") not in erp.cancelled


def test_fake_credit_note_above_what_is_left_is_refused_and_retry_is_idempotent() -> None:
    from services.worker.erp.base import ErpRejected
    fake = FakeErpAdapter()
    line = {"part_id": "RF-410A", "qty": 10, "rate_paise": 100, "amount_paise": 1000, "client_id": "CL-01"}
    inv = fake.create_invoice("INV-1", "WO-1", [line])
    first = fake.create_credit_note("CN-1", inv, 600, "r")
    assert fake.create_credit_note("CN-1", inv, 600, "r") == first
    with pytest.raises(ErpRejected):
        fake.create_credit_note("CN-2", inv, 500, "r")
    assert fake.create_credit_note("CN-3", inv, 400, "r") != first
