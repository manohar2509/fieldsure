"""Ops dispatch routes: GET /v1/admin/work-orders and POST /v1/admin/work-orders."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from services.core.app.deps import Conn, CurrentUser
from services.core.db.repo import dispatch as dispatch_repo
from services.core.domain.vocab import Role
from services.core.workflows import dispatch as dispatch_wf

router = APIRouter(prefix="/v1/admin", tags=["dispatch"])


class CreateWorkOrderRequest(BaseModel):
    client_id: str
    serial_no: str
    assigned_to: str | None = None
    tech_cap_paise: int | None = None
    priority: str = "normal"
    notes: str | None = None
    idempotency_key: str | None = None
    symptom: str | None = None
    site_name: str | None = None
    site_address: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    scheduled_from: datetime | None = None
    scheduled_to: datetime | None = None


class EditDetailsRequest(BaseModel):
    """Only the fields that are sent change. `null` clears an optional field."""

    expected_version: int
    symptom: str | None = None
    site_name: str | None = None
    site_address: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    scheduled_from: datetime | None = None
    scheduled_to: datetime | None = None


def _require_ops(user: CurrentUser) -> None:
    if user.role != Role.OPS:
        raise HTTPException(status_code=403, detail="Only ops can run dispatch actions")


@router.get("/work-orders")
def list_admin_work_orders(conn: Conn, user: CurrentUser) -> dict[str, Any]:
    _require_ops(user)
    return {
        "work_orders": dispatch_repo.list_admin_work_orders(conn),
        "clients": dispatch_repo.list_clients(conn),
        "equipment": dispatch_repo.list_equipment(conn),
    }


@router.post("/work-orders")
def create_admin_work_order(
    body: CreateWorkOrderRequest, request: Request, user: CurrentUser
) -> dict[str, Any]:
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    try:
        with engine.begin() as write_conn:
            return dispatch_wf.create_work_order(
                write_conn,
                created_by=user.id,
                client_id=body.client_id,
                serial_no=body.serial_no,
                assigned_to=body.assigned_to,
                tech_cap_paise=body.tech_cap_paise,
                priority=body.priority,
                notes=body.notes,
                idempotency_key=body.idempotency_key,
                symptom=body.symptom,
                site_name=body.site_name,
                site_address=body.site_address,
                contact_name=body.contact_name,
                contact_phone=body.contact_phone,
                scheduled_from=body.scheduled_from,
                scheduled_to=body.scheduled_to,
            )
    except dispatch_wf.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None


@router.post("/work-orders/{work_order_id}/details")
def edit_work_order_details(
    work_order_id: str, body: EditDetailsRequest, request: Request, user: CurrentUser
) -> dict[str, Any]:
    _require_ops(user)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    fields = body.model_dump(exclude={"expected_version"}, exclude_unset=True)
    try:
        with engine.begin() as write_conn:
            return dispatch_wf.edit_details(
                write_conn,
                actor_id=user.id,
                work_order_id=work_order_id,
                expected_version=body.expected_version,
                fields=fields,
            )
    except dispatch_wf.DispatchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None
