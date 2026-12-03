"""A fake Live source. It replays scripted event sequences, so the reducer, the gateway and the
adapter are tested without Gemini or a network.

`FakeLive` is a `LiveModelAdapter`. Each `open()` returns a `FakeConnection` that yields the
next script and records everything the app sent (audio, text, activity signals).

Scripts are lists of events. A `Wait(seconds)` item pauses on the fake clock. Ready-made
scripts for the awkward cases are at the bottom.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace

from services.core.voice import messages as m
from services.core.voice.messages import Event, Mode


@dataclass(frozen=True)
class Wait:
    seconds: float


Script = list[Event | Wait]


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@dataclass
class FakeConnection:
    script: Script
    clock: FakeClock
    sent: list[tuple[str, object]] = field(default_factory=list)
    closed: bool = False
    _extra: asyncio.Queue[Event | None] = field(default_factory=asyncio.Queue)

    async def events(self) -> AsyncIterator[Event]:
        for item in self.script:
            if isinstance(item, Wait):
                self.clock.now += item.seconds
                await asyncio.sleep(0)
                continue
            yield self._stamp(item)
            await asyncio.sleep(0)
        # Stay open and serve events pushed by the test, until closed or told to stop.
        while (extra := await self._extra.get()) is not None:
            yield self._stamp(extra)

    def _stamp(self, event: Event) -> Event:
        return event if event.at else replace(event, at=self.clock.now)

    def push(self, event: Event) -> None:
        self._extra.put_nowait(event)

    def drop(self, reason: str = "network") -> None:
        """The connection breaks."""
        self._extra.put_nowait(m.LiveDisconnected(reason, self.clock.now))
        self._extra.put_nowait(None)

    async def send_audio(self, pcm16_16k: bytes) -> None:
        self.sent.append(("audio", pcm16_16k))

    async def send_text(self, text: str) -> None:
        self.sent.append(("text", text))

    async def activity_start(self) -> None:
        self.sent.append(("activity", "start"))

    async def activity_end(self) -> None:
        self.sent.append(("activity", "end"))

    async def close(self) -> None:
        self.closed = True
        self._extra.put_nowait(None)

    def texts(self) -> list[str]:
        return [str(v) for k, v in self.sent if k == "text"]


class FakeLive:
    """Hands out one scripted connection per `open()`."""

    def __init__(self, scripts: list[Script] | None = None, clock: FakeClock | None = None) -> None:
        self.scripts = list(scripts or [[]])
        self.clock = clock or FakeClock()
        self.opened: list[dict] = []
        self.connections: list[FakeConnection] = []

    async def open(
        self, *, user_id: str, session_id: str, mode: Mode, first_turn: str | None = None
    ) -> FakeConnection:
        self.opened.append({"user": user_id, "session": session_id, "mode": mode,
                            "first_turn": first_turn})
        script = self.scripts.pop(0) if self.scripts else []
        conn = FakeConnection(script, self.clock)
        if first_turn:
            conn.sent.append(("text", first_turn))
        self.connections.append(conn)
        return conn
