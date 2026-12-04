"""Real-Postgres integration tests for work-order conversation turns and route access."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import turns
from services.core.domain.vocab import Role


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", "test-signing-key-with-at-least-32-bytes")
    with engine.begin() as conn:
        seed.reset(conn)
    app = create_app()
    app.state.engine = engine
    app.state.hub = None
    return TestClient(app)


def test_work_order_turns_persist_and_enforce_assignment(client, engine):
    with engine.begin() as conn:
        turns.record_turn(
            conn,
            work_order_id="WO-4412",
            actor_id="T-17",
            speaker="user",
            text="R410A 2 kg kavali",
        )
        turns.record_turn(
            conn,
            work_order_id="WO-4412",
            actor_id="T-17",
            speaker="model",
            text="Sare, 2 kg R410A add chesanu.",
        )

    t17_hdr = {"Authorization": f"Bearer {issue_token('T-17', Role.TECHNICIAN.value)}"}
    t22_hdr = {"Authorization": f"Bearer {issue_token('T-22', Role.TECHNICIAN.value)}"}

    ok = client.get("/v1/jobs/WO-4412/turns", headers=t17_hdr)
    assert ok.status_code == 200
    items = ok.json()
    assert len(items) == 2
    assert items[0]["speaker"] == "user"
    assert items[0]["text"] == "R410A 2 kg kavali"
    assert items[1]["speaker"] == "model"

    # Unassigned technician cannot read another technician's conversation turns
    denied = client.get("/v1/jobs/WO-4412/turns", headers=t22_hdr)
    assert denied.status_code == 404
