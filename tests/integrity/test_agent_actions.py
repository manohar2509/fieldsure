"""Agent action rows on real Postgres: one audit_log row per step, in the same transaction as the
change, served by role (change request 24)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import actions, sessions
from services.core.db.repo.actions import Kind, Outcome
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import audit_log
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
)
from services.core.workflows import tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity
KEY = "agent-actions-key-0123456789-abcdefghij"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH, OTHER = auth("T-17", "technician"), auth("T-22", "technician")
MANAGER, OPS = auth("M-03", "manager"), auth("O-01", "ops")


@pytest.fixture()
def client(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as c:
        yield c


def add(conn, kind=Kind.HEARD, summary="x", **kw):
    return actions.record(conn, work_order_id="WO-4412", actor="T-17", kind=kind,
                          summary=summary, **kw)


def test_rows_come_back_in_order_with_the_refusal_in_plain_words(conn):
    add(conn, Kind.HEARD, "Heard: teen kilo gas")
    add(conn, Kind.TOOL_CALL, "Asked to add 3 kg R410A")
    add(conn, Kind.DECISION, "Refused", outcome=Outcome.REFUSED, code=ErrorCode.INSUFFICIENT_STOCK)
    rows = actions.for_work_order(conn, "WO-4412")
    assert [r["kind"] for r in rows] == ["heard", "tool_call", "decision"]
    assert rows[2]["outcome"] == "refused" and rows[2]["code"] == "INSUFFICIENT_STOCK"
    assert rows[2]["reason"] == "there is not enough stock"
    assert rows[0]["reason"] is None


def test_rows_are_per_work_order(conn):
    add(conn)
    actions.record(conn, work_order_id="WO-4420", actor="T-22", kind=Kind.HEARD, summary="y")
    assert [r["summary"] for r in actions.for_work_order(conn, "WO-4420")] == ["y"]


def test_a_rolled_back_change_leaves_no_row(engine):
    count = select(func.count()).select_from(audit_log)
    with engine.connect() as c:
        before = c.execute(count).scalar_one()
    with engine.connect() as c:
        tx = c.begin()
        add(c)
        tx.rollback()
    with engine.connect() as c:
        assert c.execute(count).scalar_one() == before


def test_a_long_summary_is_cut(conn):
    add(conn, summary="w" * 1000)
    assert len(actions.for_work_order(conn, "WO-4412")[-1]["summary"]) == actions.MAX_SUMMARY


def seeded(client, engine):
    with engine.begin() as c:
        add(c, Kind.HEARD, "Heard: do sensor")
        add(c, Kind.HUMAN, "Asked the manager to approve")


def test_the_assigned_technician_reads_the_timeline(client, engine):
    seeded(client, engine)
    r = client.get("/v1/jobs/WO-4412/actions", headers=TECH)
    assert r.status_code == 200
    assert [x["kind"] for x in r.json()] == ["heard", "human"]


def test_another_technician_gets_the_same_404_as_an_unknown_job(client, engine):
    seeded(client, engine)
    other = client.get("/v1/jobs/WO-4412/actions", headers=OTHER)
    missing = client.get("/v1/jobs/WO-0000/actions", headers=OTHER)
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json() and other.json()["code"] == "NOT_ASSIGNED"


def test_manager_and_ops_read_any_job_and_see_the_same_rows(client, engine):
    seeded(client, engine)
    rows = {name: client.get("/v1/jobs/WO-4412/actions", headers=h).json()
            for name, h in (("m", MANAGER), ("o", OPS), ("t", TECH))}
    assert rows["m"] == rows["o"] == rows["t"] and len(rows["o"]) == 2


def test_no_token_is_refused(client):
    assert client.get("/v1/jobs/WO-4412/actions").status_code in (401, 403)


@pytest.fixture()
def flow(client, engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "act-flow")
        draft = patch(conn, PgFences(conn), session="act-flow", add=[
            DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
            DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")])
        assert draft.ok
        request = RequestApproval(ctx=ctx(draft.draft_id, draft.version, session="act-flow"))
        assert tools.request_approval(conn, "T-17", "WO-4412", request, PgFences(conn)).ok
    return client, draft


def timeline(client, headers=TECH):
    return client.get("/v1/jobs/WO-4412/actions", headers=headers).json()


def test_a_whole_transaction_leaves_every_step_in_order(flow, engine):
    client, draft = flow
    binding = {"version": draft.version, "hash": draft.canonical_hash}
    assert client.post(f"/v1/drafts/{draft.draft_id}/approve", headers=MANAGER,
                       json={**binding, "decision": "approved"}).status_code == 200
    with engine.begin() as conn:
        request = PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version, session="act-flow"))
        assert tools.prepare_confirmation(conn, "T-17", "WO-4412", request, PgFences(conn)).ok
    assert client.post(f"/v1/drafts/{draft.draft_id}/confirm", headers=TECH,
                       json=binding).status_code == 200
    rows = timeline(client)
    steps = [(r["kind"], r["outcome"]) for r in rows]
    assert steps == [("decision", "allowed"), ("human", "info"), ("human", "info"),
                     ("confirmation", "info"), ("confirmation", "info"), ("commit", "allowed")]
    assert "approved" in rows[2]["summary"] and "Saved" in rows[5]["summary"]
    assert [r["seq"] for r in rows] == sorted(r["seq"] for r in rows)
    assert timeline(client, OPS) == timeline(client, MANAGER) == rows
    assert client.get("/v1/jobs/WO-4412/actions", headers=OTHER).status_code == 404


def test_a_refused_save_is_a_row_with_the_reason(flow, engine):
    client, draft = flow
    with engine.begin() as conn:
        assert patch(conn, PgFences(conn), session="act-flow", draft_id=draft.draft_id,
                     version=draft.version, set_qty={"RF-410A": 1000}).ok
    stale = {"version": draft.version, "hash": draft.canonical_hash}
    assert client.post(f"/v1/drafts/{draft.draft_id}/confirm", headers=TECH,
                       json=stale).status_code == 409
    refused = [r for r in timeline(client) if r["outcome"] == "refused"]
    assert refused and refused[-1]["code"] == "STALE_VERSION"
    assert refused[-1]["reason"] == "the order had changed since the agent last looked"


def test_no_row_holds_secrets_or_contact_details(flow):
    client, draft = flow
    text = str(timeline(client)).lower()
    for word in ("token", "password", "@", "bearer", "phone"):
        assert word not in text
