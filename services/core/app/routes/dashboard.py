"""GET /v1/dashboard: role-scoped read-only figures (change request 26)."""
from fastapi import APIRouter

from services.core.app.deps import Conn, CurrentUser
from services.core.app.routes.pending import respond
from services.core.domain.dashboard import Dashboard
from services.core.workflows import dashboard

router = APIRouter(prefix="/v1", tags=["dashboard"])


@router.get("/dashboard", response_model=Dashboard)
def get_dashboard(user: CurrentUser, conn: Conn):
    return respond(dashboard.build(conn, user.id))
