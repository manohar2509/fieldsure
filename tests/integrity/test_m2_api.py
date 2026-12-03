"""Real HTTP authorization, approval persistence, tap fallback and receipt overlays."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import outbox
from services.core.domain.contracts import RequestApproval
from services.core.workflows import tools
from tests.integrity.test_m2_authorisation import draft_ready, prepare, request_for

pytestmark = pytest.mark.integrity
KEY = "m2-api-test-01234567890123456789abcdef"


def auth(actor, role):
    return {"Authorization": f"Bearer {issue_token(actor, role, key=KEY)}"}


@pytest.fixture()
def client(engine, db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as conn:
        seed.reset(conn)
    with TestClient(create_app()) as client:
        yield client


def test_approval_tap_and_receipt_http_roundtrip(client, engine):
    tech = auth("T-17", "technician")
    manager = auth("M-03", "manager")
    other = auth("T-22", "technician")
    with engine.begin() as conn:
        draft = draft_ready(conn)
        assert tools.request_approval(
            conn, "T-17", "WO-4412", request_for(draft, RequestApproval), PgFences(conn)
        ).ok
    body = {"version": draft.version, "hash": draft.canonical_hash, "decision": "approved"}
    url = f"/v1/drafts/{draft.draft_id}"
    assert client.get("/v1/approvals", headers=tech).status_code == 403
    assert client.post(url + "/approve", headers=tech, json=body).status_code == 403
    assert len(client.get("/v1/approvals", headers=manager).json()["items"]) == 1
    assert client.post(url + "/approve", headers=manager, json=body).status_code == 200
    assert client.post(url + "/approve", headers=manager, json=body).status_code == 200
    assert client.get("/v1/approvals", headers=manager).json()["items"] == []
    with engine.begin() as conn:
        prepare(conn, draft)
    card = client.get(url, headers=tech).json()
    assert (
        card["confirmation"]["state"] == "opened"
        and "repair" in card["confirmation"]["readback_text"]
    )
    assert card["lines"][0]["unit"] == "g" and card["lines"][0]["name"]
    confirm = {"version": 1, "hash": draft.canonical_hash}
    assert client.post(url + "/confirm", headers=other, json=confirm).status_code == 404
    response = client.post(url + "/confirm", headers=tech, json=confirm)
    assert response.status_code == 200, response.json()
    assert not response.json()["replayed"]
    assert client.post(url + "/confirm", headers=tech, json=confirm).json()["replayed"]
    receipt_url = "/v1/receipts/" + response.json()["receipt"]["operation_id"]
    assert client.get(receipt_url, headers=other).status_code == 404
    assert client.get(receipt_url, headers=tech).json()["erp"]["status"] == "PENDING"
    with engine.begin() as conn:
        conn.execute(update(outbox).values(status="SYNCED", erp_ref="ERP-123"))
    receipt = client.get(receipt_url, headers=tech).json()
    assert receipt["receipt"]["erp_status"] == receipt["erp"]["status"] == "SYNCED"
    assert receipt["erp"]["erp_ref"] == "ERP-123"
    with engine.connect() as conn:
        assert (
            conn.execute(select(outbox.c.payload)).scalar_one()["confirmation"]["channel"] == "tap"
        )


def test_invalid_body_and_role_have_http_codes(client):
    url = "/v1/drafts/not-a-uuid/approve"
    assert (
        client.post(url, headers=auth("M-03", "manager"), json={"version": "1"}).status_code == 422
    )
    assert (
        client.post(
            "/v1/drafts/no/confirm",
            headers=auth("M-03", "manager"),
            json={"version": 1, "hash": "0" * 64},
        ).status_code
        == 403
    )
