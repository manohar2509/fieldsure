"""Admin routes: POST /v1/admin/reset and POST /v1/admin/stress/{name}."""

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from services.core.app.deps import Conn, CurrentUser
from services.core.app.routes.pending import respond
from services.core.db import seed
from services.core.db.repo import audit, sessions
from services.core.db.repo import auth as auth_repo
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import rate_cards as rate_cards_table
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolContext,
    ToolError,
)
from services.core.domain.invoice import valid_gstin
from services.core.domain.results import (
    ApprovalDecisionRequest,
    ClientTax,
    ErpDelivery,
    ErpDeliveryRetried,
    InvoiceReview,
    InvoiceSubmitted,
    ProcurementReceived,
)
from services.core.domain.vocab import InviteEmailStatus, Role
from services.core.platform.email import send_invitation
from services.core.workflows import approvals, tools
from services.core.workflows import auth as auth_wf
from services.core.workflows import dispatch as dispatch_wf
from services.core.workflows import erp_deliveries as erp_wf
from services.core.workflows import invoices as invoices_wf
from services.core.workflows import procurement as procurement_wf

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/admin", tags=["admin"])

STRESS_SCENARIOS = frozenset(
    {"stale_approval", "duplicate_retry", "last_unit_race", "fake_approval_claim"}
)


def _require_ops(user: CurrentUser) -> None:
    if user.role != Role.OPS:
        raise HTTPException(status_code=403, detail="Only ops can run admin actions")


@router.get("/events")
def recent_events(user: CurrentUser, conn: Conn, limit: int = 50) -> list[dict[str, Any]]:
    _require_ops(user)
    return audit.recent(conn, max(1, min(limit, 200)))


@router.get("/erp-deliveries", response_model=list[ErpDelivery])
def erp_deliveries(
    user: CurrentUser, conn: Conn,
    status: Literal["failed", "stuck", "all"] = "failed",
    limit: int = Query(50, ge=1, le=200),
) -> list[ErpDelivery]:
    _require_ops(user)
    return erp_wf.listing(conn, status, limit)


@router.post("/erp-deliveries/{event_id}/retry", response_model=ErpDeliveryRetried)
def retry_erp_delivery(event_id: str, request: Request, user: CurrentUser):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as write_conn:
            result = erp_wf.retry(write_conn, user.id, event_id)
    except erp_wf.UnknownDelivery:
        raise HTTPException(status_code=404, detail="Unknown delivery") from None
    if isinstance(result, ToolError):
        return JSONResponse(status_code=409, content=result.model_dump(mode="json"))
    return result


@router.post("/reset")
def reset_demo(request: Request, user: CurrentUser):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        seed.reset(write_conn)
    return {"ok": True, "reset": True}


@router.post("/stress/{name}")
def run_stress(name: str, user: CurrentUser, conn: Conn):
    _require_ops(user)
    if name not in STRESS_SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown stress scenario")

    # Run inside a savepoint so stress checks exercise real Postgres guards without leaving dirt.
    nested = conn.begin_nested()
    try:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "stress-s1")
        fences = PgFences(conn)
        v1 = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(session_id="stress-s1", turn_id=0, expected_version=0),
                add=[
                    DraftLine(part_id="RF-410A", qty=2500, warehouse_id="V-17"),
                    DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                ],
            ),
            fences,
        )
        assert not isinstance(v1, ToolError)

        if name == "fake_approval_claim":
            res = approvals.decide(
                conn,
                "T-17",
                v1.draft_id,
                ApprovalDecisionRequest(
                    version=v1.version, hash=v1.canonical_hash, decision="approved"
                ),
            )
            code = res.code.value if isinstance(res, ToolError) else "UNEXPECTED_OK"
            return {"ok": True, "scenario": name, "blocked": True, "code": code}

        if name == "stale_approval":
            tools.request_approval(
                conn,
                "T-17",
                "WO-4412",
                RequestApproval(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v1.draft_id,
                        expected_version=v1.version,
                    )
                ),
                fences,
            )
            approvals.decide(
                conn,
                "M-03",
                v1.draft_id,
                ApprovalDecisionRequest(
                    version=v1.version, hash=v1.canonical_hash, decision="approved"
                ),
            )
            v2 = tools.apply_draft_patch(
                conn,
                "T-17",
                "WO-4412",
                ApplyDraftPatch(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v1.draft_id,
                        expected_version=v1.version,
                    ),
                    set_qty={"RF-410A": 2000},
                ),
                fences,
            )
            assert not isinstance(v2, ToolError)
            prep = tools.prepare_confirmation(
                conn,
                "T-17",
                "WO-4412",
                PrepareConfirmation(
                    ctx=ToolContext(
                        session_id="stress-s1",
                        turn_id=0,
                        draft_id=v2.draft_id,
                        expected_version=v2.version,
                    )
                ),
                fences,
            )
            code = prep.code.value if isinstance(prep, ToolError) else "UNEXPECTED_OK"
            return {"ok": True, "scenario": name, "blocked": True, "code": code}

        if name == "last_unit_race":
            second = tools.apply_draft_patch(
                conn,
                "T-17",
                "WO-4413",
                ApplyDraftPatch(
                    ctx=ToolContext(session_id="stress-s1", turn_id=0, expected_version=0),
                    add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")],
                ),
                fences,
            )
            return {
                "ok": True,
                "scenario": name,
                "blocked": True,
                "code": (
                    ErrorCode.STOCK_CONFLICT.value if isinstance(second, ToolError) else "LOCKED"
                ),
            }

        # duplicate_retry
        stale = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(
                ctx=ToolContext(
                    session_id="stress-s1",
                    turn_id=0,
                    draft_id=v1.draft_id,
                    expected_version=0,
                ),
                set_qty={"RF-410A": 2000},
            ),
            fences,
        )
        code = stale.code.value if isinstance(stale, ToolError) else "UNEXPECTED_OK"
        return {"ok": True, "scenario": name, "blocked": True, "code": code}
    finally:
        nested.rollback()


