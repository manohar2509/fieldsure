"""Service report routes (docs/api.md, change request 40).

GET /v1/reports/{wo} (JSON or ?format=pdf), notes, photos and the customer sign-off for the
assigned technician, Ops customer links, and the public read-only customer view by token.
"""

import os
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import Field

from services.core.app.deps import Conn, CurrentUser, not_found
from services.core.db.repo.reports import render_customer_pdf, render_pdf
from services.core.domain import service_report as sr
from services.core.domain.contracts import ErrorCode, Model, ToolError
from services.core.workflows import service_report as wf
from services.core.workflows.jobs import not_assigned

router = APIRouter(prefix="/v1/reports", tags=["reports"])
admin_router = APIRouter(prefix="/v1/admin/reports", tags=["reports"])
public_router = APIRouter(prefix="/v1/public/reports", tags=["reports"])


def _respond(result: Any):
    """403 FORBIDDEN, 404 NOT_ASSIGNED, 409 for every other refusal; 410 is the public one."""
    if not isinstance(result, ToolError):
        return result
    code = {ErrorCode.FORBIDDEN: 403, ErrorCode.NOT_ASSIGNED: 404}.get(result.code, 409)
    return JSONResponse(status_code=code, content=result.model_dump(mode="json"))


def _engine(request: Request):
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return engine


def _photos(request: Request):
    """The photo store, or None when no bucket is configured."""
    return getattr(request.app.state, "photo_store", None)


def _retention_months() -> int:
    try:
        months = int(os.environ.get("REPORT_PHOTO_RETENTION_MONTHS", ""))
    except ValueError:
        return sr.DEFAULT_RETENTION_MONTHS
    return months if months > 0 else sr.DEFAULT_RETENTION_MONTHS


@router.get("/{work_order_id}")
def get_report(
    work_order_id: str,
    request: Request,
    user: CurrentUser,
    conn: Conn,
    format: Annotated[str, Query(pattern="^(json|pdf)$")] = "json",
):
    result = wf.read_report(conn, user.id, work_order_id, _photos(request))
    if isinstance(result, ToolError):
        return not_found(not_assigned())
    if format == "pdf":
        return Response(
            content=render_pdf(result),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{work_order_id}-report.pdf"'},
        )
    return {"ok": True, **result}


class NotesBody(Model):
    expected_version: int = Field(ge=0, strict=True)
    notes: str


@router.post("/{work_order_id}/notes")
def save_notes(work_order_id: str, body: NotesBody, request: Request, user: CurrentUser):
    with _engine(request).begin() as conn:
        return _respond(wf.save_notes(conn, user.id, work_order_id, body.expected_version,
                                      body.notes))


@router.post("/{work_order_id}/photos")
async def add_photo(
    work_order_id: str, request: Request, user: CurrentUser,
    kind: Annotated[str, Query(pattern="^(before|after)$")],
):
    """The image bytes are the request body. The server reads at most the size limit."""
    engine = _engine(request)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > sr.MAX_PHOTO_BYTES:
        return _respond(ToolError(code=ErrorCode.ILLEGAL_STATE, message="That photo is too large"))
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > sr.MAX_PHOTO_BYTES:
            return _respond(ToolError(code=ErrorCode.ILLEGAL_STATE,
                                      message="That photo is too large"))

    def write():
        with engine.begin() as conn:
            return wf.add_photo(conn, _photos(request), user.id, work_order_id,
                                kind, bytes(data), _retention_months())

    return _respond(await run_in_threadpool(write))


class SignoffBody(Model):
    expected_version: int = Field(ge=0, strict=True)
    name: str
    signature_kind: str
    signature_data: str


@router.post("/{work_order_id}/signoff")
def sign_off(work_order_id: str, body: SignoffBody, request: Request, user: CurrentUser):
    with _engine(request).begin() as conn:
        return _respond(wf.sign_off(conn, user.id, work_order_id, body.expected_version,
                                    body.name, body.signature_kind, body.signature_data))


class LinkBody(Model):
    hours: int = Field(default=sr.DEFAULT_LINK_HOURS, strict=True)


@admin_router.post("/{work_order_id}/links")
def create_link(work_order_id: str, body: LinkBody, request: Request, user: CurrentUser):
    with _engine(request).begin() as conn:
        return _respond(wf.create_link(conn, user.id, work_order_id, body.hours))


@admin_router.get("/{work_order_id}/links")
def list_links(work_order_id: str, user: CurrentUser, conn: Conn):
    return _respond(wf.list_links(conn, user.id, work_order_id))


@admin_router.post("/{work_order_id}/links/{link_id}/revoke")
def revoke_link(work_order_id: str, link_id: str, request: Request, user: CurrentUser):
    with _engine(request).begin() as conn:
        return _respond(wf.revoke_link(conn, user.id, work_order_id, link_id))


def _gone(result: ToolError) -> JSONResponse:
    status = 404 if result.code == ErrorCode.NOT_ASSIGNED else 410
    return JSONResponse(status_code=status, content=result.model_dump(mode="json"),
                        headers={"Cache-Control": "no-store"})


@public_router.get("/{token}")
def public_report(token: str, request: Request, conn: Conn):
    result = wf.public_report(conn, _photos(request), token)
    if isinstance(result, ToolError):
        return _gone(result)
    return JSONResponse(content={"ok": True, **result}, headers={"Cache-Control": "no-store"})


@public_router.get("/{token}/pdf")
def public_report_pdf(token: str, request: Request, conn: Conn):
    result = wf.public_report(conn, _photos(request), token)
    if isinstance(result, ToolError):
        return _gone(result)
    return Response(
        content=render_customer_pdf(result), media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="service-report.pdf"',
                 "Cache-Control": "no-store"})
