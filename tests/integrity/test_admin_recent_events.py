"""GET /v1/admin/events: the latest decisions for Ops, without the manager's note (change request 31)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed_dashboard
from services.core.db import tables as t

pytestmark = pytest.mark.integrity
KEY = "recent-events-key-0123456789-abcdefghijklmnop"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


@pytest.fixture(scope="module")
def rich(db_url, engine):
    with engine.begin() as c:
        seed_dashboard.reset_demo(c)
    return engine


@pytest.fixture()
def client(rich, db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with TestClient(create_app()) as c:
        yield c


def test_ops_gets_the_latest_decisions_newest_first_with_the_work_order(client):
    r = client.get("/v1/admin/events", headers=auth("O-01", "ops"))
    assert r.status_code == 200
    rows = r.json()
    assert rows and len(rows) <= 50
    assert [row["at"] for row in rows] == sorted((row["at"] for row in rows), reverse=True)
    decided = [row for row in rows if row["event"] == "approval.decided"]
    assert decided and all(row["work_order_id"].startswith("WO-") for row in decided)
    assert {row["decision"] for row in decided} <= {"approved", "rejected"}
    assert all(set(row) == {"event", "work_order_id", "correlation_id", "version", "decision", "at"}
               for row in rows)


def test_the_managers_note_never_reaches_ops(client, rich):
    with rich.connect() as c:
        notes = [
            n for n in c.execute(select(t.approvals.c.note)).scalars() if n and len(n) > 8
        ] + [
            d["reason"] for d in c.execute(select(t.audit_log.c.detail)).scalars()
            if isinstance(d, dict) and len(d.get("reason") or "") > 8
        ]
    assert notes
    body = client.get("/v1/admin/events?limit=200", headers=auth("O-01", "ops")).text
    assert not any(note in body for note in notes)


def test_the_limit_is_capped_and_other_events_stay_out(client):
    ops = auth("O-01", "ops")
    assert len(client.get("/v1/admin/events?limit=3", headers=ops).json()) == 3
    assert len(client.get("/v1/admin/events?limit=100000", headers=ops).json()) <= 200
    events = {row["event"] for row in client.get("/v1/admin/events?limit=200", headers=ops).json()}
    assert "agent.action" not in events and "latency.sample" not in events


@pytest.mark.parametrize("user,role", [("M-03", "manager"), ("T-17", "technician")])
def test_only_ops_may_read_it(client, user, role):
    assert client.get("/v1/admin/events", headers=auth(user, role)).status_code == 403