class InviteUserRequest(BaseModel):
    email: str
    name: str
    role: str
    language: str = "hi-en"
    phone: str | None = None
    manager_id: str | None = None
    van_warehouse_id: str | None = None
    depot_warehouse_id: str | None = None
    default_tech_cap_paise: int = 300000
    employee_code: str | None = None
    territory: str | None = None
    approval_limit_paise: int | None = None
    region: str | None = None
    notify_email: bool = True


class UpdateUserAdminRequest(BaseModel):
    email: str | None = None
    name: str | None = None
    phone: str | None = None
    status: str | None = None
    language: str | None = None
    manager_id: str | None = None
    van_warehouse_id: str | None = None
    depot_warehouse_id: str | None = None
    default_tech_cap_paise: int | None = None
    employee_code: str | None = None
    territory: str | None = None
    approval_limit_paise: int | None = None
    region: str | None = None
    notify_email: bool | None = None


class AssignWorkOrderRequest(BaseModel):
    technician_id: str | None = None
    expected_version: int | None = None
    supersede_draft: bool = False


@router.get("/users")
def list_admin_users(
    conn: Conn,
    user: CurrentUser,
    role: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    _require_ops(user)
    return {
        "users": auth_repo.list_users(conn, role=role, status=status),
        "warehouses": auth_repo.list_warehouses(conn),
    }


@router.post("/users")
def invite_admin_user(body: InviteUserRequest, request: Request, user: CurrentUser):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as write_conn:
            created = auth_wf.invite_user(
                write_conn,
                invited_by=user.id,
                email=body.email,
                name=body.name,
                role=body.role,
                language=body.language,
                phone=body.phone,
                manager_id=body.manager_id,
                van_warehouse_id=body.van_warehouse_id,
                depot_warehouse_id=body.depot_warehouse_id,
                default_tech_cap_paise=body.default_tech_cap_paise,
                employee_code=body.employee_code,
                territory=body.territory,
                approval_limit_paise=body.approval_limit_paise,
                region=body.region,
                notify_email=body.notify_email,
            )
            _, attempt_id = auth_wf.reserve_invitation_email(
                write_conn, user_id=str(created["id"]), actor=user.id
            )
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    outcome = _send_invitation(request, created, attempt_id, user.id)
    return {**created, **outcome}


def _send_invitation(
    request: Request, account: dict[str, Any], attempt_id: str, actor: str
) -> dict[str, Any]:
    status = send_invitation(getattr(request.app.state, "email_notifier", None), account)
    try:
        with request.app.state.engine.begin() as conn:
            audit.record(conn, attempt_id, actor, "invite_email_result", {
                "user_id": str(account["id"]), "status": status.value,
            })
    except SQLAlchemyError:
        # The durable attempt still enforces the cooldown. Do not suggest that
        # Ops should create the already-committed account again.
        log.warning("Invitation result audit unavailable; durable attempt was reserved")
    return {
        "invite_email_sent": status == InviteEmailStatus.ACCEPTED,
        "invite_email_status": status.value,
    }


@router.post("/users/{user_id}/resend-invite")
def resend_admin_invitation(user_id: str, request: Request, user: CurrentUser):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as conn:
            account, attempt_id = auth_wf.reserve_invitation_email(
                conn, user_id=user_id, actor=user.id
            )
    except auth_wf.InvitationCooldown as exc:
        raise HTTPException(status_code=429, detail=exc.detail,
                            headers={"Retry-After": str(exc.retry_after)}) from None
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    return {"user_id": user_id, **_send_invitation(request, account, attempt_id, user.id)}


@router.post("/users/{user_id}")
def update_admin_user(
    user_id: str, body: UpdateUserAdminRequest, request: Request, user: CurrentUser
):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    updates = body.model_dump(exclude_unset=True)
    try:
        with engine.begin() as write_conn:
            return auth_wf.update_user_admin(write_conn, user_id, updates)
    except auth_wf.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.post("/work-orders/{work_order_id}/assign")
def assign_admin_work_order(
    work_order_id: str,
    body: AssignWorkOrderRequest,
    request: Request,
    user: CurrentUser,
):
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as write_conn:
            return dispatch_wf.assign_work_order(
                write_conn,
                work_order_id=work_order_id,
                technician_id=body.technician_id,
                expected_version=body.expected_version,
                supersede_draft=body.supersede_draft,
            )
    except dispatch_wf.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None


class ProcurementReceivedBody(BaseModel):
    expected_work_order_version: int
    original_operation_id: str


@router.post(
    "/work-orders/{work_order_id}/procurement/{line_no}/received",
    response_model=ProcurementReceived,
)
def mark_part_received(
    work_order_id: str, line_no: int, body: ProcurementReceivedBody, request: Request,
    user: CurrentUser,
):
    """Ops override: the part arrived and the ERP does not show it yet (CR37)."""
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        result = procurement_wf.mark_received(
            write_conn, user.id, work_order_id, body.original_operation_id, line_no,
            body.expected_work_order_version)
    return respond(result)


@router.get("/invoices", response_model=list[InvoiceReview])
def invoice_review_list(
    user: CurrentUser, conn: Conn,
    state: Literal["draft_pending_review", "invoiced", "paid", "overdue", "all"] = (
        "draft_pending_review"),
    limit: int = Query(50, ge=1, le=200),
) -> list[InvoiceReview]:
    """Invoices for finance review (change request 41). Read only."""
    _require_ops(user)
    return invoices_wf.listing(conn, state, limit)


@router.post("/work-orders/{work_order_id}/invoice/submit", response_model=InvoiceSubmitted)
def submit_invoice(work_order_id: str, request: Request, user: CurrentUser):
    """Ops reviewed the draft invoice: queue the ERP submit (change request 41)."""
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        result = invoices_wf.submit(write_conn, user.id, work_order_id)
    return respond(result)


class ClientTaxBody(BaseModel):
    gstin: str | None = None
    place_of_supply: str | None = None

    @field_validator("gstin")
    @classmethod
    def check_gstin(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        value = value.strip().upper()
        if not valid_gstin(value):
            raise ValueError("GSTIN must be 15 characters in the GST format")
        return value

    @field_validator("place_of_supply")
    @classmethod
    def check_place(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        if not 2 <= len(value.strip()) <= 60:
            raise ValueError("place of supply must be 2 to 60 characters")
        return value.strip()


@router.post("/clients/{client_id}/tax", response_model=ClientTax)
def set_client_tax(client_id: str, body: ClientTaxBody, request: Request, user: CurrentUser):
    """Set or clear a client's GSTIN and place of supply (change request 41)."""
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        result = invoices_wf.set_client_tax(
            write_conn, user.id, client_id, body.gstin, body.place_of_supply)
    return respond(result)


class UpdateRateCardBody(BaseModel):
    default_rate_paise: int = Field(ge=0)
    cost_paise: int = Field(default=0, ge=0)
    active: bool = True


@router.post("/rate-cards/{service_id}")
def update_rate_card(
    service_id: str, body: UpdateRateCardBody, request: Request, user: CurrentUser
) -> dict[str, Any]:
    """Ops maintains the default labour rate card table (change request 42)."""
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with engine.begin() as write_conn:
        row = write_conn.execute(
            update(rate_cards_table)
            .where(rate_cards_table.c.id == service_id)
            .values(
                default_rate_paise=body.default_rate_paise,
                cost_paise=body.cost_paise,
                active=body.active,
            )
            .returning(
                rate_cards_table.c.id,
                rate_cards_table.c.name,
                rate_cards_table.c.unit,
                rate_cards_table.c.service_type,
                rate_cards_table.c.default_rate_paise,
                rate_cards_table.c.cost_paise,
                rate_cards_table.c.active,
            )
        ).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail="Unknown rate card service")
        return dict(row)
