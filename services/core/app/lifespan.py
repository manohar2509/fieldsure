"""Start and stop what the app owns: the database engine and the event listener."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.core.app.events_sse import EventHub
from services.core.db.engine import make_engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    url = os.environ.get("DATABASE_URL")
    app.state.engine = None
    app.state.hub = None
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
