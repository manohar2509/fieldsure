"""fieldsure-core entry point. Shapes follow docs/api.md. Routes not built yet return 501."""
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from services.core.app.auth import AuthUser, current_user
from services.core.app.events_sse import EventHub
from services.core.app.routes_read import router as read_router
from services.core.db.engine import make_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = os.environ.get("DATABASE_URL")
    app.state.hub = None
    app.state.engine = None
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


def _todo(name: str):
    raise HTTPException(status_code=501, detail=f"{name} not implemented yet")


def create_app() -> FastAPI:
    app = FastAPI(title="fieldsure-core", lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "service": "core"}

    @app.get("/v1/events")
    async def events(user: Annotated[AuthUser, Depends(current_user)]):
        hub = app.state.hub
        if hub is None:
            raise HTTPException(status_code=503, detail="Event stream is not available")
        return StreamingResponse(
            hub.stream(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    app.include_router(read_router)

    @app.post("/v1/drafts/{draft_id}/approve")
    def approve(draft_id: str):
        _todo("approve")

    @app.post("/v1/drafts/{draft_id}/confirm")
    def confirm(draft_id: str):
        _todo("confirm")

    @app.get("/v1/receipts/{operation_id}")
    def receipt(operation_id: str):
        _todo("receipt")

    return app


app = create_app()
