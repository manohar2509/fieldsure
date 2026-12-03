"""Task routes for Cloud Tasks and Cloud Scheduler. Built in M2 and M4; each says so until then."""
from fastapi import APIRouter, Depends, HTTPException

from services.worker.deps import require_cloud_tasks

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(require_cloud_tasks)])


@router.post("/sync")
def sync():
    raise HTTPException(status_code=501, detail="sync not implemented yet")


@router.post("/report")
def report():
    raise HTTPException(status_code=501, detail="report not implemented yet")


@router.post("/reconcile")
def reconcile():
    raise HTTPException(status_code=501, detail="reconcile not implemented yet")
