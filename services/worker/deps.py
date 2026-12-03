"""Shared FastAPI dependencies: who is calling a task route."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from services.worker.platform.oidc import InvalidIdToken, OidcVerifier


def get_verifier(request: Request) -> OidcVerifier:
    verifier = request.app.state.verifier
    if verifier is None:
        raise HTTPException(status_code=503, detail="Task authentication is not configured")
    return verifier


Verifier = Annotated[OidcVerifier, Depends(get_verifier)]


def require_cloud_tasks(request: Request, verifier: Verifier) -> str:
    """Accept only a Google ID token from the Cloud Tasks invoker. Returns the caller's email."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    try:
        return verifier.verify(token)
    except InvalidIdToken:
        raise HTTPException(status_code=401, detail="Invalid ID token") from None
