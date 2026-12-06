"""Save-path dispatch tests use real PostgreSQL and an in-memory ERP only."""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from sqlalchemy import insert, select

from services.core.db import seed
from services.core.db.tables import outbox
from services.worker.erp.base import ErpRejected, ErpUnavailable
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox.dispatcher import deliver
from services.worker.outbox.poller import Poller

pytestmark = pytest.mark.integrity


def snapshot(event="OP-1:authorise", seq=1):
    return {"schema": 1, "event_id": event, "operation_id": event.split(":")[0],
            "receipt_id": event.split(":")[0], "kind": "authorise", "seq": seq,
            "committed_at": "2026-12-03T10:15:00+00:00",
            "work_order": {"id": "WO-4412", "client_id": "CL-01", "serial_no": "VRF-02",
                           "contract_id": "C7", "assigned_to": "T-17"},
            "lines": [
                {"line_no": 1, "part_id": "PT-01", "unit": "pc", "qty": 1,
                 "warehouse_id": "DEPOT-MADHAPUR", "source_kind": "depot", "reserve": True,
                 "coverage": "covered", "billable": False, "rate_paise": 420000,
                 "amount_paise": 0},
                {"line_no": 2, "part_id": "RF-410A", "unit": "g", "qty": 2000,
                 "warehouse_id": "V-17", "source_kind": "van", "reserve": True,
                 "coverage": "excluded", "billable": True, "rate_paise": 320,
                 "amount_paise": 640000}], "total_paise": 640000}


@pytest.fixture(autouse=True)
def reset(engine):
    with engine.begin() as conn:
        seed.reset(conn)


def add(engine, payload):
    with engine.begin() as conn:
        conn.execute(insert(outbox).values(event_id=payload["event_id"], work_order_id="WO-4412",
                                          seq=payload["seq"], kind="authorise", payload=payload))


def row(engine, event="OP-1:authorise"):
    with engine.connect() as conn:
        return dict(conn.execute(select(outbox).where(outbox.c.event_id == event)).mappings().one())


def test_reserves_each_line_and_duplicate_tasks_return_same_records(engine):
    add(engine, snapshot())
    erp = FakeErpAdapter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: deliver(engine, erp, "OP-1:authorise"), range(2)))
    assert all(r.state in {"SYNCED", "busy"} for r in results)
    for result in results:
        if result.state == "busy":
            assert result.retry_seconds > 0
            assert deliver(engine, erp, "OP-1:authorise").state == "SYNCED"
    assert len(erp.records) == 5
    assert row(engine)["attempts"] == 1
    assert row(engine)["synced_at"] is not None
    assert erp.payloads["OP-1:authorise:reservation:2"]["qty"] == 2000
    assert erp.payloads["OP-1:authorise:quotation"]["lines"][0]["amount_paise"] == 640000


def test_ordering_and_failed_predecessor_block_next(engine):
    add(engine, snapshot())
    add(engine, snapshot("OP-2:authorise", 2))
    erp = FakeErpAdapter()
    assert deliver(engine, erp, "OP-2:authorise").state == "blocked"
    assert not erp.records
    assert deliver(engine, erp, "OP-1:authorise").state == "SYNCED"
    assert deliver(engine, erp, "OP-2:authorise").state == "SYNCED"


def test_timeout_after_save_retries_without_duplicates(engine):
    class SavedThenTimeout(FakeErpAdapter):
        fail = True

        def reserve(self, *args):
            ref = super().reserve(*args)
            if self.fail:
                self.fail = False
                raise ErpUnavailable("response lost after save")
            return ref

    erp = SavedThenTimeout()
    add(engine, snapshot())
    assert deliver(engine, erp, "OP-1:authorise").retry_seconds == 2
    assert row(engine)["status"] == "PENDING"
    assert deliver(engine, erp, "OP-1:authorise").state == "SYNCED"
    assert row(engine)["attempts"] == 2
    assert len(erp.records) == 5
    assert row(engine)["last_error"] is None


def test_permanent_rejection_blocks_successor_and_is_not_retried(engine):
    class Refused(FakeErpAdapter):
        def reserve(self, *args):
            raise ErpRejected("unknown warehouse")

    add(engine, snapshot())
    add(engine, snapshot("OP-2:authorise", 2))
    erp = Refused()
    assert deliver(engine, erp, "OP-1:authorise").state == "FAILED"
    assert deliver(engine, erp, "OP-1:authorise").state == "FAILED"
    assert row(engine)["attempts"] == 1
    assert row(engine)["last_error"] == "unknown warehouse"
    assert deliver(engine, erp, "OP-2:authorise").state == "blocked"


def test_malformed_money_refused_before_any_erp_write(engine):
    payload = snapshot()
    payload["total_paise"] = 1.5
    add(engine, payload)
    erp = FakeErpAdapter()
    assert deliver(engine, erp, payload["event_id"]).state == "FAILED"
    assert not erp.records


