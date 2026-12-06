"""Job detail fields on a work order (CR36): create, edit, who sees what, report."""
from __future__ import annotations

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.tables import audit_log, drafts, work_orders
from services.core.domain.contracts import DraftLine, RequestApproval
from services.core.domain.vocab import Role
from services.core.workflows import status, tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity

PHONE = "+91 555 010 7777"
FIELDS = {
    "symptom": "Indoor unit leaks water onto the false ceiling",
    "site_name": "Block C, level 2",
    "site_address": "Plot 9, Road 2, Hyderabad",
    "contact_name": "Test Contact",
    "contact_phone": PHONE,
    "scheduled_from": "2026-12-08T04:00:00+00:00",
    "scheduled_to": "2026-12-08T08:00:00+00:00",
}


def _hdr(user_id: str, role: Role) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user_id, role.value)}"}



class _Headers:
    """Tokens are signed lazily, after the fixture has set the signing key."""

    @property
    def OPS(self):  # noqa: N802
        return _hdr("O-01", Role.OPS)

    @property
    def MGR(self):  # noqa: N802
        return _hdr("M-03", Role.MANAGER)

    @property
    def TECH(self):  # noqa: N802
        return _hdr("T-17", Role.TECHNICIAN)


H = _Headers()


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", "test-signing-key-with-at-least-32-bytes")
    with engine.begin() as conn:
        seed.reset(conn)
    app = create_app()
    app.state.engine = engine
    app.state.hub = None
    return TestClient(app)


def _create(client, **over):
    body = {"client_id": "CL-01", "serial_no": "VRF-05", "assigned_to": "T-17", **FIELDS, **over}
    return client.post("/v1/admin/work-orders", headers=H.OPS, json=body)


def test_create_stores_the_fields_and_computes_the_sla(client):
    res = _create(client, priority="urgent")
    assert res.status_code == 200, res.text
    wo = res.json()
    for name in ("symptom", "site_name", "site_address", "contact_name", "contact_phone"):
        assert wo[name] == FIELDS[name]
    assert wo["details_version"] == 1
    made = datetime.fromisoformat(wo["created_at"])
    due = datetime.fromisoformat(wo["sla_due_at"])
    assert (due - made).total_seconds() == 4 * 3600


def test_create_refuses_bad_details_and_never_echoes_the_phone(client):
    assert _create(client, symptom=None).status_code == 422
    assert _create(client, symptom="oops").status_code == 422
    assert _create(client, symptom="x" * 501).status_code == 422
    assert _create(client, site_name="s" * 201).status_code == 422
    assert _create(client, scheduled_from=FIELDS["scheduled_to"],
                   scheduled_to=FIELDS["scheduled_from"]).status_code == 422
    bad = _create(client, contact_phone="call me 555")
    assert bad.status_code == 422 and "call me" not in bad.text


def test_optional_fields_may_be_left_out(client):
    res = client.post("/v1/admin/work-orders", headers=H.OPS, json={
        "client_id": "CL-01", "serial_no": "VRF-05", "symptom": "Only the complaint is known"})
    assert res.status_code == 200, res.text
    assert res.json()["site_name"] is None and res.json()["scheduled_from"] is None


def test_replay_with_other_fields_returns_the_existing_job_unchanged(client):
    first = _create(client, idempotency_key="k-detail-1").json()
    again = _create(client, idempotency_key="k-detail-1", symptom="A different complaint").json()
    assert again["work_order_id"] == first["work_order_id"]
    assert again["symptom"] == FIELDS["symptom"]


def test_only_ops_creates_and_edits(client):
    body = {"client_id": "CL-01", "serial_no": "VRF-05", **FIELDS}
    for hdr in (H.MGR, H.TECH):
        assert client.post("/v1/admin/work-orders", headers=hdr, json=body).status_code == 403
        res = client.post("/v1/admin/work-orders/WO-4412/details", headers=hdr,
                          json={"expected_version": 1, "site_name": "Elsewhere"})
        assert res.status_code == 403


def test_edit_is_fenced_and_leaves_the_work_order_version_alone(client, engine):
    wo = _create(client).json()
    wid = wo["work_order_id"]
    edit = client.post(f"/v1/admin/work-orders/{wid}/details", headers=H.OPS,
                       json={"expected_version": 1, "site_name": "Block D", "contact_name": None})
    assert edit.status_code == 200, edit.text
    out = edit.json()
    assert out["site_name"] == "Block D" and out["contact_name"] is None
    assert out["symptom"] == FIELDS["symptom"]  # fields not sent stay
    assert out["details_version"] == 2 and out["version"] == wo["version"]

    stale = client.post(f"/v1/admin/work-orders/{wid}/details", headers=H.OPS,
                        json={"expected_version": 1, "site_name": "Block E"})
    assert stale.status_code == 409
    with engine.connect() as c:
        row = c.execute(select(work_orders.c.site_name).where(work_orders.c.id == wid)).scalar()
    assert row == "Block D"


