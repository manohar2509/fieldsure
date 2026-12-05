"""Job conversation identity; safety authority remains in live_sessions.

Lock order: user advisory lock, current live session, work order, conversation.
No remote calls or remote writer exclusivity is implied by this registry.
"""
from __future__ import annotations

import uuid

from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from services.core.db.repo import sessions
from services.core.db.tables import users, voice_connections, voice_conversations, work_orders
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.vocab import Role, UserStatus


def bind(
    conn: Connection, *, actor_id: str, work_order_id: str, session_id: str, namespace: str
) -> str | ToolError:
    """Bind an already-open safety session. Caller owns the whole transaction."""
    sessions.lock_user_sessions(conn, actor_id)
    if sessions.PgFences(conn).active_session(actor_id) != session_id:
        return ToolError(code=ErrorCode.STALE_SESSION, message="Voice session was replaced")
    job = conn.execute(select(work_orders.c.assigned_to).where(work_orders.c.id == work_order_id)
                       .with_for_update()).first()
    actor = conn.execute(select(users.c.role, users.c.status).where(users.c.id == actor_id)).first()
    if (job is None or job.assigned_to != actor_id or actor is None
            or actor.role != Role.TECHNICIAN or actor.status != UserStatus.ACTIVE):
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="Job is not available to this user")
    c = voice_conversations.c
    binding = conn.execute(select(voice_connections).where(
        voice_connections.c.session_id == session_id)).mappings().first()
    previous = binding["conversation_id"] if binding is not None else None
    if binding is not None and binding["released_at"] is not None:
        return ToolError(code=ErrorCode.STALE_SESSION, message="Voice connection was released")
    if previous is not None:
        matching = conn.execute(select(c.id).where(
            c.id == previous, c.namespace == namespace,
            c.work_order_id == work_order_id, c.actor_id == actor_id)).scalar_one_or_none()
        if matching is None:
            return ToolError(code=ErrorCode.ILLEGAL_STATE,
                             message="Session is bound to another job")
    candidate = str(uuid.uuid4())
    conn.execute(pg_insert(voice_conversations).values(
        id=candidate, namespace=namespace, work_order_id=work_order_id, actor_id=actor_id
    ).on_conflict_do_nothing(index_elements=[c.namespace, c.work_order_id, c.actor_id]))
    conversation_id = conn.execute(select(c.id).where(
        c.namespace == namespace, c.work_order_id == work_order_id, c.actor_id == actor_id
    ).with_for_update()).scalar_one()
    if previous is None:
        conn.execute(insert(voice_connections).values(
            session_id=session_id, conversation_id=conversation_id))
    conn.execute(update(voice_conversations).where(c.id == conversation_id).values(
        owner_session_id=session_id, updated_at=func.now()))
    return str(conversation_id)


def release(conn: Connection, session_id: str) -> None:
    """An old cleanup cannot clear the replacement owner's mapping."""
    conn.execute(update(voice_conversations).where(
        voice_conversations.c.owner_session_id == session_id
    ).values(owner_session_id=None, updated_at=func.now()))
    conn.execute(update(voice_connections).where(
        voice_connections.c.session_id == session_id,
        voice_connections.c.released_at.is_(None)
    ).values(released_at=func.now()))
