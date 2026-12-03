"""GET /v1/events: server-sent events for the three screens."""

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from services.core.app.deps import CurrentUser, Hub
from services.core.workflows import event_access

router = APIRouter(prefix="/v1/events", tags=["events"])


@router.get("")
async def events(user: CurrentUser, hub: Hub, request: Request):
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    def check(payload: dict) -> bool:
        # A short new transaction for each event observes assignment and role changes.
        with engine.connect() as conn:
            return event_access.can_receive(conn, user.id, payload)

    async def visible(payload: dict) -> bool:
        # Sync SQLAlchemy must never block the shared event/audio loop.
        return await asyncio.to_thread(check, payload)

    return StreamingResponse(
        hub.stream(visible),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
