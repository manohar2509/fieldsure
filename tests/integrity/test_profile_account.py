"""`GET /v1/auth/me` carries names for the profile page (change request 26)."""
import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed

pytestmark = pytest.mark.integrity
KEY = "profile-account-key-0123456789-abcdefghij"


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


@pytest.fixture()
def client(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as c:
        yield c


def me(client, user, role):
    r = client.get("/v1/auth/me", headers=auth(user, role))
    assert r.status_code == 200
    return r.json()


def test_technician_gets_manager_and_warehouse_names(client):
    body = me(client, "T-17", "technician")
    assert body["manager_name"] == "Priya"
    assert body["van_warehouse_name"] == "Van 17"
    assert body["depot_warehouse_name"] == "Madhapur depot"
    assert body["phone"] == "+91 00000 00017"
    assert "team" not in body


def test_technician_without_a_van_has_a_null_van_name(client):
    body = me(client, "T-22", "technician")
    assert body["van_warehouse_id"] is None and body["van_warehouse_name"] is None
    assert body["depot_warehouse_name"] == "Madhapur depot"


def test_manager_gets_only_the_mapped_team(client, engine):
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE technician_profiles SET manager_id = NULL WHERE user_id = 'T-22'")
    body = me(client, "M-03", "manager")
    assert body["team"] == [{"id": "T-17", "name": "Ravi"}]
    assert body["approval_limit_paise"] == 5000000
    assert "manager_name" not in body


def test_ops_reply_has_none_of_the_new_fields(client):
    body = me(client, "O-01", "ops")
    for key in ("team", "manager_name", "van_warehouse_name", "depot_warehouse_name"):
        assert key not in body
