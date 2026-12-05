"""GET /v1/dashboard on real Postgres with the dashboard demo seed (change request 26)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed, seed_dashboard
from services.core.db import tables as t

pytestmark = pytest.mark.integrity
KEY = "dashboard-key-0123456789-abcdefghijklmnop"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


PRIYA, ANIL = auth("M-03", "manager"), auth("M-04", "manager")
OPS, TECH = auth("O-01", "ops"), auth("T-17", "technician")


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


def dash(client, headers):
    r = client.get("/v1/dashboard", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ---- manager ---------------------------------------------------------------

def test_manager_figures_for_priya(client):
    body = dash(client, PRIYA)
    m = body["manager"]
    assert body["role"] == "manager" and body["ops"] is None
    assert m["waiting"]["count"] == 3
    assert 780 <= m["waiting"]["oldest_seconds"] <= 900
    assert m["waiting"]["bands"] == {"under_5_min": 1, "from_5_to_15_min": 2, "over_15_min": 0}
    assert m["decided_24h"]["approved"] >= 1
    assert 120 <= m["median_decide_seconds_7d"] <= 480
    assert m["limit_paise"] == 5000000
    assert m["authorised_7d_paise"] == 760000
    assert {x["id"] for x in m["team"]} == {"T-17", "T-22", "T-31"}
    assert [r["serial_no"] for r in m["repeats"]] == ["LM-01"]
    assert m["history"][0]["decision"] in ("approved", "rejected")
    assert {"Need to see the job", "Over budget"} <= {h["note"] for h in m["history"]}


def test_manager_sees_only_mapped_technicians(client):
    priya, anil = dash(client, PRIYA)["manager"], dash(client, ANIL)["manager"]
    assert {x["id"] for x in anil["team"]} == {"T-33", "T-35", "T-37"}
    assert {x["id"] for x in priya["team"]} == {"T-17", "T-22", "T-31"}
    assert anil["waiting"]["count"] == 2 and anil["limit_paise"] == 2000000
    assert [r["serial_no"] for r in anil["repeats"]] == ["DC-02"]
    anil_orders = {h["work_order_id"] for h in anil["history"]}
    assert anil_orders.isdisjoint({h["work_order_id"] for h in priya["history"]})
    assert {h["technician_id"] for h in anil["history"]} <= {"T-33", "T-35", "T-37"}


def test_waiting_matches_the_approvals_queue(client):
    for headers, who in ((PRIYA, "M-03"), (ANIL, "M-04")):
        queue = client.get("/v1/approvals", headers=headers).json()["items"]
        assert len(queue) == dash(client, headers)["manager"]["waiting"]["count"], who
    # The rich drafts must open as real approval cards, for the hero repeat and the cap case.
    first = client.get("/v1/approvals", headers=PRIYA).json()["items"][0]
    assert first["work_order_id"] == "WO-4510"
    assert {r["rule"] for r in first["reasons"]} >= {"R06", "R08"}


def test_superseded_approval_is_not_counted_twice(rich):
    with rich.connect() as c:
        rows = c.execute(select(func.count()).select_from(t.approvals).where(
            t.approvals.c.superseded.is_(True))).scalar_one()
    assert rows == 2


# ---- ops -------------------------------------------------------------------

def test_ops_figures(client, rich):
    body = dash(client, OPS)
    o = body["ops"]
    assert body["role"] == "ops" and body["manager"] is None
    with rich.connect() as c:
        total = c.execute(select(func.count()).select_from(t.work_orders)).scalar_one()
    assert o["jobs_by_state"]["total"] == total == sum(
        v for k, v in o["jobs_by_state"].items() if k != "total")
    assert o["waiting_on_manager"]["count"] == 5
    assert (o["erp"]["pending"], o["erp"]["failed"]) == (2, 1)
    assert o["erp"]["failures"][0]["attempts"] == 5
    assert o["voice"]["open_sessions"] == 4 and o["voice"]["reconnects_24h"] == 5
    assert o["voice"]["reply_latency_24h"]["samples"] > 20
    assert 800 < o["voice"]["reply_latency_24h"]["p50_ms"] < 3000
    assert o["pool"]["count"] == 3
    assert sum(r["status"] == "out" for r in o["stock_risk"]) >= 2
    assert {r["serial_no"] for r in o["repeats"]} == {"DC-02", "LM-01"}
    assert o["cancellations_7d"]["count"] == 3 and o["cancellations_7d"]["credit_notes"] == 2
    assert {c["client_id"] for c in o["value_by_client_30d"]} == {"CL-01", "CL-02", "CL-03"}
    assert o["team_health"]["invited"] == 1 and o["team_health"]["disabled"] == 1
    assert len(o["technicians"]) == 6


def test_ops_gets_no_manager_content(client):
    raw = client.get("/v1/dashboard", headers=OPS).text
    for word in ("Need to see the job", "Over budget", "history", "decided_24h", '"note"',
                 "limit_paise", "total_paise"):
        assert word not in raw, word
    # The money of one request belongs to the manager, so Ops gets a null where Priya gets a sum.
    assert all(x["waiting_paise"] is None for x in dash(client, OPS)["ops"]["technicians"])
    assert any(x["waiting_paise"] for x in dash(client, PRIYA)["manager"]["team"])


# ---- role isolation ----------------------------------------------------------

def test_technician_is_refused(client):
    r = client.get("/v1/dashboard", headers=TECH)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"


def test_no_token_is_refused(client):
    assert client.get("/v1/dashboard").status_code in (401, 403)


def test_ops_still_cannot_read_the_approval_queue(client):
    assert client.get("/v1/approvals", headers=OPS).status_code == 403


# ---- the plain fixture --------------------------------------------------------

def test_empty_database_gives_zeros_and_nulls(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as client:
        m = dash(client, PRIYA)["manager"]
        assert m["waiting"] == {"count": 0, "oldest_seconds": None, "value_paise": 0,
                                "bands": {"under_5_min": 0, "from_5_to_15_min": 0,
                                          "over_15_min": 0}}
        assert m["median_decide_seconds_7d"] is None and m["history"] == []
        o = dash(client, OPS)["ops"]
        assert o["erp"]["oldest_pending_seconds"] is None and o["pool"]["oldest_seconds"] is None
        assert o["voice"]["reply_latency_24h"] == {"samples": 0, "p50_ms": None, "p90_ms": None}
        assert o["jobs_by_state"]["total"] == 3
