"""Ops view and retry of ERP deliveries on real Postgres (change request 33)."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, text, update

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db import tables as t
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox.dispatcher import deliver
from tests.erp.test_outbox import snapshot

pytestmark = pytest.mark.integrity
KEY = "erp-deliveries-key-0123456789-abcdefghijklmnop"
OPS = {"Authorization": f"Bearer {issue_token('O-01', 'ops', key=KEY)}"}
LONG_ERROR = "x" * 500


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


@pytest.fixture(autouse=True)
def reset(engine):
    with engine.begin() as conn:
        seed.reset(conn)


@pytest.fixture()
def client(engine, db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with TestClient(create_app()) as c:
        yield c


def add(engine, event, seq, status="PENDING", attempts=0, age="0 seconds", error=None,
        wo="WO-4412", payload=None):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO outbox (event_id, work_order_id, seq, kind, payload, status, attempts,"
            " last_error, created_at) VALUES (:e, :w, :s, 'authorise', CAST(:p AS jsonb), :st,"
            " :a, :err, now() - CAST(:age AS interval))"),
            {"e": event, "w": wo, "s": seq, "p": payload or '{"secret": "price 99"}', "st": status,
             "a": attempts, "err": error, "age": age})


def listing(client, query=""):
    r = client.get(f"/v1/admin/erp-deliveries{query}", headers=OPS)
    assert r.status_code == 200, r.text
    return r.json()


def row(engine, event):
    with engine.connect() as conn:
        return dict(conn.execute(select(t.outbox).where(
            t.outbox.c.event_id == event)).mappings().one())


def test_default_lists_failed_only_without_payload(client, engine):
    add(engine, "E1", 1, "FAILED", 2, "3 minutes", LONG_ERROR)
    add(engine, "E2", 2)
    add(engine, "E3", 3, "SYNCED")
    r = client.get("/v1/admin/erp-deliveries", headers=OPS)
    rows = r.json()
    assert [x["event_id"] for x in rows] == ["E1"]
    assert set(rows[0]) == {"event_id", "work_order_id", "seq", "kind", "status", "attempts",
                            "last_error", "created_at", "age_seconds", "blocked_after"}
    assert "secret" not in r.text and "payload" not in r.text
    assert len(rows[0]["last_error"]) == 300
    assert 180 <= rows[0]["age_seconds"] <= 200


def test_stuck_boundaries_and_all(client, engine):
    add(engine, "OLD", 1, age="10 minutes 5 seconds")
    add(engine, "NEW", 2, age="9 minutes 50 seconds", attempts=4)
    add(engine, "MANY", 3, attempts=5)
    add(engine, "FAILED-OLD", 4, "FAILED", 9, "1 hour")
    add(engine, "SYNCED-OLD", 5, "SYNCED", 1, "1 hour")
    stuck = listing(client, "?status=stuck")
    assert {x["event_id"] for x in stuck} == {"OLD", "MANY"}
    assert [x["event_id"] for x in listing(client, "?status=all")][0] == "FAILED-OLD"
    assert {x["event_id"] for x in listing(client, "?status=all")} == {"OLD", "MANY", "FAILED-OLD"}
    assert [x["event_id"] for x in listing(client, "?status=all&limit=1")] == ["FAILED-OLD"]


def test_blocked_after_counts_later_unsynced_rows(client, engine):
    add(engine, "F", 1, "FAILED", error="no item")
    add(engine, "B", 2)
    add(engine, "C", 3, "FAILED")
    add(engine, "D", 4, "SYNCED")
    add(engine, "OTHER", 1, wo="WO-0001")
    by_id = {x["event_id"]: x["blocked_after"] for x in listing(client)}
    assert by_id == {"F": 2, "C": 0}


@pytest.mark.parametrize("query", ["?status=nope", "?limit=0", "?limit=201"])
def test_bad_query_is_refused(client, query):
    assert client.get(f"/v1/admin/erp-deliveries{query}", headers=OPS).status_code == 422


def test_retry_flips_failed_resets_attempts_keeps_id_and_audits(client, engine):
    add(engine, "E1", 1, "FAILED", 3, error=LONG_ERROR)
    r = client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS)
    assert r.status_code == 200 and r.json() == {"ok": True, "event_id": "E1", "status": "PENDING"}
    after = row(engine, "E1")
    assert (after["status"], after["attempts"], after["last_error"]) == (
        "PENDING", 0, LONG_ERROR)
    with engine.connect() as conn:
        audits = conn.execute(select(t.audit_log).where(
            t.audit_log.c.action == "erp.delivery_retry")).mappings().all()
    assert len(audits) == 1 and audits[0]["actor"] == "O-01"
    assert audits[0]["detail"]["event_id"] == "E1"
    assert audits[0]["detail"]["previous_error"] == "x" * 300


@pytest.mark.parametrize("status", ["PENDING", "SYNCED"])
def test_retry_of_other_statuses_gives_409_and_changes_nothing(client, engine, status):
    add(engine, "E1", 1, status, 2)
    r = client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS)
    assert r.status_code == 409 and r.json()["code"] == "ILLEGAL_STATE"
    assert row(engine, "E1")["attempts"] == 2
    with engine.connect() as conn:
        assert conn.execute(select(t.audit_log).where(
            t.audit_log.c.action == "erp.delivery_retry")).first() is None


def test_second_retry_gives_409_and_unknown_gives_404(client, engine):
    add(engine, "E1", 1, "FAILED")
    assert client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS).status_code == 200
    assert client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS).status_code == 409
    assert client.post("/v1/admin/erp-deliveries/NOPE/retry", headers=OPS).status_code == 404


@pytest.mark.parametrize("user,role", [("M-03", "manager"), ("T-17", "technician")])
def test_only_ops_may_use_it(client, engine, user, role):
    add(engine, "E1", 1, "FAILED")
    headers = auth(user, role)
    assert client.get("/v1/admin/erp-deliveries", headers=headers).status_code == 403
    assert client.post("/v1/admin/erp-deliveries/E1/retry", headers=headers).status_code == 403
    assert row(engine, "E1")["status"] == "FAILED"


def test_unauthenticated_is_refused(client):
    assert client.get("/v1/admin/erp-deliveries").status_code in (401, 403)
    assert client.post("/v1/admin/erp-deliveries/E1/retry").status_code in (401, 403)


def test_two_concurrent_retries_give_one_flip_and_one_409(client, engine):
    add(engine, "E1", 1, "FAILED")
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(
            lambda _: client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS).status_code,
            range(2)))
    assert codes == [200, 409]
    with engine.connect() as conn:
        n = conn.execute(select(t.audit_log).where(
            t.audit_log.c.action == "erp.delivery_retry")).all()
    assert len(n) == 1


def test_retried_row_is_delivered_by_the_worker_without_duplicates(client, engine):
    snap = snapshot()
    with engine.begin() as conn:
        conn.execute(insert(t.outbox).values(
            event_id=snap["event_id"], work_order_id="WO-4412", seq=1, kind="authorise",
            payload=snap, status="FAILED", attempts=3, last_error="item missing"))
    erp = FakeErpAdapter()
    deliver(engine, erp, snap["event_id"])
    assert not erp.records
    deliver_ok = client.post(f"/v1/admin/erp-deliveries/{snap['event_id']}/retry", headers=OPS)
    assert deliver_ok.status_code == 200
    assert deliver(engine, erp, snap["event_id"]).state == "SYNCED"
    count = len(erp.records)
    assert row(engine, snap["event_id"])["status"] == "SYNCED"
    with engine.begin() as conn:
        conn.execute(update(t.outbox).where(t.outbox.c.event_id == snap["event_id"]).values(
            status="FAILED"))
    assert client.post(f"/v1/admin/erp-deliveries/{snap['event_id']}/retry",
                       headers=OPS).status_code == 200
    assert deliver(engine, erp, snap["event_id"]).state == "SYNCED"
    assert len(erp.records) == count


def test_dashboard_counts_match_the_list(client, engine):
    add(engine, "F1", 1, "FAILED")
    add(engine, "F2", 2, "FAILED")
    add(engine, "S1", 3, age="11 minutes")
    add(engine, "S2", 4, attempts=5)
    add(engine, "OK", 5, age="2 minutes")
    ops = client.get("/v1/dashboard", headers=OPS).json()["ops"]
    assert ops["erp_failed"] == len(listing(client, "?status=failed")) == 2
    assert ops["erp_stuck"] == len(listing(client, "?status=stuck")) == 2


def test_the_retry_shows_in_the_activity_list_with_its_work_order(client, engine):
    add(engine, "E1", 1, "FAILED", error="no item")
    assert client.post("/v1/admin/erp-deliveries/E1/retry", headers=OPS).status_code == 200
    rows = client.get("/v1/admin/events?limit=5", headers=OPS).json()
    retry = [r for r in rows if r["event"] == "erp.delivery_retry"]
    assert len(retry) == 1 and retry[0]["work_order_id"] == "WO-4412"
    assert "no item" not in str(rows)
