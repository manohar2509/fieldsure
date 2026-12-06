"""Real-Postgres integration tests for enterprise auth, sessions, profiles and admin user ops."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.domain.vocab import AuthProvider, Role, UserStatus
from services.core.platform.auth import VerifiedIdentity

pytestmark = pytest.mark.integrity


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
    monkeypatch.setenv("BOOTSTRAP_OPS_EMAILS", "ops.owner@example.com")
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
                email="ops.owner@example.com",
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
    assert ops_data["user"]["email"] == "ops.owner@example.com"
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
    assert assign_res.json()["work_order_id"] == "WO-4412"
    assert assign_res.json()["assigned_to"] == tech_id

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


class _FakeMailer:
    def __init__(self, result=True):
        self.calls = []
        self.result = result

    def send_invite(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _invite(client, mailer):
    client.app.state.email_notifier = mailer
    headers = {"Authorization": f"Bearer {issue_token('O-01', Role.OPS.value)}"}
    response = client.post("/v1/admin/users", headers=headers, json={
        "email": "invited@example.com", "name": "Kiran", "role": "technician",
    })
    assert response.status_code == 200, response.text
    return headers, response.json()


@pytest.mark.parametrize("result,status", [(True, "accepted"), (False, "failed"),
                                            (TimeoutError(), "unknown")])
def test_invite_outcome_and_manual_resend(client, engine, result, status, monkeypatch):
    from datetime import timedelta

    from sqlalchemy import update

    from services.core.db import tables as t
    from services.core.db.repo.auth import invitation_clock

    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.com")
    mailer = _FakeMailer(result)
    headers, invited = _invite(client, mailer)
    assert invited["invite_email_status"] == status
    assert invited["invite_email_sent"] is (status == "accepted")
    assert mailer.calls[0]["login_url"] == "https://app.example.com/login?email=invited%40example.com"
    endpoint = f"/v1/admin/users/{invited['id']}/resend-invite"
    throttled = client.post(endpoint, headers=headers)
    assert throttled.status_code == 429
    assert 1 <= int(throttled.headers["Retry-After"]) <= 60
    assert len(mailer.calls) == 1
    with engine.begin() as conn:
        conn.execute(update(t.audit_log).where(t.audit_log.c.action == "invite_email_attempt")
                     .values(at=invitation_clock(conn) - timedelta(seconds=61)))
    resent = client.post(endpoint, headers=headers)
    assert resent.status_code == 200
    assert resent.json() == {"user_id": invited["id"], "invite_email_sent": status == "accepted",
                             "invite_email_status": status}
    assert len(mailer.calls) == 2
    accounts = client.get("/v1/admin/users", headers=headers).json()["users"]
    assert [u["id"] for u in accounts if u["email"] == "invited@example.com"] == [invited["id"]]


def test_resend_role_and_eligibility_checks(client, engine):
    from sqlalchemy import update

    from services.core.db import tables as t

    mailer = _FakeMailer()
    headers, invited = _invite(client, mailer)
    endpoint = f"/v1/admin/users/{invited['id']}/resend-invite"
    for uid, role in [("T-17", Role.TECHNICIAN), ("M-03", Role.MANAGER)]:
        assert client.post(endpoint, headers={
            "Authorization": f"Bearer {issue_token(uid, role.value)}"
        }).status_code == 403
    assert client.post(endpoint).status_code == 401
    assert client.post("/v1/admin/users/missing/resend-invite", headers=headers).status_code == 404
    for status in ["disabled", "active"]:
        with engine.begin() as conn:
            conn.execute(update(t.users).where(t.users.c.id == invited["id"]).values(status=status))
        assert client.post(endpoint, headers=headers).status_code == 409
    assert len(mailer.calls) == 1


def test_disabled_mailer_account_is_preserved(client):
    from services.core.platform.email import NoopEmailNotifier
    headers, invited = _invite(client, NoopEmailNotifier())
    assert invited["invite_email_status"] == "disabled"
    assert invited["invite_email_sent"] is False
    assert invited["status"] == "invited"
    duplicate = client.post("/v1/admin/users", headers=headers, json={
        "email": "invited@example.com", "name": "Kiran", "role": "technician",
    })
    assert duplicate.status_code == 409


def test_concurrent_resend_reservations_serialize(engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import func, select

    from services.core.db import tables as t
    from services.core.workflows.auth import (
        InvitationCooldown,
        invite_user,
        reserve_invitation_email,
    )

    with engine.begin() as conn:
        seed.reset(conn)
        account = invite_user(conn, invited_by="O-01", email="parallel@example.com",
                              name="Parallel", role="technician")
    barrier = Barrier(2)

    def reserve():
        barrier.wait(timeout=5)
        try:
            with engine.begin() as conn:
                reserve_invitation_email(conn, user_id=account["id"], actor="O-01")
            return "reserved"
        except InvitationCooldown:
            return "throttled"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: reserve(), range(2)))
    assert sorted(results) == ["reserved", "throttled"]
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(t.audit_log).where(
            t.audit_log.c.action == "invite_email_attempt"
        )).scalar_one() == 1


def test_result_audit_failure_does_not_hide_created_account(client, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    from services.core.db.repo import audit

    def fail_result(*args, **kwargs):
        raise SQLAlchemyError("database temporarily unavailable")
    monkeypatch.setattr(audit, "record", fail_result)
    headers, invited = _invite(client, _FakeMailer())
    assert invited["invite_email_status"] == "accepted"
    assert client.post(f"/v1/admin/users/{invited['id']}/resend-invite",
                       headers=headers).status_code == 429


def test_concurrent_refresh_consumes_old_token_only_once(engine):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from datetime import UTC, datetime, timedelta
    from threading import Event

    from sqlalchemy import select

    from services.core.db import tables as t
    from services.core.db.repo import auth as auth_repo

    expires = datetime.now(UTC) + timedelta(days=1)
    with engine.begin() as conn:
        seed.reset(conn)
        auth_repo.create_refresh_session(conn, user_id="T-17", token_hash="old",
                                         expires_at=expires)
    started = Event()

    def competing_rotation():
        started.set()
        with engine.begin() as conn:
            return auth_repo.rotate_refresh_session(
                conn, old_token_hash="old", new_token_hash="second", new_expires_at=expires,
            )

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as conn:
            assert auth_repo.rotate_refresh_session(
                conn, old_token_hash="old", new_token_hash="first", new_expires_at=expires,
            ) == "T-17"
            pending = pool.submit(competing_rotation)
            assert started.wait(5)
            with pytest.raises(TimeoutError):
                pending.result(timeout=0.15)
        assert pending.result(timeout=5) is None
    with engine.connect() as conn:
        rows = conn.execute(select(t.refresh_sessions)).mappings().all()
        assert len(rows) == 2
        assert [row["token_hash"] for row in rows if row["revoked_at"] is None] == ["first"]
        assert "second" not in [row["token_hash"] for row in rows]


def test_google_identity_verification_does_not_hold_database_connection(client):
    app = client.app
    original = app.state.identity_verifier

    class CheckedVerifier:
        def verify_id_token(self, token):
            assert app.state.engine.pool.checkedout() == 0
            return original.verify_id_token(token)

    app.state.identity_verifier = CheckedVerifier()
    assert client.post("/v1/auth/google", json={"id_token": "tok-ops"}).status_code == 200
    assert client.post("/v1/auth/google", json={"id_token": "invalid"}).status_code == 401
    assert app.state.engine.pool.checkedout() == 0
