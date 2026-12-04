"""Live sessions stored in Postgres: one active session per user, an epoch per user, and a turn
generation per session. This is the multi-instance version of the in-memory fences.

A new session closes the old one and every open confirmation window of that user (spec 9.4:
a reconnect closes windows). The fence checks take a shared row lock, so a barge-in or a
reconnect waits for a call that is already past its check, and "whoever wins the lock wins".
Lock order: live session, then work order, then draft, then confirmation.
"""
from __future__ import annotations

from sqlalchemy import ColumnElement, Connection, func, insert, select, update

from services.core.db.repo import bus
from services.core.db.tables import confirmations, drafts, live_sessions
from services.core.domain.events import Event


def _close_windows(
    conn: Connection, which: ColumnElement[bool], correlation_id: str, reason: str
) -> int:
    """Close every open confirmation window that matches `which`, and announce each one."""
    c = confirmations.c
    rows = conn.execute(
        select(c.id, c.draft_id, c.version, c.nonce, drafts.c.work_order_id)
        .select_from(confirmations.join(drafts, drafts.c.id == c.draft_id))
        .where(which, c.closed.is_(False), c.accepted_at.is_(None))
        .with_for_update(of=confirmations)
    ).all()
    for row in rows:
        conn.execute(update(confirmations).where(c.id == row.id).values(closed=True))
        bus.publish(conn, Event.CONFIRMATION_WINDOW, work_order_id=row.work_order_id,
                    correlation_id=correlation_id, draft_id=str(row.draft_id),
                    version=row.version,
                    data={"state": "closed", "nonce": row.nonce, "reason": reason})
    return len(rows)


def lock_user_sessions(conn: Connection, user_id: str) -> None:
    """Serialize session replacement and preference changes even without a live row."""
    conn.execute(select(func.pg_advisory_xact_lock(func.hashtext(user_id))))


def close_user_sessions(conn: Connection, user_id: str, *, reason: str) -> None:
    """Invalidate active sessions and windows before an account preference changes."""
    lock_user_sessions(conn, user_id)
    s = live_sessions.c
    conn.execute(update(live_sessions).where(s.user_id == user_id, s.closed_at.is_(None))
                 .values(closed_at=func.now()))
    _close_windows(conn, confirmations.c.actor_id == user_id, f"{user_id}:preferences", reason)


def open_session(conn: Connection, user_id: str, session_id: str) -> int:
    """Start a session for the user. Returns the new epoch."""
    s = live_sessions.c
    lock_user_sessions(conn, user_id)
    conn.execute(update(live_sessions)
                 .where(s.user_id == user_id, s.closed_at.is_(None)).values(closed_at=func.now()))
    _close_windows(conn, confirmations.c.actor_id == user_id, f"{session_id}:0",
                   "session_replaced")
    epoch = conn.execute(
        select(func.coalesce(func.max(s.epoch), 0) + 1).where(s.user_id == user_id)).scalar_one()
    conn.execute(insert(live_sessions).values(id=session_id, user_id=user_id, epoch=epoch))
    return epoch


def close_session(conn: Connection, session_id: str) -> None:
    s = live_sessions.c
    conn.execute(update(live_sessions)
                 .where(s.id == session_id, s.closed_at.is_(None)).values(closed_at=func.now()))
    _close_windows(conn, confirmations.c.session_id == session_id, f"{session_id}:0",
                   "session_closed")


def advance_turn(conn: Connection, session_id: str) -> int:
    """The technician started speaking again. Calls made under the old turn become stale."""
    s = live_sessions.c
    turn = conn.execute(
        update(live_sessions).where(s.id == session_id, s.closed_at.is_(None))
        .values(turn=s.turn + 1).returning(s.turn)).scalar()
    if turn is None:
        raise LookupError(f"no active session {session_id}")
    return turn


class PgFences:
    """Fences backed by `live_sessions`, for use inside the caller's transaction."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def active_session(self, actor_id: str) -> str | None:
        s = live_sessions.c
        return self._conn.execute(
            select(s.id).where(s.user_id == actor_id, s.closed_at.is_(None))
            .with_for_update(read=True)).scalar()

    def current_turn(self, session_id: str) -> int:
        s = live_sessions.c
        turn = self._conn.execute(
            select(s.turn).where(s.id == session_id).with_for_update(read=True)).scalar()
        return -1 if turn is None else turn
