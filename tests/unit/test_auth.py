import time
from typing import Annotated

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from services.core.app.auth import (
    AuthUser,
    current_user,
    decode_token,
    issue_token,
    require_role,
)

KEY = "unit-test-key-0123456789-abcdefghijkl"


def test_round_trip():
    token = issue_token("T-17", "technician", key=KEY)
    assert decode_token(token, key=KEY) == AuthUser("T-17", "technician")


def test_short_signing_key_is_refused():
    with pytest.raises(RuntimeError):
        issue_token("T-17", "technician", key="too-short")


def test_unknown_role_cannot_be_issued():
    with pytest.raises(ValueError):
        issue_token("X-1", "admin", key=KEY)


@pytest.mark.parametrize("bad", [
    lambda: issue_token("T-17", "technician", ttl_seconds=-5, key=KEY),            # expired
    lambda: issue_token("T-17", "technician", key="another-key-0123456789-abcdefghijklmn"),                  # wrong key
    lambda: jwt.encode({"sub": "T-17", "role": "root", "exp": time.time() + 60}, KEY, "HS256"),
    lambda: jwt.encode({"role": "ops", "exp": time.time() + 60}, KEY, "HS256"),    # no subject
    lambda: jwt.encode({"sub": "T-17", "role": "ops"}, KEY, "HS256"),              # no expiry
    lambda: jwt.encode({"sub": "T-17", "role": "ops", "exp": time.time() + 60}, None, "none"),
])
def test_bad_tokens_are_rejected(bad):
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(bad(), key=KEY)


def make_app():
    app = FastAPI()

    @app.get("/me")
    def me(user: Annotated[AuthUser, Depends(current_user)]):
        return {"id": user.id, "role": user.role}

    @app.post("/approve")
    def approve(user: Annotated[AuthUser, Depends(require_role("manager"))]):
        return {"by": user.id}

    return TestClient(app)


@pytest.fixture(autouse=True)
def signing_key(monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)


def bearer(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role)}"}


def test_dependency_accepts_a_good_token():
    r = make_app().get("/me", headers=bearer("T-17", "technician"))
    assert r.status_code == 200 and r.json() == {"id": "T-17", "role": "technician"}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer nope"}])
def test_missing_or_bad_header_is_401(headers):
    assert make_app().get("/me", headers=headers).status_code == 401


def test_role_check_is_403_for_the_wrong_role():
    c = make_app()
    assert c.post("/approve", headers=bearer("M-03", "manager")).status_code == 200
    assert c.post("/approve", headers=bearer("T-17", "technician")).status_code == 403
    assert c.post("/approve").status_code == 401
