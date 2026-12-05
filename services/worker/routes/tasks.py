"""Task routes for Cloud Tasks and Cloud Scheduler. Built in M2 and M4; each says so until then."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from services.core.db.repo import bus
from services.core.domain.events import Event
from services.core.domain.vocab import OutboxStatus
from services.worker.deps import require_cloud_tasks
from services.worker.erp.base import ErpRejected, ErpUnavailable
from services.worker.outbox.dispatcher import deliver, pending_events
from services.worker.reports.service_report import build_service_report
from services.worker.stock.mirror import UnknownWorkOrder, stock_for_job

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(require_cloud_tasks)])


class SyncBody(BaseModel):
    event_id: str = Field(min_length=1, max_length=256)


class ReportBody(BaseModel):
    work_order_id: str = Field(min_length=1, max_length=64)


@router.post("/stock-refresh")
def stock_refresh(request: Request, body: ReportBody | None = None):
    if request.app.state.engine is None:
        raise HTTPException(status_code=503, detail="Worker database is not configured")
    if body is None:
        raise HTTPException(status_code=422, detail="work_order_id is required")
    try:
        with request.app.state.engine.begin() as conn:
            snapshot = stock_for_job(conn, request.app.state.erp, body.work_order_id)
    except UnknownWorkOrder:
        raise HTTPException(status_code=404, detail="work order not found") from None
    except ErpUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except ErpRejected as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return {
        "from_mirror": snapshot.from_mirror,
        "stock": [
            {
                "warehouse_id": level.warehouse_id,
                "part_id": level.part_id,
                "actual_qty": level.actual_qty,
                "reserved_qty": level.reserved_qty,
            }
            for level in snapshot.levels
        ],
    }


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
def report(request: Request, body: ReportBody | None = None):
    if request.app.state.engine is None:
        raise HTTPException(status_code=503, detail="Worker database is not configured")
    if body is None:
        raise HTTPException(status_code=422, detail="work_order_id is required")
    with request.app.state.engine.begin() as conn:
        built = build_service_report(conn, body.work_order_id)
        if built is None:
            raise HTTPException(status_code=404, detail="work order not found")
        bus.publish(
            conn,
            Event.REPORT_READY,
            work_order_id=body.work_order_id,
            correlation_id=body.work_order_id,
            data={"work_order_id": body.work_order_id, "net_paise": built["net_paise"]},
        )
    return {"ok": True, "report": built}


@router.post("/reconcile")
def reconcile(request: Request):
    if request.app.state.engine is None:
        raise HTTPException(status_code=503, detail="Worker database is not configured")
    with request.app.state.engine.begin() as conn:
        event_ids = pending_events(conn, limit=100)
    synced = 0
    pending = 0
    failed = 0
    for event_id in event_ids:
        res = deliver(request.app.state.engine, request.app.state.erp, event_id)
        if res.state == OutboxStatus.SYNCED:
            synced += 1
        elif res.state == OutboxStatus.FAILED:
            failed += 1
        else:
            pending += 1
    return {
        "ok": True,
        "checked": len(event_ids),
        "synced": synced,
        "pending": pending,
        "failed": failed,
    }
