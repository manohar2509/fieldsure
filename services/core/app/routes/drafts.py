"""GET /v1/drafts/{id}. Read only. Changes to a draft go through the tools, not through REST."""
from fastapi import APIRouter

from services.core.app.deps import Conn, CurrentUser, not_found
from services.core.domain.contracts import ToolError
from services.core.domain.results import DraftView
from services.core.workflows import views

router = APIRouter(prefix="/v1/drafts", tags=["drafts"])


@router.get("/{draft_id}", response_model=DraftView)
def get_draft(draft_id: str, user: CurrentUser, conn: Conn):
    result = views.draft_view(conn, user.id, draft_id)
    return not_found(result) if isinstance(result, ToolError) else result
