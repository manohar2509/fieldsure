"""Version- and hash-bound manager approval, tap confirmation and receipt reads."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from services.core.app.deps import Conn, CurrentUser
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import (
    ApprovalDecisionReply,
    ApprovalDecisionRequest,
    CommitReply,
    ConfirmRequest,
    PendingApprovals,
    ReceiptView,
    TapConfirmRequest,
)
from services.core.domain.vocab import Role
from services.core.workflows import approvals, commit, status

router = APIRouter(prefix="/v1", tags=["authorisation"])


def respond(result):
    if isinstance(result, ToolError):
        code = (
            403
            if result.code == ErrorCode.FORBIDDEN
            else 404
            if result.code == ErrorCode.NOT_ASSIGNED
            else 409
        )
        return JSONResponse(status_code=code, content=result.model_dump(mode="json"))
    return result


@router.get("/approvals", response_model=PendingApprovals)
def pending_approvals(user: CurrentUser, conn: Conn):
    return respond(status.pending(conn, user.id))


@router.post("/drafts/{draft_id}/approve", response_model=ApprovalDecisionReply)
def approve(draft_id: str, body: ApprovalDecisionRequest, user: CurrentUser, conn: Conn):
    result = approvals.decide(conn, user.id, draft_id, body)
    if not isinstance(result, ToolError):
        conn.commit()
    return respond(result)


@router.post("/drafts/{draft_id}/confirm", response_model=CommitReply)
def confirm(draft_id: str, body: TapConfirmRequest, user: CurrentUser, request: Request):
    if user.role != Role.TECHNICIAN:
        return respond(ToolError(code=ErrorCode.FORBIDDEN, message="Only technicians can confirm"))
    engine = request.app.state.engine
    if engine is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=503, detail="Database is not configured")
    return respond(
        commit.confirm_and_commit(
            engine.begin,
            user.id,
            ConfirmRequest(draft_id=draft_id, version=body.version, hash=body.hash),
        )
    )


@router.get("/receipts/{operation_id}", response_model=ReceiptView)
def receipt(operation_id: str, user: CurrentUser, conn: Conn):
    return respond(status.receipt_view(conn, user.id, operation_id))
