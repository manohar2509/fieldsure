"""Start and stop what the app owns: the check for who may call the task routes."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.worker.platform.gcp.oidc import GoogleOidcVerifier


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    audience = os.environ.get("TASKS_OIDC_AUDIENCE")
    invoker = os.environ.get("TASKS_INVOKER_EMAIL")
    app.state.verifier = GoogleOidcVerifier(audience, invoker) if audience and invoker else None
    yield
