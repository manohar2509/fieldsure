"""JWT roles (docs/api.md). Tokens carry the user id in `sub` and the role in `role`.

Browsers send the token in the Authorization header. Do not pass tokens in URLs: for the event
stream the web app reads SSE with fetch, which can set headers (EventSource cannot).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from services.core.domain.vocab import Role

ALGORITHM = "HS256"


@dataclass(frozen=True)
class AuthUser:
    id: str
    role: str


MIN_KEY_BYTES = 32  # RFC 7518: an HS256 key should be at least 256 bits


def _key(key: str | None = None) -> str:
    key = key or os.environ.get("JWT_SIGNING_KEY")
    if not key:
        raise RuntimeError("JWT_SIGNING_KEY is not set")
    if len(key.encode()) < MIN_KEY_BYTES:
        raise RuntimeError(f"JWT signing key must be at least {MIN_KEY_BYTES} bytes")
    return key


def issue_token(user_id: str, role: str, ttl_seconds: int = 3600, key: str | None = None) -> str:
    if role not in set(Role):
        raise ValueError(f"unknown role {role}")
    now = int(time.time())
    claims = {"sub": user_id, "role": role, "iat": now, "exp": now + ttl_seconds}
    return jwt.encode(claims, _key(key), algorithm=ALGORITHM)


def decode_token(token: str, key: str | None = None) -> AuthUser:
    """Raises jwt.InvalidTokenError for a bad, expired or unsigned token."""
    claims = jwt.decode(token, _key(key), algorithms=[ALGORITHM],
                        options={"require": ["exp", "sub"]})
    role = claims.get("role")
    if role not in set(Role):
        raise jwt.InvalidTokenError("unknown role")
    return AuthUser(id=claims["sub"], role=role)


def current_user(request: Request) -> AuthUser:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    try:
        return decode_token(token)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None


def require_role(*roles: str):
    def dependency(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Your role cannot do this")
        return user

    return dependency
