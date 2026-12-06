"""The stock mirror on real Postgres: replace on refresh, 60-second freshness, ERP-down fallback."""
from datetime import timedelta

import pytest
from sqlalchemy import func, insert, select

from services.core.db.repo import store
from services.core.db.tables import stock_mirror, warehouses
from services.core.workflows.jobs import get_job_context
from services.core.workflows.validation import snapshot
from services.worker.erp.base import ErpRejected, ErpUnavailable, StockLevel
from services.worker.erp.fake import FakeErpAdapter
from services.worker.stock import mirror

pytestmark = pytest.mark.integrity

JOB_PARTS = ["PT-01", "EV-01", "RF-410A"]  # fitted to VRF-02, the equipment of WO-4412


class DownErp(FakeErpAdapter):
    def get_stock(self, part_ids):
        raise ErpUnavailable("down")


class RefusingErp(FakeErpAdapter):
    def get_stock(self, part_ids):
        raise ErpRejected("no")


def put(conn, part_id, warehouse_id="V-17", actual=7, reserved=2, age_seconds=0):
    conn.execute(insert(stock_mirror).values(
        warehouse_id=warehouse_id, part_id=part_id, actual_qty=actual, reserved_qty=reserved,
        fetched_at=func.clock_timestamp() - timedelta(seconds=age_seconds)))


def rows(conn):
    return {(r.warehouse_id, r.part_id): (r.actual_qty, r.reserved_qty)
            for r in conn.execute(select(stock_mirror))}


def test_refresh_writes_the_erp_stock(conn):
    mirror.refresh(conn, FakeErpAdapter(), JOB_PARTS)
    assert rows(conn) == {
        ("V-17", "RF-410A"): (5000, 0), ("V-17", "PT-01"): (0, 0),
        ("V-17", "EV-01"): (0, 0), ("DEPOT-MADHAPUR", "PT-01"): (1, 0),
        ("DEPOT-MADHAPUR", "RF-410A"): (0, 0), ("DEPOT-MADHAPUR", "EV-01"): (0, 0),
        ("PROCUREMENT", "PT-01"): (0, 0), ("PROCUREMENT", "RF-410A"): (0, 0),
        ("PROCUREMENT", "EV-01"): (0, 0),
    }


def test_refresh_replaces_old_rows_for_those_parts_only(conn):
    put(conn, "RF-410A", "OLD-WAREHOUSE")
    put(conn, "PT-S")
    mirror.refresh(conn, FakeErpAdapter(), JOB_PARTS)
    assert ("OLD-WAREHOUSE", "RF-410A") not in rows(conn)
    assert rows(conn)[("V-17", "PT-S")] == (7, 2)


def test_refresh_twice_keeps_one_row_per_warehouse_and_part(conn):
    mirror.refresh(conn, FakeErpAdapter(), JOB_PARTS)
    mirror.refresh(conn, FakeErpAdapter(), JOB_PARTS)
    assert len(rows(conn)) == 9


def test_a_part_the_erp_no_longer_reports_is_cleared(conn):
    put(conn, "EV-01")
    mirror.refresh(conn, FakeErpAdapter(), ["EV-01"])
    assert rows(conn) == {("V-17", "EV-01"): (0, 0),
                          ("DEPOT-MADHAPUR", "EV-01"): (0, 0),
                          ("PROCUREMENT", "EV-01"): (0, 0)}


def test_a_row_under_60_seconds_old_is_fresh(conn):
    put(conn, "PT-01", age_seconds=59)
    assert mirror.fresh_levels(conn, ["PT-01"]) == [StockLevel("V-17", "PT-01", 7, 2)]


def test_a_row_over_60_seconds_old_is_not_used(conn):
    put(conn, "PT-01", age_seconds=61)
    assert mirror.fresh_levels(conn, ["PT-01"]) == []


def test_live_stock_is_preferred_and_stored(conn):
    put(conn, "PT-01", actual=99)
    snap = mirror.stock_for_parts(conn, FakeErpAdapter(), ["PT-01"])
    assert not snap.from_mirror
    assert StockLevel("DEPOT-MADHAPUR", "PT-01", 1, 0) in snap.levels
    assert rows(conn)[("V-17", "PT-01")] == (0, 0)


def test_erp_down_uses_a_fresh_mirror_and_says_so(conn):
    for warehouse_id in conn.execute(select(warehouses.c.id)).scalars():
        put(conn, "PT-01", warehouse_id, actual=7 if warehouse_id == "V-17" else 0,
            reserved=2 if warehouse_id == "V-17" else 0, age_seconds=30)
    snap = mirror.stock_for_parts(conn, DownErp(), ["PT-01"])
    assert snap.from_mirror
    assert StockLevel("V-17", "PT-01", 7, 2) in snap.levels


