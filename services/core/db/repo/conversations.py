"""Job conversation identity; safety authority remains in live_sessions.

Lock order: user advisory lock, current live session, work order, conversation.
No remote calls or remote writer exclusivity is implied by this registry.
"""
from __future__ import annotations

import uuid
from typing import Any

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
        id=candidate, adk_session_id=candidate,
        namespace=namespace, work_order_id=work_order_id, actor_id=actor_id
    ).on_conflict_do_nothing(index_elements=[c.namespace, c.work_order_id, c.actor_id]))
    row = conn.execute(select(voice_conversations).where(
        c.namespace == namespace, c.work_order_id == work_order_id, c.actor_id == actor_id
    ).with_for_update()).mappings().one()
    conversation_id = row["id"]
    adk_id, generation = row["adk_session_id"], row["generation"]
    if previous is None and conversation_id != candidate and not row["drained"]:
        # Unknown old writer (including a crash): keep the logical job identity, but
        # never attach the new runner to its remote history or provider context.
        adk_id, generation = str(uuid.uuid4()), generation + 1
        conn.execute(update(voice_conversations).where(c.id == conversation_id).values(
            adk_session_id=adk_id, generation=generation,
            provider_handle=None, handle_sequence=0, checkpoint_at=None, config_hash=None))
    if previous is None:
        conn.execute(insert(voice_connections).values(
            session_id=session_id, conversation_id=conversation_id,
            adk_session_id=adk_id, generation=generation))
    conn.execute(update(voice_conversations).where(c.id == conversation_id).values(
        owner_session_id=session_id, drained=False, updated_at=func.now()))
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


def checkpoint(conn: Connection, conversation_id: str, session_id: str) -> dict[str, Any] | None:
    """Server-only: handle values must never be returned through public APIs/logs."""
    row = conn.execute(select(voice_conversations).where(
        voice_conversations.c.id == conversation_id,
        voice_conversations.c.owner_session_id == session_id)).mappings().first()
    return dict(row) if row is not None else None


def save_handle(conn: Connection, conversation_id: str, session_id: str,
                adk_session_id: str, config_hash: str, sequence: int,
                handle: str | None) -> bool:
    c = voice_conversations.c
    return conn.execute(update(voice_conversations).where(
        c.id == conversation_id, c.owner_session_id == session_id,
        c.adk_session_id == adk_session_id, c.handle_sequence < sequence
    ).values(provider_handle=handle, config_hash=config_hash, handle_sequence=sequence,
             checkpoint_at=func.now())).rowcount == 1


def mark_drained(conn: Connection, conversation_id: str, session_id: str,
                 adk_session_id: str, healthy: bool) -> None:
    c = voice_conversations.c
    conn.execute(update(voice_conversations).where(
        c.id == conversation_id, c.owner_session_id == session_id,
        c.adk_session_id == adk_session_id
    ).values(drained=healthy, provider_handle=c.provider_handle if healthy else None))


def replace_adk_generation(conn: Connection, conversation_id: str, session_id: str) -> str:
    """Missing/corrupt history or uncertain persistence starts a linked safe generation."""
    c = voice_conversations.c
    new_id = str(uuid.uuid4())
    row = conn.execute(update(voice_conversations).where(
        c.id == conversation_id, c.owner_session_id == session_id
    ).values(adk_session_id=new_id, generation=c.generation + 1, drained=False,
             provider_handle=None, config_hash=None, handle_sequence=0, checkpoint_at=None
    ).returning(c.id)).first()
    if row is None:
        raise PermissionError("Voice ownership was replaced")
    generation = conn.execute(select(c.generation).where(c.id == conversation_id)).scalar_one()
    conn.execute(update(voice_connections).where(
        voice_connections.c.session_id == session_id).values(
        adk_session_id=new_id, generation=generation))
    return new_id
