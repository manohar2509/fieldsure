"""A counter of live Gemini voice sessions, kept in a file outside the repository.

Every socket the rehearsal opens on the voice route is one live run. The hard cap is 30 until the
owner says more. Audio seconds sent are added up too, as a rough guide to cost. Tokens are never
logged or printed.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

DEFAULT_CAP = 30


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Budget:
    path: str
    cap: int = DEFAULT_CAP

    def _read(self) -> dict[str, float]:
        try:
            with open(self.path) as fh:
                data = json.load(fh)
            return {"runs": int(data.get("runs", 0)), "audio_s": float(data.get("audio_s", 0))}
        except (OSError, ValueError):
            return {"runs": 0, "audio_s": 0.0}

    def used(self) -> int:
        return int(self._read()["runs"])

    def spend_run(self) -> int:
        """Count one live session before it opens. Raises when the cap is reached."""
        state = self._read()
        if state["runs"] >= self.cap:
            raise BudgetExceeded(f"{int(state['runs'])} live runs used, cap is {self.cap}")
        state["runs"] += 1
        self._write(state)
        return int(state["runs"])

    def add_audio(self, seconds: float) -> None:
        state = self._read()
        state["audio_s"] += seconds
        self._write(state)

    def summary(self) -> dict[str, float]:
        return self._read()

    def _write(self, state: dict[str, float]) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path, "w") as fh:
            json.dump(state, fh)
