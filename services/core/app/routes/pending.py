"""Routes from docs/api.md that are not built yet. They answer 501 so clients can see the shape.

Each one moves to its own module when it is built (approvals and receipts in M2).
"""
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/v1", tags=["not built yet"])


def _not_built(name: str):
    raise HTTPException(status_code=501, detail=f"{name} is not built yet")


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: str):
    _not_built("approve")


@router.post("/drafts/{draft_id}/confirm")
def confirm(draft_id: str):
    _not_built("confirm")


@router.get("/receipts/{operation_id}")
def receipt(operation_id: str):
    _not_built("receipt")
