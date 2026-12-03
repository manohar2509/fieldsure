"""Task routes for Cloud Tasks and Cloud Scheduler. Built in M2 and M4; each says so until then."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from services.worker.deps import require_cloud_tasks
from services.worker.outbox.dispatcher import deliver

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(require_cloud_tasks)])


class SyncBody(BaseModel):
    event_id: str = Field(min_length=1, max_length=256)


@router.post("/sync")
def sync(request: Request, body: SyncBody | None = None):
    if request.app.state.engine is None:
        raise HTTPException(status_code=503, detail="Worker database is not configured")
    if body is None:
        raise HTTPException(status_code=422, detail="event_id is required")
    result = deliver(request.app.state.engine, request.app.state.erp, body.event_id)
    if result.retry_seconds:
        # A non-2xx response delegates exponential retry to Cloud Tasks. The local poller
        # independently recovers pending rows after a process restart.
        raise HTTPException(status_code=503, detail=result.state,
                            headers={"Retry-After": str(result.retry_seconds)})
    return {"ok": True, "event_id": result.event_id, "status": result.state}


@router.post("/report")
def report():
    raise HTTPException(status_code=501, detail="report not implemented yet")


@router.post("/reconcile")
def reconcile():
    raise HTTPException(status_code=501, detail="reconcile not implemented yet")
