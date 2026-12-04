"""Response latency per turn: end of the technician's speech to the first model audio.

Pure and clock free: the gateway passes in the events it already sees, with their times.
One sample per spoken turn. A turn the technician cut short, or that never got audio, is
dropped and never counted as fast.
"""
from __future__ import annotations

from services.core.voice import messages as m


class LatencyMeter:
    def __init__(self) -> None:
        self._speech_end: float | None = None

    def observe(self, event: m.Event) -> int | None:
        """Milliseconds from end of speech to first audio, once per turn, else None."""
        match event:
            case m.PttStop(at=at) | m.VoiceActivity(start=False, at=at):
                self._speech_end = at
            case (m.PttStart() | m.VoiceActivity(start=True) | m.Interrupted()
                  | m.BrowserInterrupt()):
                self._speech_end = None
            case m.ModelAudio(at=at) if self._speech_end is not None:
                ms = round((at - self._speech_end) * 1000)
                self._speech_end = None
                return max(ms, 0)
        return None
