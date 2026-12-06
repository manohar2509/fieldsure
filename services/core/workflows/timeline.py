"""The job timeline read (change request 38). Read only: no write, no event, no lock."""
from __future__ import annotations

from sqlalchemy import Connection

from services.core.db.repo import store
from services.core.db.repo import timeline as timeline_repo
from services.core.domain import timeline as tl
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.vocab import Role


def job_timeline(
    conn: Connection, actor_id: str, work_order_id: str, audience: tl.Audience, limit: int
) -> tl.JobTimeline | ToolError:
    actor = store.get_user(conn, actor_id)
    wo = store.get_work_order(conn, work_order_id)
    if not store.can_access(actor, wo) or actor is None:
        return ToolError(code=ErrorCode.NOT_ASSIGNED, message="This job is not assigned to you")
    raw = timeline_repo.load(conn, work_order_id)
    if raw is None:
        return ToolError(code=ErrorCode.NOT_ASSIGNED, message="This job is not assigned to you")
    entries = tl.for_viewer(tl.build_entries(raw), audience, Role(actor.role))
    return tl.JobTimeline(work_order_id=work_order_id, audience=audience,
                          entries=entries[-limit:], truncated=len(entries) > limit)
