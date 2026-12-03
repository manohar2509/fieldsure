"""GET /v1/jobs and /v1/jobs/{wo}. Read only."""
from fastapi import APIRouter, HTTPException

from services.core.app.deps import Conn, CurrentUser, not_found
from services.core.db.repo import store
from services.core.domain.contracts import ToolError
from services.core.domain.results import JobContext, JobSummary
from services.core.workflows import tools, views

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


@router.get("", response_model=list[JobSummary])
def list_jobs(user: CurrentUser, conn: Conn):
    actor = store.get_user(conn, user.id)
    if actor is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return views.list_jobs(conn, actor)


@router.get("/{work_order_id}", response_model=JobContext)
def get_job(work_order_id: str, user: CurrentUser, conn: Conn):
    result = tools.get_job_context(conn, user.id, work_order_id)
    return not_found(result) if isinstance(result, ToolError) else result
