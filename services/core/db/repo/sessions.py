"""Live sessions stored in Postgres: one active session per user, an epoch per user, and a turn
generation per session. This is the multi-instance version of the in-memory fences.

A new session closes the old one and every open confirmation window of that user (spec 9.4:
a reconnect closes windows). The fence checks take a shared row lock, so a barge-in or a
reconnect waits for a call that is already past its check, and "whoever wins the lock wins".
Lock order: live session, then work order, then draft, then confirmation.
"""
from __future__ import annotations

from sqlalchemy import Connection, text

from services.core.db.repo import bus
from services.core.domain.events import Event


def _close_windows(
    conn: Connection, where: str, params: dict, correlation_id: str, reason: str
) -> int:
    rows = conn.execute(
        text("SELECT c.id, c.draft_id::text AS draft_id, c.version, d.work_order_id"
             " FROM confirmations c JOIN drafts d ON d.id = c.draft_id"
             f" WHERE {where} AND NOT c.closed AND c.accepted_at IS NULL FOR UPDATE OF c"),
        params,
    ).all()
    for r in rows:
        conn.execute(text("UPDATE confirmations SET closed = true WHERE id = :i"), {"i": r.id})
        bus.publish(conn, Event.CONFIRMATION_WINDOW, work_order_id=r.work_order_id,
                    correlation_id=correlation_id, draft_id=r.draft_id, version=r.version,
                    data={"state": "closed", "reason": reason})
    return len(rows)


def open_session(conn: Connection, user_id: str, session_id: str) -> int:
    """Start a session for the user. Returns the new epoch."""
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:u))"), {"u": user_id})
    conn.execute(
        text("UPDATE live_sessions SET closed_at = now()"
             " WHERE user_id = :u AND closed_at IS NULL"), {"u": user_id})
    _close_windows(conn, "c.actor_id = :u", {"u": user_id}, f"{session_id}:0", "session_replaced")
    epoch = conn.execute(
        text("SELECT coalesce(max(epoch), 0) + 1 FROM live_sessions WHERE user_id = :u"),
        {"u": user_id}).scalar_one()
    conn.execute(
        text("INSERT INTO live_sessions (id, user_id, epoch) VALUES (:s, :u, :e)"),
        {"s": session_id, "u": user_id, "e": epoch})
    return epoch


def close_session(conn: Connection, session_id: str) -> None:
    conn.execute(
        text("UPDATE live_sessions SET closed_at = now() WHERE id = :s AND closed_at IS NULL"),
        {"s": session_id})
    _close_windows(conn, "c.session_id = :s", {"s": session_id}, f"{session_id}:0",
                   "session_closed")


def advance_turn(conn: Connection, session_id: str) -> int:
    """The technician started speaking again. Calls made under the old turn become stale."""
    turn = conn.execute(
        text("UPDATE live_sessions SET turn = turn + 1 WHERE id = :s AND closed_at IS NULL"
             " RETURNING turn"), {"s": session_id}).scalar()
    if turn is None:
        raise LookupError(f"no active session {session_id}")
    return turn


class PgFences:
    """Fences backed by `live_sessions`, for use inside the caller's transaction."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def active_session(self, actor_id: str) -> str | None:
        return self._conn.execute(
            text("SELECT id FROM live_sessions WHERE user_id = :u AND closed_at IS NULL FOR SHARE"),
            {"u": actor_id}).scalar()

    def current_turn(self, session_id: str) -> int:
        turn = self._conn.execute(
            text("SELECT turn FROM live_sessions WHERE id = :s FOR SHARE"),
            {"s": session_id}).scalar()
        return -1 if turn is None else turn
