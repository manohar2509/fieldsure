"""Token and time accounting for one voice socket, per Live session and per work order.

The Live API reports usage metadata with its events. The adapter turns each one into a
`messages.Usage`. This module only adds them up and writes one log line when the socket closes.
It holds no business rule, no personal data (ids only, no transcript text) and no secret.

`summed` adds every usage event. `last` is the final event alone. If the API reports running totals,
`last` is the true session total and `summed` overcounts; if it reports deltas, `summed` is the
total. The unit economics document says which one the Live API does, from a measured run.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from services.core.voice import messages as m

FIELDS = ("prompt_audio", "prompt_text", "output_audio", "output_text", "thoughts", "cached")
log = logging.getLogger("fieldsure.usage")


@dataclass
class SessionUsage:
    session_id: str
    opened_at: float
    closed_at: float | None = None
    events: int = 0
    tool_calls: int = 0
    agent_turns: int = 0
    trace: list[dict[str, object]] | None = None
    summed: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))
    last: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))

    def as_dict(self) -> dict[str, object]:
        seconds = None if self.closed_at is None else round(self.closed_at - self.opened_at, 1)
        return {
            "session_id": self.session_id, "seconds": seconds, "usage_events": self.events,
            "tool_calls": self.tool_calls, "agent_turns": self.agent_turns,
            "tokens_summed": dict(self.summed), "tokens_last_event": dict(self.last),
            **({"trace": self.trace} if self.trace is not None else {}),
        }


class UsageSink(Protocol):
    def write(self, record: dict[str, object]) -> None: ...


class LogSink:
    """The default sink: one JSON line on the `fieldsure.usage` logger."""

    def write(self, record: dict[str, object]) -> None:
        log.info(json.dumps(record, sort_keys=True))


class UsageTally:
    """Counts usage per Live session id. A renewal or a reconnect starts a new session id."""

    def __init__(self, work_order_id: str, clock: Callable[[], float],
                 sink: UsageSink | None = None, trace: bool = False,
                 wall: Callable[[], float] = time.time) -> None:
        """`trace` also keeps one row per event (wall time, counts, tool names; never text), so a
        measurement run can be cut by step. It is off in production."""
        self.work_order_id = work_order_id
        self._trace = trace
        self._wall = wall
        self._clock = clock
        self._sink: UsageSink = sink or LogSink()
        self._sessions: dict[str, SessionUsage] = {}
        self._current: SessionUsage | None = None

    def open(self, session_id: str) -> None:
        if self._current is not None and self._current.closed_at is None:
            self._current.closed_at = self._clock()
        self._current = SessionUsage(session_id, self._clock(), trace=[] if self._trace else None)
        self._sessions[session_id] = self._current

    def observe(self, event: object) -> None:
        cur = self._current
        if cur is None:
            return
        if isinstance(event, m.Usage):
            cur.events += 1
            for name in FIELDS:
                value = getattr(event, name)
                cur.summed[name] += value
                cur.last[name] = value
            self._note(cur, {"k": "usage", **{n: getattr(event, n) for n in FIELDS}})
        elif isinstance(event, m.ToolCallRequested):
            cur.tool_calls += 1
            self._note(cur, {"k": "tool", "name": event.name})
        elif isinstance(event, m.TurnComplete):
            cur.agent_turns += 1
            self._note(cur, {"k": "turn"})

    def _note(self, cur: SessionUsage, row: dict[str, object]) -> None:
        if cur.trace is not None:
            cur.trace.append({"wall": round(self._wall(), 2), **row})

    def close(self) -> None:
        if self._current is not None and self._current.closed_at is None:
            self._current.closed_at = self._clock()
        if not self._sessions:
            return
        self._sink.write({
            "event": "voice_usage", "work_order_id": self.work_order_id,
            "sessions": [s.as_dict() for s in self._sessions.values()],
        })
        self._sessions = {}
        self._current = None
