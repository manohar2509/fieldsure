"""The model adapter interface. The rest of the voice code talks to a Live model only through
these two protocols, so Gemini through ADK can be swapped for google-genai directly (or another
provider) without touching the reducer, the tools or the gateway.

No Google imports here.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from services.core.voice.messages import Event, Mode


class LiveConnection(Protocol):
    """One open Live session."""

    def events(self) -> AsyncIterator[Event]:
        """Reducer events from the model, in order. Ends with `LiveDisconnected`."""
        ...

    async def send_audio(self, pcm16_16k: bytes) -> None: ...

    async def send_text(self, text: str) -> None:
        """A server text turn. The caller only sends it when the model's turn is complete."""
        ...

    async def activity_start(self) -> None: ...

    async def activity_end(self) -> None: ...

    async def close(self) -> None: ...


class LiveModelAdapter(Protocol):
    async def open(
        self, *, user_id: str, session_id: str, mode: Mode, first_turn: str | None = None
    ) -> LiveConnection:
        """Open a Live session. `first_turn` is the server summary sent as the first turn after
        a renewal or a reconnect. Chat history is not replayed (architecture section 4)."""
        ...