def test_erp_down_with_a_stale_mirror_asks_to_wait(conn):
    put(conn, "PT-01", age_seconds=90)
    with pytest.raises(ErpUnavailable):
        mirror.stock_for_parts(conn, DownErp(), ["PT-01"])


def test_erp_down_needs_every_part_to_be_fresh(conn):
    put(conn, "PT-01", age_seconds=5)
    with pytest.raises(ErpUnavailable):
        mirror.stock_for_parts(conn, DownErp(), ["PT-01", "RF-410A"])


def test_erp_down_rejects_a_partial_fresh_mirror(conn):
    put(conn, "PT-01", age_seconds=5)
    with pytest.raises(ErpUnavailable, match="incomplete"):
        mirror.stock_for_parts(conn, DownErp(), ["PT-01"])


def test_erp_down_with_nothing_mirrored_asks_to_wait(conn):
    with pytest.raises(ErpUnavailable):
        mirror.stock_for_parts(conn, DownErp(), ["PT-01"])


def test_a_refusal_is_never_papered_over_with_the_mirror(conn):
    put(conn, "PT-01", age_seconds=5)
    with pytest.raises(ErpRejected):
        mirror.stock_for_parts(conn, RefusingErp(), ["PT-01"])


def test_a_job_refreshes_the_parts_fitted_to_its_equipment(conn):
    snap = mirror.stock_for_job(conn, FakeErpAdapter(), "WO-4412")
    assert {s.part_id for s in snap.levels} == {"EV-01", "PT-01", "RF-410A"}
    # VRF-05 (WO-4420) is fitted with PT-S and PT-D, so a different set is asked for.
    seen = []

    class Spy(FakeErpAdapter):
        def get_stock(self, part_ids):
            seen.append(part_ids)
            return super().get_stock(part_ids)

    mirror.stock_for_job(conn, Spy(), "WO-4420")
    assert seen == [["PT-D", "PT-S", "RF-410A"]]


def test_an_unknown_job_is_reported(conn):
    with pytest.raises(mirror.UnknownWorkOrder):
        mirror.stock_for_job(conn, FakeErpAdapter(), "WO-0000")


def test_a_fresh_erp_mirror_reduces_context_and_rule_stock_to_the_conservative_available_qty(conn):
    put(conn, "RF-410A", "V-17", actual=1000, reserved=500)
    context = get_job_context(conn, "T-17", "WO-4412")
    assert context.ok
    visible = next(s for s in context.stock if (s.warehouse_id, s.part_id) == ("V-17", "RF-410A"))
    assert visible.available == 500
    rule_snapshot = snapshot(conn, store.get_work_order(conn, "WO-4412"))
    assert rule_snapshot.stock[("V-17", "RF-410A")] == 500


def test_a_stale_mirror_does_not_override_the_local_stock_snapshot(conn):
    put(conn, "RF-410A", "V-17", actual=0, reserved=0, age_seconds=61)
    context = get_job_context(conn, "T-17", "WO-4412")
    assert context.ok
    visible = next(s for s in context.stock if (s.warehouse_id, s.part_id) == ("V-17", "RF-410A"))
    assert visible.available == 5000
    rule_snapshot = snapshot(conn, store.get_work_order(conn, "WO-4412"))
    assert rule_snapshot.stock[("V-17", "RF-410A")] == 5000


def test_late_older_stock_response_does_not_replace_newer_publication(conn):
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    mirror.publish(conn, ["PT-01"], [StockLevel("V-17", "PT-01", 9, 0)], started_at=now)
    mirror.publish(conn, ["PT-01"], [StockLevel("V-17", "PT-01", 2, 0)],
                   started_at=now - timedelta(seconds=1))
    assert rows(conn)[("V-17", "PT-01")] == (9, 0)


def test_newer_stock_response_replaces_older_publication(conn):
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    mirror.publish(conn, ["PT-01"], [StockLevel("V-17", "PT-01", 2, 0)],
                   started_at=now - timedelta(seconds=1))
    mirror.publish(conn, ["PT-01"], [StockLevel("V-17", "PT-01", 9, 0)], started_at=now)
    assert rows(conn)[("V-17", "PT-01")] == (9, 0)


def test_reserved_stock_above_actual_never_gives_negative_availability(conn):
    # Reservations from other documents can exceed what the bin holds after a stock correction.
    put(conn, "RF-410A", "V-17", actual=300, reserved=500)
    context = get_job_context(conn, "T-17", "WO-4412")
    visible = next(s for s in context.stock if (s.warehouse_id, s.part_id) == ("V-17", "RF-410A"))
    assert visible.available == 0
    assert snapshot(conn, store.get_work_order(conn, "WO-4412")).stock[("V-17", "RF-410A")] == 0
