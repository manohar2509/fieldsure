"""GET /v1/events: server-sent events for the three screens."""
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from services.core.app.deps import CurrentUser, Hub

router = APIRouter(prefix="/v1/events", tags=["events"])


@router.get("")
async def events(user: CurrentUser, hub: Hub):
    return StreamingResponse(
        hub.stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
