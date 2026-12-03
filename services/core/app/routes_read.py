"""Read routes from docs/api.md: jobs and drafts. Read only; writes go through the tools."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection

from services.core.app.auth import AuthUser, current_user
from services.core.domain import store, tools, views
from services.core.domain.contracts import ToolError
from services.core.domain.results import DraftView, JobContext, JobSummary

router = APIRouter(prefix="/v1")


def get_conn(request: Request) -> Iterator[Connection]:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.connect() as conn:  # read only: closing the connection rolls it back
        yield conn


Conn = Annotated[Connection, Depends(get_conn)]
User = Annotated[AuthUser, Depends(current_user)]


def refuse(err: ToolError) -> JSONResponse:
    """Not assigned and not found look the same, so ids cannot be probed."""
    return JSONResponse(status_code=404, content=err.model_dump(mode="json"))


@router.get("/jobs", response_model=list[JobSummary])
def list_jobs(user: User, conn: Conn):
    actor = store.get_user(conn, user.id)
    if actor is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return views.list_jobs(conn, actor)


@router.get("/jobs/{work_order_id}", response_model=JobContext)
def get_job(work_order_id: str, user: User, conn: Conn):
    result = tools.get_job_context(conn, user.id, work_order_id)
    return refuse(result) if isinstance(result, ToolError) else result


@router.get("/drafts/{draft_id}", response_model=DraftView)
def get_draft(draft_id: str, user: User, conn: Conn):
    result = views.draft_view(conn, user.id, draft_id)
    return refuse(result) if isinstance(result, ToolError) else result
