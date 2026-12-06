"""Start and stop what the app owns: the database engine and the event listener."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.core.app.events_sse import EventHub
from services.core.db.engine import make_engine
from services.core.platform.email import make_email_notifier
from services.core.platform.gcp.google_auth import GoogleIdTokenVerifier
from services.core.platform.gcp.photos import make_photo_store
from services.core.platform.gcp.stock import make_stock_refresher


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    url = os.environ.get("DATABASE_URL")
    google_client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    app.state.engine = None
    app.state.hub = None
    app.state.email_notifier = make_email_notifier()
    app.state.identity_verifier = (
        GoogleIdTokenVerifier(google_client_id) if google_client_id else None
    )
    app.state.stock_refresher = make_stock_refresher()
    app.state.photo_store = make_photo_store()
    if url:
        app.state.engine = make_engine(url)
        app.state.hub = EventHub(url)
        await app.state.hub.start()
    try:
        yield
    finally:
        if app.state.hub:
            await app.state.hub.stop()
        if app.state.engine:
            app.state.engine.dispose()