def test_procurement_skips_reservation_and_records_limitation(engine):
    payload = deepcopy(snapshot())
    payload["lines"][0].update(reserve=False, source_kind="procurement")
    add(engine, payload)
    erp = FakeErpAdapter()
    deliver(engine, erp, payload["event_id"])
    refs = json.loads(row(engine)["erp_ref"])
    assert refs["unsupported_procurement"] == [1]
    assert "OP-1:authorise:reservation:1" not in erp.records
    assert len(erp.records) == 4


def test_poller_recovers_pending_rows_after_restart(engine):
    add(engine, snapshot())
    erp = FakeErpAdapter()
    poller = Poller(engine, erp)
    try:
        poller.run_once()
        poller.run_once()
    finally:
        poller.close()
    assert row(engine)["status"] == "SYNCED"
    assert len(erp.records) == 5


def test_task_route_delivers_authenticated_event_and_retry_returns_503(engine, monkeypatch):
    from fastapi.testclient import TestClient

    from services.worker.deps import get_verifier
    from services.worker.main import create_app
    from services.worker.platform.oidc import FakeOidcVerifier

    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app()
    app.dependency_overrides[get_verifier] = lambda: FakeOidcVerifier({"good": "invoker@test"})
    add(engine, snapshot())
    with TestClient(app) as client:
        app.state.engine, app.state.erp = engine, FakeErpAdapter()
        headers = {"Authorization": "Bearer good"}
        assert client.post("/tasks/sync", json={"event_id": "OP-1:authorise"}).status_code == 401
        assert client.post("/tasks/sync", headers=headers).status_code == 422
        reply = client.post("/tasks/sync", headers=headers, json={"event_id": "OP-1:authorise"})
        assert reply.json()["status"] == "SYNCED"
        assert client.post("/tasks/sync", headers=headers, json={"event_id": "OP-1:authorise"}).json() == reply.json()

        class Offline(FakeErpAdapter):
            def reserve(self, *args):
                raise ErpUnavailable("offline")

        add(engine, snapshot("OP-2:authorise", 2))
        app.state.erp = Offline()
        failed = client.post("/tasks/sync", headers=headers, json={"event_id": "OP-2:authorise"})
        assert failed.status_code == 503
        assert failed.headers["retry-after"] == "2"
        assert row(engine, "OP-2:authorise")["status"] == "PENDING"


def test_sync_event_has_lowercase_state_and_operation_id(engine, monkeypatch):
    events = []
    monkeypatch.setattr("services.worker.outbox.dispatcher.bus.publish",
                        lambda conn, event, **kwargs: events.append((event, kwargs)))
    add(engine, snapshot())
    deliver(engine, FakeErpAdapter(), "OP-1:authorise")
    assert events[0][0].value == "erp.sync"
    assert events[0][1]["data"] == {"operation_id": "OP-1", "state": "synced"}


def test_covered_only_operation_has_no_quotation(engine):
    payload = snapshot()
    payload["lines"] = payload["lines"][:1]
    payload["total_paise"] = 0
    add(engine, payload)
    erp = FakeErpAdapter()
    assert deliver(engine, erp, payload["event_id"]).state == "SYNCED"
    assert {ref.doctype for ref in erp.records.values()} == {"Sales Order", "Stock Reservation Entry",
                                                           "Maintenance Visit"}


def test_poller_backoff_avoids_immediate_second_attempt(engine):
    class Offline(FakeErpAdapter):
        def reserve(self, *args):
            raise ErpUnavailable("offline")

    add(engine, snapshot())
    poller = Poller(engine, Offline())
    try:
        poller.run_once()
        poller.run_once()
    finally:
        poller.close()
    assert row(engine)["attempts"] == 1


def test_one_queue_failure_does_not_starve_later_events(engine, monkeypatch):
    from services.worker.platform.jobs import FakeJobQueue

    class OneRefusal(FakeJobQueue):
        def enqueue(self, event_id, delay_seconds=0):
            if event_id == "bad":
                raise RuntimeError("one task failed")
            super().enqueue(event_id, delay_seconds)

    monkeypatch.setattr("services.worker.outbox.poller.pending_events", lambda conn: ["bad", "good"])
    queue = OneRefusal()
    poller = Poller(engine, FakeErpAdapter(), queue)
    try:
        poller.run_once()
    finally:
        poller.close()
    assert queue.jobs == [("good", 0)]


def test_locked_outbox_delivery_returns_retry_without_external_writes(engine):
    add(engine, snapshot())
    erp = FakeErpAdapter()
    with engine.begin() as conn:
        conn.execute(select(outbox).where(outbox.c.event_id == "OP-1:authorise")
                     .with_for_update()).first()
        result = deliver(engine, erp, "OP-1:authorise")
        assert result.state == "busy" and result.retry_seconds == 5
        assert not erp.records
    assert deliver(engine, erp, "OP-1:authorise").state == "SYNCED"
