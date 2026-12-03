"""The browser's approval, read-back and receipt calls against real PostgreSQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import inventory, operations, parts
from services.core.domain.contracts import DraftLine, PrepareConfirmation, RequestApproval
from services.core.workflows import tools
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity
KEY = "m2-http-flow-test-only-signing-key-123456789"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH = auth("T-17", "technician")
MANAGER = auth("M-03", "manager")
OTHER = auth("T-22", "technician")


@pytest.fixture()
def browser(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "http-flow")
        draft = patch(
            conn,
            PgFences(conn),
            session="http-flow",
            add=[
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            ],
        )
        assert draft.ok
        request = RequestApproval(ctx=ctx(draft.draft_id, draft.version, session="http-flow"))
        assert tools.request_approval(conn, "T-17", "WO-4412", request, PgFences(conn)).ok
    with TestClient(create_app()) as client:
        yield client, draft


def test_browser_exact_approval_readback_tap_and_receipt(browser, engine):
    client, draft = browser
    items = client.get("/v1/approvals", headers=MANAGER).json()["items"]
    card = next(item for item in items if item["draft_id"] == draft.draft_id)
    assert card["total_paise"] == 640000
    assert card["canonical_hash"] == draft.canonical_hash
    assert card["caps"]["client_cap_paise"] == 800000
    assert all(line["name"] and line["unit"] in {"pc", "g"} for line in card["lines"])
    binding = {"version": card["version"], "hash": card["canonical_hash"]}
    decision = client.post(
        f"/v1/drafts/{draft.draft_id}/approve",
        headers=MANAGER,
        json={**binding, "decision": "approved", "note": "Review wiring"},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["phase"] == "APPROVED"
    with engine.begin() as conn:
        request = PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version, session="http-flow"))
        prompt = tools.prepare_confirmation(conn, "T-17", "WO-4412", request, PgFences(conn))
        assert prompt.ok
    view = client.get(f"/v1/drafts/{draft.draft_id}", headers=TECH).json()
    assert view["confirmation"]["readback_text"] == prompt.readback_text
    assert view["confirmation"]["state"] == "opened"
    assert view["confirmation"]["canonical_hash"] == binding["hash"]
    first = client.post(f"/v1/drafts/{draft.draft_id}/confirm", headers=TECH, json=binding)
    assert first.status_code == 200, first.text
    assert first.json()["replayed"] is False
    replay = client.post(f"/v1/drafts/{draft.draft_id}/confirm", headers=TECH, json=binding)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    operation_id = first.json()["receipt"]["operation_id"]
    receipt = client.get(f"/v1/receipts/{operation_id}", headers=TECH).json()
    assert receipt["outcome"] == "REPAIR_AUTHORISED"
    assert receipt["erp"]["status"] == "PENDING"
    assert receipt["receipt"]["total_paise"] == 640000
    assert client.get(f"/v1/receipts/{operation_id}", headers=OTHER).status_code == 404
    with engine.connect() as conn:
        assert (
            conn.execute(
                select(func.count())
                .select_from(operations)
                .where(operations.c.draft_id == draft.draft_id)
            ).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                select(inventory.c.reserved).where(
                    inventory.c.part_id == "RF-410A", inventory.c.warehouse_id == "V-17"
                )
            ).scalar_one()
            == 2000
        )


def test_browser_stale_card_refused_without_approval_or_stock_change(browser, engine):
    client, draft = browser
    with engine.begin() as conn:
        changed = patch(
            conn,
            PgFences(conn),
            session="http-flow",
            draft_id=draft.draft_id,
            version=draft.version,
            set_qty={"RF-410A": 1000},
        )
        assert changed.version == draft.version + 1
    old = {"version": draft.version, "hash": draft.canonical_hash}
    response = client.post(
        f"/v1/drafts/{draft.draft_id}/approve",
        headers=MANAGER,
        json={**old, "decision": "approved"},
    )
    assert response.status_code == 409 and response.json()["code"] == "STALE_VERSION"
    assert client.get("/v1/approvals", headers=TECH).status_code == 403
    response = client.post(
        f"/v1/drafts/{draft.draft_id}/approve", headers=TECH, json={**old, "decision": "approved"}
    )
    assert response.status_code == 403 and response.json()["code"] == "FORBIDDEN"
    response = client.post(f"/v1/drafts/{draft.draft_id}/confirm", headers=TECH, json=old)
    assert response.status_code == 409 and response.json()["code"] == "STALE_VERSION"


def test_pending_card_keeps_bound_prices_when_authoritative_rate_changes(browser, engine):
    client, draft = browser
    with engine.begin() as conn:
        conn.execute(update(parts).where(parts.c.id == "RF-410A").values(unit_price_paise=321))
    card = next(
        item
        for item in client.get("/v1/approvals", headers=MANAGER).json()["items"]
        if item["draft_id"] == draft.draft_id
    )
    assert card["total_paise"] == 640000
    assert sum(line["amount_paise"] for line in card["lines"]) == card["total_paise"]
    response = client.post(
        f"/v1/drafts/{draft.draft_id}/approve",
        headers=MANAGER,
        json={"version": card["version"], "hash": card["canonical_hash"], "decision": "approved"},
    )
    assert response.status_code == 409 and response.json()["code"] == "APPROVAL_MISMATCH"
