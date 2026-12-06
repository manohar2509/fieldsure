"""Authentication and personal preference routes."""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from services.core.app.auth import issue_token
from services.core.app.deps import Conn, CurrentUser
from services.core.db.repo import auth as auth_repo
from services.core.workflows import auth as auth_wf

router = APIRouter(tags=["auth"])

REFRESH_COOKIE_NAME = "fieldsure_refresh"


class GoogleLoginRequest(BaseModel):
    id_token: str


class DemoLoginRequest(BaseModel):
    user_id: str


class PreferencesUpdateRequest(BaseModel):
    language: str | None = None
    phone: str | None = None


def _require_engine(request: Request):
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return engine


def _cookie_secure(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").lower()
    return request.url.scheme == "https" or forwarded == "https"


def _set_refresh_cookie(request: Request, response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_token,
        max_age=auth_wf.REFRESH_TOKEN_TTL_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
        path="/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/v1/auth")


def _auth_payload(account: dict[str, Any]) -> dict[str, Any]:
    token = issue_token(
        str(account["id"]),
        str(account["role"]),
        ttl_seconds=auth_wf.ACCESS_TOKEN_TTL_SECONDS,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": auth_wf.ACCESS_TOKEN_TTL_SECONDS,
        "user": account,
    }


@router.get("/v1/auth/config")
def auth_config() -> dict[str, Any]:
    return {
        "google_client_id": os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip() or None,
        "demo_login_enabled": auth_wf.demo_login_enabled(),
    }


@router.post("/v1/auth/google")
def google_login(body: GoogleLoginRequest, request: Request, response: Response):
    engine = _require_engine(request)
    verifier = getattr(request.app.state, "identity_verifier", None)
    try:
        identity = auth_wf.verify_google_identity(verifier, body.id_token)
        with engine.begin() as conn:
            account, raw_refresh = auth_wf.login_verified_google(conn, identity)
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    _set_refresh_cookie(request, response, raw_refresh)
    return _auth_payload(account)


@router.post("/v1/auth/demo")
def demo_login(body: DemoLoginRequest, request: Request, response: Response):
    engine = _require_engine(request)
    try:
        with engine.begin() as conn:
            account, raw_refresh = auth_wf.login_demo(conn, body.user_id)
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    _set_refresh_cookie(request, response, raw_refresh)
    return _auth_payload(account)


@router.post("/v1/auth/refresh")
def refresh(request: Request, response: Response):
    engine = _require_engine(request)
    raw_cookie = request.cookies.get(REFRESH_COOKIE_NAME)
    try:
        with engine.begin() as conn:
            account, new_refresh = auth_wf.refresh_user_session(conn, raw_cookie)
    except auth_wf.AuthError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    _set_refresh_cookie(request, response, new_refresh)
    return _auth_payload(account)


@router.post("/v1/auth/logout")
def logout(request: Request, response: Response):
    engine = _require_engine(request)
    raw_cookie = request.cookies.get(REFRESH_COOKIE_NAME)
    with engine.begin() as conn:
        auth_wf.logout_user_session(conn, raw_cookie)
    _clear_refresh_cookie(response)
    return {"ok": True}


@router.get("/v1/auth/me")
def me(conn: Conn, user: CurrentUser):
    account = auth_repo.get_profile_account(conn, user.id)
    if account is None:
        raise HTTPException(status_code=404, detail="User not found")
    return account


@router.post("/v1/me/preferences")
def update_preferences(body: PreferencesUpdateRequest, request: Request, user: CurrentUser):
    engine = _require_engine(request)
    try:
        with engine.begin() as conn:
            return auth_wf.update_my_preferences(
                conn, user.id, language=body.language, phone=body.phone
            )
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
