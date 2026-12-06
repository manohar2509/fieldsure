"""Server-sent events from Postgres NOTIFY.

One LISTEN connection per instance feeds every browser. A slow browser gets a `resync` event
instead of blocking the others: the screen should then reload its state from the API.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable

from services.core.db.repo import bus

QUEUE_SIZE = 256
HEARTBEAT_SECONDS = 15.0


def to_sse(payload: dict) -> str:
    name = payload.get("event", "message")
    return f"event: {name}\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"


class EventHub:
    def __init__(self, database_url: str) -> None:
        self._url = database_url
        self._subs: set[asyncio.Queue] = set()
        self._task: asyncio.Task | None = None
        self._ready = asyncio.Event()

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())
        await asyncio.wait_for(self._ready.wait(), timeout=10)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        async for payload in bus.listen(self._url, on_ready=self._listener_ready):
            self._fan_out(payload)

    def _listener_ready(self) -> None:
        if self._ready.is_set():
            # NOTIFY has no replay; reconnecting screens must fetch current authorized facts.
            self._fan_out({"event": "resync"})
        else:
            self._ready.set()

    def _fan_out(self, payload: dict) -> None:
        for q in list(self._subs):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                while not q.empty():
                    q.get_nowait()
                q.put_nowait({"event": "resync"})

    @contextlib.contextmanager
    def subscribe(self):
        q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subs.add(q)
        try:
            yield q
        finally:
            self._subs.discard(q)

    async def stream(
        self, visible: Callable[[dict], Awaitable[bool]] | None = None
    ) -> AsyncIterator[str]:
        with self.subscribe() as q:
            yield ": connected\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                if visible is None or await visible(payload):
                    yield to_sse(payload)
