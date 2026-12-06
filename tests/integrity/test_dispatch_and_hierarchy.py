"""Real-Postgres integration tests for work order dispatch, open-pool claim and manager scoping."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    RequestApproval,
    ToolContext,
)
from services.core.domain.vocab import Role
from services.core.workflows import tools


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", "test-signing-key-with-at-least-32-bytes")
    with engine.begin() as conn:
        seed.reset(conn)
    app = create_app()
    app.state.engine = engine
    app.state.hub = None
    return TestClient(app)


def test_open_pool_post_idempotency_and_atomic_claim(client):
    ops_hdr = {"Authorization": f"Bearer {issue_token('O-01', Role.OPS.value)}"}
    t17_hdr = {"Authorization": f"Bearer {issue_token('T-17', Role.TECHNICIAN.value)}"}
    t22_hdr = {"Authorization": f"Bearer {issue_token('T-22', Role.TECHNICIAN.value)}"}

    # Ops posts an unassigned work order with idempotency key
    payload = {
        "client_id": "CL-01",
        "serial_no": "VRF-02",
        "assigned_to": None,
        "priority": "urgent",
        "notes": "Chiller alarm on floor 3",
        "symptom": "Chiller alarm on floor 3, no cold air",
        "idempotency_key": "dispatch-req-001",
    }
    first = client.post("/v1/admin/work-orders", headers=ops_hdr, json=payload)
    assert first.status_code == 200, first.text
    wo = first.json()
    assert wo["assigned_to"] is None
    assert wo["priority"] == "urgent"
    wo_id = wo["work_order_id"]

    # Retry with same idempotency_key returns the exact same work order
    retry = client.post("/v1/admin/work-orders", headers=ops_hdr, json=payload)
    assert retry.status_code == 200
    assert retry.json()["work_order_id"] == wo_id

    # Ops lists every job with the part-waiting flag
    listing = client.get("/v1/admin/work-orders", headers=ops_hdr)
    assert listing.status_code == 200, listing.text
    rows = {r["work_order_id"]: r for r in listing.json()["work_orders"]}
    assert wo_id in rows and rows[wo_id]["waiting_for_part"] is False

    # Both technicians see it in /v1/jobs/available, but cannot open its context before claiming
    avail = client.get("/v1/jobs/available", headers=t17_hdr)
    assert avail.status_code == 200
    assert any(j["work_order_id"] == wo_id for j in avail.json())
    assert client.get(f"/v1/jobs/{wo_id}", headers=t17_hdr).status_code == 404

    # T-17 claims it -> succeeds; retry by T-17 is idempotent 200; T-22 gets 409 ALREADY_CLAIMED
    win = client.post(f"/v1/jobs/{wo_id}/claim", headers=t17_hdr)
    assert win.status_code == 200
    assert win.json()["assigned_to"] == "T-17"
    assert client.post(f"/v1/jobs/{wo_id}/claim", headers=t17_hdr).status_code == 200
    lose = client.post(f"/v1/jobs/{wo_id}/claim", headers=t22_hdr)
    assert lose.status_code == 409

    # Now T-17 can read job context
    assert client.get(f"/v1/jobs/{wo_id}", headers=t17_hdr).status_code == 200


def test_version_fenced_reassignment_and_active_draft_guard(client, engine):
    ops_hdr = {"Authorization": f"Bearer {issue_token('O-01', Role.OPS.value)}"}
    t22_hdr = {"Authorization": f"Bearer {issue_token('T-22', Role.TECHNICIAN.value)}"}

    # Start a draft on WO-4412 (assigned to T-17)
    with engine.begin() as conn:
        fences = PgFences(conn)
        sid = "s-disp"
        sessions.open_session(conn, "T-17", sid)
        ctx = tools.get_job_context(conn, "T-17", "WO-4412")
        assert not hasattr(ctx, "code")
        patched = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(session_id=sid, turn_id=0),
                add=[DraftLine(part_id="RF-410A", qty=1000, warehouse_id="V-17")],
            ),
            fences,
        )
        assert not hasattr(patched, "code")

    # Stale expected_version returns 409
    stale = client.post(
        "/v1/admin/work-orders/WO-4412/assign",
        headers=ops_hdr,
        json={"technician_id": "T-22", "expected_version": 99},
    )
    assert stale.status_code == 409

    # Active draft blocks reassignment unless supersede_draft=true
    blocked = client.post(
        "/v1/admin/work-orders/WO-4412/assign",
        headers=ops_hdr,
        json={"technician_id": "T-22", "expected_version": 1},
    )
    assert blocked.status_code == 409

    # With supersede_draft=true, reassignment succeeds, bumps version, and T-22 sees the job
    ok = client.post(
        "/v1/admin/work-orders/WO-4412/assign",
        headers=ops_hdr,
        json={"technician_id": "T-22", "expected_version": 1, "supersede_draft": True},
    )
    assert ok.status_code == 200
    assert ok.json()["assigned_to"] == "T-22"
    assert ok.json()["version"] == 2
    assert any(j["work_order_id"] == "WO-4412" for j in client.get("/v1/jobs", headers=t22_hdr).json())


def test_manager_hierarchy_and_approval_limit_scoping(client, engine):
    ops_hdr = {"Authorization": f"Bearer {issue_token('O-01', Role.OPS.value)}"}
    m03_hdr = {"Authorization": f"Bearer {issue_token('M-03', Role.MANAGER.value)}"}

    # Invite a second manager M-04 with a low Rs 1,000 approval limit
    m04 = client.post(
        "/v1/admin/users",
        headers=ops_hdr,
        json={
            "email": "m04@coolserv.in",
            "name": "Vikram",
            "role": "manager",
            "approval_limit_paise": 100000,
        },
    ).json()
    m04_hdr = {"Authorization": f"Bearer {issue_token(m04['id'], Role.MANAGER.value)}"}

    # Request approval on WO-4412 (T-17 reports to M-03 in seed)
    with engine.begin() as conn:
        fences = PgFences(conn)
        sid = "s-mgr"
        sessions.open_session(conn, "T-17", sid)
        patched = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(session_id=sid, turn_id=0),
                add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")],
            ),
            fences,
        )
        req = tools.request_approval(
            conn,
            "T-17",
            "WO-4412",
            RequestApproval(
                ctx=ToolContext(
                    session_id=sid,
                    turn_id=0,
                    draft_id=patched.draft_id,
                    expected_version=patched.version,
                ),
            ),
            fences,
        )
        assert not hasattr(req, "code")

    # Ops cannot view /v1/approvals; M-03 sees it; M-04 does NOT see T-17's approval
    assert client.get("/v1/approvals", headers=ops_hdr).status_code == 403
    m03_items = client.get("/v1/approvals", headers=m03_hdr).json()["items"]
    assert any(item["draft_id"] == patched.draft_id for item in m03_items)
    m04_items = client.get("/v1/approvals", headers=m04_hdr).json()["items"]
    assert not any(item["draft_id"] == patched.draft_id for item in m04_items)

    # Reassign T-17 to M-04 -> now M-04 sees it, but M-04's approval_limit_paise blocks Rs 6,400
    re_mgr = client.post(
        "/v1/admin/users/T-17",
        headers=ops_hdr,
        json={"manager_id": m04["id"]},
    )
    assert re_mgr.status_code == 200
    m04_items_after = client.get("/v1/approvals", headers=m04_hdr).json()["items"]
    assert any(item["draft_id"] == patched.draft_id for item in m04_items_after)

    approve_over = client.post(
        f"/v1/drafts/{patched.draft_id}/approve",
        headers=m04_hdr,
        json={
            "version": req.version,
            "hash": req.canonical_hash,
            "decision": "approved",
        },
    )
    assert approve_over.status_code == 403


def test_ops_and_managers_can_list_jobs_when_the_open_pool_has_unassigned_work(client):
    ops_hdr = {"Authorization": f"Bearer {issue_token('O-01', Role.OPS.value)}"}
    t17_hdr = {"Authorization": f"Bearer {issue_token('T-17', Role.TECHNICIAN.value)}"}
    posted = client.post("/v1/admin/work-orders", headers=ops_hdr, json={
        "client_id": "CL-01", "serial_no": "VRF-02", "assigned_to": None, "priority": "urgent",
        "notes": "Open pool job", "symptom": "Open pool job symptom", "idempotency_key": "list-jobs-001"})
    assert posted.status_code == 200, posted.text

    ops_list = client.get("/v1/jobs", headers=ops_hdr)
    assert ops_list.status_code == 200, ops_list.text
    unassigned = [j for j in ops_list.json() if j["assigned_to"] is None]
    assert [j["work_order_id"] for j in unassigned] == [posted.json()["work_order_id"]]

    mgr_hdr = {"Authorization": f"Bearer {issue_token('M-03', Role.MANAGER.value)}"}
    assert client.get("/v1/jobs", headers=mgr_hdr).status_code == 200

    # A technician still sees only the work assigned to them, never the open pool.
    mine = client.get("/v1/jobs", headers=t17_hdr)
    assert mine.status_code == 200
    assert all(j["assigned_to"] == "T-17" for j in mine.json())
