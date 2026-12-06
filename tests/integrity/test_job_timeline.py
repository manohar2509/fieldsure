"""The job timeline on real Postgres (change request 38): sources, roles, customer filter."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.tables import audit_log, outbox
from services.core.domain.vocab import OutboxStatus
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity
KEY = "job-timeline-key-0123456789-abcdefghijkl"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH, OTHER = auth("T-17", "technician"), auth("T-22", "technician")
MANAGER, OPS = auth("M-03", "manager"), auth("O-01", "ops")
URL = "/v1/jobs/WO-4412/timeline"


@pytest.fixture()
def client(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as c:
        yield c


def kinds(reply):
    return [e["kind"] for e in reply.json()["entries"]]


def test_a_new_job_has_one_created_entry(client):
    reply = client.get(URL, headers=OPS)
    assert reply.status_code == 200
    assert kinds(reply) == ["created"] and reply.json()["truncated"] is False


def test_authorised_job_shows_the_whole_chain_in_order(client, engine):
    op, _, _ = _authorise(engine)
    es = client.get(URL, headers=MANAGER).json()["entries"]
    got = [e["kind"] for e in es]
    for kind in ("created", "draft_proposed", "approval_requested", "approved", "read_back",
                 "confirmed", "visit_authorised", "erp_pending"):
        assert kind in got, got
    assert [e["at"] for e in es] == sorted(e["at"] for e in es)
    receipt = next(e for e in es if e["kind"] == "visit_authorised")
    assert receipt["refs"] == [f"Receipt {op}"]
    assert next(e for e in es if e["kind"] == "approved")["actor_name"]


def test_synced_and_failed_deliveries_appear_with_erp_documents(client, engine):
    op, _, _ = _authorise(engine)
    dispatcher.deliver(engine, FakeErpAdapter(), f"{op}:authorise")
    es = client.get(URL, headers=OPS).json()["entries"]
    synced = [e for e in es if e["kind"] == "erp_synced"]
    assert synced and synced[0]["refs"]
    with engine.begin() as conn:
        conn.execute(outbox.update().where(outbox.c.event_id == f"{op}:authorise").values(
            status=OutboxStatus.FAILED, synced_at=None, last_error="ERP said no"))
    failed = [e for e in client.get(URL, headers=OPS).json()["entries"]
              if e["kind"] == "erp_failed"]
    assert failed[0]["error"] == "ERP said no"


def test_roles_see_the_right_fields(client, engine):
    _authorise(engine)
    with engine.begin() as conn:
        conn.execute(outbox.update().values(status=OutboxStatus.FAILED, synced_at=None,
                                            last_error="SECRET-ERP-TEXT"))
    ops = client.get(URL, headers=OPS).text
    mgr = client.get(URL, headers=MANAGER).text
    tech = client.get(URL, headers=TECH).text
    assert "SECRET-ERP-TEXT" in ops and "SECRET-ERP-TEXT" in mgr
    assert "SECRET-ERP-TEXT" not in tech
    ops_approved = next(e for e in json.loads(ops)["entries"] if e["kind"] == "approved")
    assert ops_approved["actor_name"] is None and ops_approved["note"] is None
    mgr_approved = next(e for e in json.loads(mgr)["entries"] if e["kind"] == "approved")
    assert mgr_approved["actor_name"]


def test_another_technician_gets_404_for_both_audiences(client):
    for audience in ("internal", "customer"):
        assert client.get(URL, params={"audience": audience}, headers=OTHER).status_code == 404
    assert client.get("/v1/jobs/WO-NOPE/timeline", headers=OPS).status_code == 404
    assert client.get(URL).status_code in (401, 403)


def test_customer_audience_leaks_nothing_internal(client, engine):
    op, _, _ = _authorise(engine)
    dispatcher.deliver(engine, FakeErpAdapter(), f"{op}:authorise")
    with engine.begin() as conn:
        conn.execute(outbox.update().values(last_error="LEAK-ERROR"))
    for who in (OPS, MANAGER, TECH):
        reply = client.get(URL, params={"audience": "customer"}, headers=who)
        assert reply.status_code == 200
        body = reply.text
        for leak in ("LEAK-ERROR", "Receipt", "T-17", "M-03", "Priya"):
            assert leak not in body, leak
        for e in reply.json()["entries"]:
            assert e["note"] is None and e["error"] is None and e["actor_name"] is None
        assert set(kinds(reply)) <= {"created", "scheduled", "visit_authorised", "completed",
                                     "invoice"}


def test_limit_keeps_the_newest_and_flags_truncation(client, engine):
    _authorise(engine)
    reply = client.get(URL, params={"limit": 2}, headers=OPS)
    assert len(reply.json()["entries"]) == 2 and reply.json()["truncated"] is True
    assert client.get(URL, params={"limit": 0}, headers=OPS).status_code == 422
    assert client.get(URL, params={"limit": 201}, headers=OPS).status_code == 422
    assert client.get(URL, params={"audience": "x"}, headers=OPS).status_code == 422


def test_reading_writes_nothing(client, engine):
    _authorise(engine)
    with engine.begin() as conn:
        before = (conn.execute(select(func.count()).select_from(audit_log)).scalar_one(),
                  conn.execute(select(func.count()).select_from(outbox)).scalar_one())
    client.get(URL, headers=OPS)
    client.get(URL, params={"audience": "customer"}, headers=TECH)
    with engine.begin() as conn:
        assert before == (conn.execute(select(func.count()).select_from(audit_log)).scalar_one(),
                          conn.execute(select(func.count()).select_from(outbox)).scalar_one())
