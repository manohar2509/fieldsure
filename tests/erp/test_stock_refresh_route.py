"""Live stock refresh uses the same OIDC boundary and mirror rules as the worker."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from services.core.db import seed
from services.core.db.repo import store
from services.core.db.tables import stock_mirror
from services.worker.deps import get_verifier
from services.worker.erp.base import ErpRejected, ErpUnavailable
from services.worker.erp.fake import FakeErpAdapter
from services.worker.main import create_app
from services.worker.platform.oidc import FakeOidcVerifier
from services.worker.stock.mirror import fresh_levels

pytestmark = pytest.mark.integrity


@pytest.fixture(autouse=True)
def reset(engine):
    with engine.begin() as conn:
        seed.reset(conn)


@pytest.fixture()
def worker(engine, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app()
    app.dependency_overrides[get_verifier] = lambda: FakeOidcVerifier({"good": "invoker@test"})
    with TestClient(app) as client:
        app.state.engine = engine
        app.state.erp = FakeErpAdapter()
        yield client, app


def test_stock_refresh_requires_authentication_and_returns_live_job_stock(worker):
    client, _ = worker
    assert client.post("/tasks/stock-refresh", json={"work_order_id": "WO-4412"}).status_code == 401
    assert client.post("/tasks/stock-refresh", headers={"Authorization": "Bearer good"}).status_code == 422
    response = client.post("/tasks/stock-refresh", headers={"Authorization": "Bearer good"},
                           json={"work_order_id": "WO-4412"})
    assert response.status_code == 200
    assert response.json()["from_mirror"] is False
    assert {item["part_id"] for item in response.json()["stock"]} == {
        "EV-01", "PT-01", "RF-410A"}


def test_stock_refresh_uses_only_a_complete_fresh_mirror_when_erp_is_unavailable(worker):
    client, app = worker
    headers = {"Authorization": "Bearer good"}
    first = client.post("/tasks/stock-refresh", headers=headers,
                        json={"work_order_id": "WO-4412"})
    assert first.status_code == 200
    with app.state.engine.connect() as conn:
        cached_rows = conn.execute(select(stock_mirror)).all()
        wo = store.get_work_order(conn, "WO-4412")
        fitted = sorted(store.fitted_parts(conn, wo.serial_no))
        fresh = fresh_levels(conn, fitted)
    assert cached_rows, "successful live refresh did not persist stock_mirror rows"
    assert {level.part_id for level in fresh} == set(fitted), (fitted, fresh)

    class Offline(FakeErpAdapter):
        def get_stock(self, part_ids):
            raise ErpUnavailable("offline")

    app.state.erp = Offline()
    cached = client.post("/tasks/stock-refresh", headers=headers,
                         json={"work_order_id": "WO-4412"})
    assert cached.status_code == 200, cached.text
    assert cached.json()["from_mirror"] is True

    with app.state.engine.begin() as conn:
        conn.execute(update(stock_mirror).values(
            fetched_at=datetime.now(UTC) - timedelta(seconds=61)))
    stale = client.post("/tasks/stock-refresh", headers=headers,
                        json={"work_order_id": "WO-4412"})
    assert stale.status_code == 503


def test_stock_refresh_refuses_unknown_jobs_and_invalid_erp_stock(worker):
    client, app = worker
    headers = {"Authorization": "Bearer good"}
    assert client.post("/tasks/stock-refresh", headers=headers,
                       json={"work_order_id": "WO-0000"}).status_code == 404

    class Rejected(FakeErpAdapter):
        def get_stock(self, part_ids):
            raise ErpRejected("bad ERP response")

    app.state.erp = Rejected()
    assert client.post("/tasks/stock-refresh", headers=headers,
                       json={"work_order_id": "WO-4412"}).status_code == 502


def test_external_stock_read_does_not_hold_any_connection(worker):
    client, app = worker

    class CheckedErp(FakeErpAdapter):
        def get_stock(self, part_ids):
            assert app.state.engine.pool.checkedout() == 0
            return super().get_stock(part_ids)

    app.state.erp = CheckedErp()
    response = client.post("/tasks/stock-refresh", headers={"Authorization": "Bearer good"},
                           json={"work_order_id": "WO-4412"})
    assert response.status_code == 200
    assert app.state.engine.pool.checkedout() == 0


def test_overlapping_refreshes_publish_newest_start_even_when_old_reply_arrives_last(worker):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from services.worker.erp.base import StockLevel
    from services.worker.stock.mirror import refresh_job

    _, app = worker
    entered, release = Event(), Event()

    class SlowOld(FakeErpAdapter):
        def get_stock(self, part_ids):
            entered.set()
            assert release.wait(5)
            return [StockLevel("V-17", "PT-01", 2, 0)]

    class New(FakeErpAdapter):
        def get_stock(self, part_ids):
            return [StockLevel("V-17", "PT-01", 9, 0)]

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(refresh_job, app.state.engine, SlowOld(), "WO-4412")
        try:
            assert entered.wait(5)
            assert app.state.engine.pool.checkedout() == 0
            newer = refresh_job(app.state.engine, New(), "WO-4412")
            assert any(s.part_id == "PT-01" and s.actual_qty == 9 for s in newer.levels)
        finally:
            release.set()
        old.result(timeout=5)
    with app.state.engine.connect() as conn:
        saved = conn.execute(select(stock_mirror.c.actual_qty).where(
            stock_mirror.c.part_id == "PT-01", stock_mirror.c.warehouse_id == "V-17"
        )).scalar_one()
    assert saved == 9