def test_edit_refuses_a_closed_job_bad_values_and_clearing_the_symptom(client):
    done = client.post("/v1/admin/work-orders/WO-4301/details", headers=H.OPS,
                       json={"expected_version": 1, "site_name": "Anywhere"})
    assert done.status_code == 409
    wid = _create(client).json()["work_order_id"]
    url = f"/v1/admin/work-orders/{wid}/details"
    assert client.post(url, headers=H.OPS, json={"expected_version": 1,
                                               "symptom": None}).status_code == 422
    assert client.post(url, headers=H.OPS, json={"expected_version": 1,
                                               "contact_phone": "abc"}).status_code == 422
    # A schedule that only becomes wrong in combination with the stored value is refused too.
    assert client.post(url, headers=H.OPS, json={
        "expected_version": 1, "scheduled_to": "2026-12-01T00:00:00+00:00"}).status_code == 422
    assert client.post("/v1/admin/work-orders/WO-9999/details", headers=H.OPS,
                       json={"expected_version": 1, "site_name": "x"}).status_code == 404


def test_the_audit_row_names_fields_and_never_holds_values(client, engine):
    wid = _create(client).json()["work_order_id"]
    client.post(f"/v1/admin/work-orders/{wid}/details", headers=H.OPS,
                json={"expected_version": 1, "contact_phone": "+91 555 010 8888"})
    with engine.connect() as c:
        rows = c.execute(select(audit_log.c.detail).where(
            audit_log.c.action == "work_order.details_edit")).scalars().all()
        everything = json.dumps(c.execute(select(audit_log.c.detail)).scalars().all())
    assert rows == [{"work_order_id": wid, "fields": ["contact_phone"], "details_version": 2}]
    assert "555 010" not in everything


def test_an_edit_does_not_void_a_draft_or_an_approval(conn, fences):
    from services.core.workflows import dispatch as dispatch_wf

    d = patch(conn, fences, add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                                 DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    sent = tools.request_approval(conn, "T-17", "WO-4412",
                                  RequestApproval(ctx=ctx(d.draft_id, d.version)), fences)
    assert sent.ok
    before = conn.execute(select(drafts.c.status, drafts.c.version, drafts.c.canonical_hash)
                          .where(drafts.c.id == d.draft_id)).one()
    wo_before = conn.execute(select(work_orders.c.version).where(
        work_orders.c.id == "WO-4412")).scalar()
    dispatch_wf.edit_details(conn, actor_id="O-01", work_order_id="WO-4412",
                             expected_version=1, fields={"site_name": "Moved to Block F"})
    after = conn.execute(select(drafts.c.status, drafts.c.version, drafts.c.canonical_hash)
                         .where(drafts.c.id == d.draft_id)).one()
    assert tuple(after) == tuple(before)
    assert conn.execute(select(work_orders.c.version).where(
        work_orders.c.id == "WO-4412")).scalar() == wo_before

    # The manager's card now shows the symptom and site, and the draft is still waiting.
    card = status.pending(conn, "M-03")
    item = next(i for i in card.items if i.work_order_id == "WO-4412")
    assert item.symptom and item.site_name == "Moved to Block F"


def test_who_sees_the_contact(client):
    wid = _create(client).json()["work_order_id"]
    mine = {j["work_order_id"]: j for j in client.get("/v1/jobs", headers=H.TECH).json()}
    assert mine[wid]["contact_phone"] == PHONE and mine[wid]["symptom"] == FIELDS["symptom"]
    assert mine[wid]["sla_due_at"] and mine[wid]["priority"] == "normal"

    # The job context is what the agent reads: symptom and site yes, the contact never.
    ctx_json = client.get(f"/v1/jobs/{wid}", headers=H.TECH).json()
    assert ctx_json["symptom"] == FIELDS["symptom"] and ctx_json["site_name"]
    assert PHONE not in json.dumps(ctx_json) and "Test Contact" not in json.dumps(ctx_json)

    # A pool job shows no contact to technicians who have not claimed it.
    pool = _create(client, assigned_to=None).json()["work_order_id"]
    avail = client.get("/v1/jobs/available", headers=_hdr("T-22", Role.TECHNICIAN)).json()
    row = next(j for j in avail if j["work_order_id"] == pool)
    assert row["contact_phone"] is None and row["contact_name"] is None and row["symptom"]


def test_the_report_carries_symptom_site_and_window(client):
    wid = _create(client).json()["work_order_id"]
    rep = client.get(f"/v1/reports/{wid}", headers=H.TECH)
    assert rep.status_code == 200, rep.text
    body = rep.json()
    assert body["symptom"] == FIELDS["symptom"] and body["site_name"] == FIELDS["site_name"]
    assert body["scheduled_from"].startswith("2026-12-08T04:00")
    assert PHONE not in json.dumps(body)
    pdf = client.get(f"/v1/reports/{wid}?format=pdf", headers=H.TECH)
    assert b"Complaint: Indoor unit leaks" in pdf.content
    assert b"555 010" not in pdf.content


def test_the_seed_jobs_have_a_symptom(conn):
    rows = conn.execute(select(work_orders.c.symptom, work_orders.c.contact_phone)).all()
    assert rows and all(r.symptom and r.contact_phone.startswith("+91 555") for r in rows)
