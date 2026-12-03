"""Session and turn fences (non-negotiable 4). A stale call is rejected, never fixed up.

The frozen schema has no table for live sessions, so the provider is an interface. M1 uses the
in-memory one. A Postgres-backed provider needs a schema change (docs/change-requests.md).
"""
from __future__ import annotations

from typing import Protocol

from services.core.domain.contracts import ErrorCode, ToolContext, ToolError


class Fences(Protocol):
    def active_session(self, actor_id: str) -> str | None: ...

    def current_turn(self, session_id: str) -> int: ...


class InMemoryFences:
    """Single-process fences for tests and the first demo."""

    def __init__(self) -> None:
        self._active: dict[str, str] = {}
        self._turn: dict[str, int] = {}

    def open_session(self, actor_id: str, session_id: str) -> None:
        """A new session replaces the old one, so the old session's calls become stale."""
        self._active[actor_id] = session_id
        self._turn[session_id] = 0

    def advance_turn(self, session_id: str) -> int:
        self._turn[session_id] = self._turn.get(session_id, 0) + 1
        return self._turn[session_id]

    def active_session(self, actor_id: str) -> str | None:
        return self._active.get(actor_id)

    def current_turn(self, session_id: str) -> int:
        return self._turn.get(session_id, 0)


def check_fences(fences: Fences, actor_id: str, ctx: ToolContext) -> ToolError | None:
    if fences.active_session(actor_id) != ctx.session_id:
        return ToolError(code=ErrorCode.STALE_SESSION, message="This session is no longer active")
    if fences.current_turn(ctx.session_id) != ctx.turn_id:
        return ToolError(code=ErrorCode.STALE_TURN, message="The technician has spoken again")
    return None
