"""GET /v1/jobs, /v1/jobs/available, POST /v1/jobs/{wo}/claim and GET /v1/jobs/{wo}."""
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from services.core.app.deps import Conn, CurrentUser, not_found
from services.core.app.routes.pending import respond
from services.core.db.repo import actions as actions_repo
from services.core.db.repo import dispatch as dispatch_repo
from services.core.db.repo import store
from services.core.db.repo import turns as turns_repo
from services.core.domain.contracts import (
    ConfirmPickup,
    ErrorCode,
    Model,
    ToolContext,
    ToolError,
)
from services.core.domain.results import JobContext, JobSummary, PickupResult, RateCardItem
from services.core.domain.timeline import DEFAULT_LIMIT, MAX_LIMIT, Audience, JobTimeline
from services.core.domain.vocab import Role
from services.core.platform.stock import StockRefreshError
from services.core.workflows import dispatch as dispatch_wf
from services.core.workflows import timeline as timeline_wf
from services.core.workflows import tools, views

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


@router.get("", response_model=list[JobSummary])
def list_jobs(user: CurrentUser, conn: Conn):
    actor = store.get_user(conn, user.id)
    if actor is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return views.list_jobs(conn, actor)


@router.get("/available")
def list_available_jobs(user: CurrentUser, conn: Conn) -> list[dict[str, Any]]:
    if user.role != Role.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can view claimable jobs")
    return dispatch_repo.list_available_work_orders(conn)


@router.get("/rate-cards", response_model=list[RateCardItem])
def list_rate_cards(user: CurrentUser, conn: Conn) -> list[RateCardItem]:
    """Active service/labour rate cards (change request 42)."""
    _ = user
    return store.load_rate_cards(conn)


@router.post("/{work_order_id}/claim")
def claim_job(work_order_id: str, request: Request, user: CurrentUser) -> dict[str, Any]:
    if user.role != Role.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can claim jobs")
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as write_conn:
            return dispatch_wf.claim_work_order(
                write_conn, work_order_id=work_order_id, technician_id=user.id
            )
    except dispatch_wf.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None


class PickupBody(Model):
    expected_work_order_version: int = Field(gt=0, strict=True)


@router.post("/{work_order_id}/pickup", response_model=PickupResult)
def pickup(work_order_id: str, body: PickupBody, request: Request, user: CurrentUser):
    """Tap: the technician has collected the reserved depot parts. No draft is changed."""
    if user.role != Role.TECHNICIAN:
        raise HTTPException(status_code=403, detail="Only technicians can collect parts")
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    ask = ConfirmPickup(
        ctx=ToolContext(session_id="tap", turn_id=0),
        expected_work_order_version=body.expected_work_order_version,
    )
    with engine.begin() as write_conn:
        result = tools.confirm_pickup(write_conn, user.id, work_order_id, ask, None)
    return respond(result)


@router.get("/{work_order_id}/turns")
def get_job_turns(work_order_id: str, user: CurrentUser, conn: Conn) -> list[dict[str, Any]]:
    actor = store.get_user(conn, user.id)
    wo = store.get_work_order(conn, work_order_id)
    if not store.can_access(actor, wo):
        return not_found(
            ToolError(code=ErrorCode.NOT_ASSIGNED, message="This job is not assigned to you")
        )  # type: ignore[return-value]
    return turns_repo.recent_turns(conn, work_order_id, limit=20)


@router.get("/{work_order_id}/actions")
def get_job_actions(work_order_id: str, user: CurrentUser, conn: Conn) -> list[dict[str, Any]]:
    actor = store.get_user(conn, user.id)
    wo = store.get_work_order(conn, work_order_id)
    if not store.can_access(actor, wo):
        return not_found(
            ToolError(code=ErrorCode.NOT_ASSIGNED, message="This job is not assigned to you")
        )  # type: ignore[return-value]
    return actions_repo.for_work_order(conn, work_order_id)


@router.get("/{work_order_id}/timeline", response_model=JobTimeline)
def get_job_timeline(
    work_order_id: str, user: CurrentUser, conn: Conn,
    audience: Audience = Audience.INTERNAL,
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
):
    result = timeline_wf.job_timeline(conn, user.id, work_order_id, audience, limit)
    if isinstance(result, ToolError):
        return not_found(result)
    return result


@router.get("/{work_order_id}", response_model=JobContext)
def get_job(work_order_id: str, request: Request, user: CurrentUser):
    # Check the caller's assignment before causing an upstream ERP read. Besides hiding job ids,
    # this prevents an authenticated but unauthorized caller from using Core as a refresh proxy.
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="REPEATABLE READ")
        result = tools.get_job_context(conn, user.id, work_order_id)
    if isinstance(result, ToolError):
        return not_found(result)
    refresher = getattr(request.app.state, "stock_refresher", None)
    if refresher is not None:
        try:
            refresher.refresh(work_order_id)
        except StockRefreshError as exc:
            raise HTTPException(status_code=503, detail={
                "ok": False, "code": ErrorCode.STOCK_UNAVAILABLE.value, "message": str(exc),
            }) from None
        # Reauthorize after the network wait and read one consistent refreshed snapshot.
        with request.app.state.engine.connect() as refreshed_conn:
            refreshed_conn = refreshed_conn.execution_options(isolation_level="REPEATABLE READ")
            result = tools.get_job_context(refreshed_conn, user.id, work_order_id)
        if isinstance(result, ToolError):
            return not_found(result)
    return result
