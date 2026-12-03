"""Service report route: GET /v1/reports/{wo} (JSON or ?format=pdf)."""

from typing import Annotated

from fastapi import APIRouter, Query, Response

from services.core.app.deps import Conn, CurrentUser, not_found
from services.core.db.repo import store
from services.core.db.repo.reports import build_service_report, render_pdf
from services.core.workflows.jobs import not_assigned

router = APIRouter(prefix="/v1/reports", tags=["reports"])


@router.get("/{work_order_id}")
def get_report(
    work_order_id: str,
    user: CurrentUser,
    conn: Conn,
    format: Annotated[str, Query(pattern="^(json|pdf)$")] = "json",
):
    work_order = store.get_work_order(conn, work_order_id)
    actor = store.get_user(conn, user.id)
    if work_order is None or not store.can_access(actor, work_order):
        return not_found(not_assigned())
    report = build_service_report(conn, work_order_id)
    if report is None:
        return not_found(not_assigned())
    if format == "pdf":
        return Response(
            content=render_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{work_order_id}-report.pdf"'},
        )
    return {"ok": True, **report}
