"""Real-Postgres integration tests for enterprise auth, sessions, profiles and admin user ops."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.domain.vocab import AuthProvider, Role, UserStatus
from services.core.platform.auth import VerifiedIdentity


class _FakeVerifier:
    def __init__(self, identities: dict[str, VerifiedIdentity]) -> None:
        self._identities = identities

    def verify_id_token(self, token: str) -> VerifiedIdentity:
        if token not in self._identities:
            raise ValueError("Invalid Google ID token")
        return self._identities[token]


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", "test-signing-key-with-at-least-32-bytes")
    monkeypatch.setenv("BOOTSTRAP_OPS_EMAILS", "chundurimanohar2509@gmail.com")
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "true")
    with engine.begin() as conn:
        seed.reset(conn)
    app = create_app()
    app.state.engine = engine
    app.state.hub = None
    app.state.identity_verifier = _FakeVerifier(
        {
            "tok-ops": VerifiedIdentity(
                provider=AuthProvider.GOOGLE.value,
                subject="google-sub-ops",
                email="chundurimanohar2509@gmail.com",
                email_verified=True,
                name="Manohar",
            ),
            "tok-unknown": VerifiedIdentity(
                provider=AuthProvider.GOOGLE.value,
                subject="google-sub-stranger",
                email="stranger@gmail.com",
                email_verified=True,
                name="Stranger",
            ),
            "tok-invited-tech": VerifiedIdentity(
                provider=AuthProvider.GOOGLE.value,
                subject="google-sub-tech-new",
                email="newtech@coolserv.in",
                email_verified=True,
                name="Kiran",
            ),
        }
    )
    return TestClient(app)


def test_bootstrap_ops_invite_tech_google_signin_and_session_rotation(client):
    # Unknown user cannot sign in via Google
    res = client.post("/v1/auth/google", json={"id_token": "tok-unknown"})
    assert res.status_code == 403

    # Bootstrap Ops signs in with Google -> auto-provisioned as Ops
    res = client.post("/v1/auth/google", json={"id_token": "tok-ops"})
    assert res.status_code == 200
    ops_data = res.json()
    assert ops_data["user"]["role"] == Role.OPS.value
    assert ops_data["user"]["email"] == "chundurimanohar2509@gmail.com"
    ops_token = ops_data["access_token"]

    # Ops invites a new technician with van V-17 and te-en language
    invite_res = client.post(
        "/v1/admin/users",
        headers={"Authorization": f"Bearer {ops_token}"},
        json={
            "email": "NewTech@CoolServ.in",
            "name": "Kiran",
            "role": "technician",
            "language": "te-en",
            "van_warehouse_id": "V-17",
            "depot_warehouse_id": "DEPOT-MADHAPUR",
        },
    )
    assert invite_res.status_code == 200
    invited = invite_res.json()
    assert invited["status"] == UserStatus.INVITED.value
    assert invited["email"] == "newtech@coolserv.in"
    assert invited["van_warehouse_id"] == "V-17"
    tech_id = invited["id"]

    # Invited technician signs in via Google -> activated & bound
    tech_login = client.post("/v1/auth/google", json={"id_token": "tok-invited-tech"})
    assert tech_login.status_code == 200
    tech_data = tech_login.json()
    assert tech_data["user"]["id"] == tech_id
    assert tech_data["user"]["status"] == UserStatus.ACTIVE.value
    tech_token = tech_data["access_token"]

    # Refresh cookie restores session and rotates refresh token
    refresh_res = client.post("/v1/auth/refresh")
    assert refresh_res.status_code == 200
    assert refresh_res.json()["user"]["id"] == tech_id

    # Technician updates own safe preference (language), cannot call Ops routes
    pref_res = client.post(
        "/v1/me/preferences",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={"language": "en", "phone": "+919000011111"},
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["language"] == "en"
    assert pref_res.json()["phone"] == "+919000011111"

    forbidden_res = client.get(
        "/v1/admin/users",
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert forbidden_res.status_code == 403

    # Email cannot be swapped after activation
    swap_res = client.post(
        f"/v1/admin/users/{tech_id}",
        headers={"Authorization": f"Bearer {ops_token}"},
        json={"email": "other@coolserv.in"},
    )
    assert swap_res.status_code == 409

    # Ops assigns open work order WO-4412 to the new technician
    assign_res = client.post(
        "/v1/admin/work-orders/WO-4412/assign",
        headers={"Authorization": f"Bearer {ops_token}"},
        json={"technician_id": tech_id},
    )
    assert assign_res.status_code == 200
    assert assign_res.json() == {"id": "WO-4412", "assigned_to": tech_id}

    # Ops disables the technician -> refresh session is revoked and Google login blocked
    disable_res = client.post(
        f"/v1/admin/users/{tech_id}",
        headers={"Authorization": f"Bearer {ops_token}"},
        json={"status": "disabled"},
    )
    assert disable_res.status_code == 200
    assert disable_res.json()["status"] == UserStatus.DISABLED.value

    assert client.post("/v1/auth/refresh").status_code == 401
    assert client.post("/v1/auth/google", json={"id_token": "tok-invited-tech"}).status_code == 403


def test_demo_login_flag_and_logout(client, monkeypatch):
    res = client.post("/v1/auth/demo", json={"user_id": "T-17"})
    assert res.status_code == 200
    assert res.json()["user"]["id"] == "T-17"

    assert client.post("/v1/auth/logout").status_code == 200
    assert client.post("/v1/auth/refresh").status_code == 401

    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "false")
    assert client.post("/v1/auth/demo", json={"user_id": "T-17"}).status_code == 404


def test_manager_cannot_access_ops_routes(client):
    mgr_token = issue_token("M-03", Role.MANAGER.value)
    res = client.get("/v1/admin/users", headers={"Authorization": f"Bearer {mgr_token}"})
    assert res.status_code == 403
