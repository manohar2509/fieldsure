"""fieldsure-core entry point. Shapes follow docs/api.md. Routes not built yet return 501."""
import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from services.core.app.auth import AuthUser, current_user
from services.core.app.events_sse import EventHub


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = os.environ.get("DATABASE_URL")
    app.state.hub = None
    if url:
        app.state.hub = EventHub(url)
        await app.state.hub.start()
    try:
        yield
    finally:
        if app.state.hub:
            await app.state.hub.stop()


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

    @app.get("/v1/jobs")
    def list_jobs():
        _todo("list_jobs")

    @app.get("/v1/jobs/{wo}")
    def get_job(wo: str):
        _todo("get_job")

    @app.get("/v1/drafts/{draft_id}")
    def get_draft(draft_id: str):
        _todo("get_draft")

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
