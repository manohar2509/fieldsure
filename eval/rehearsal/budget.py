"""A counter of live Gemini voice sessions, kept in a file outside the repository.

Legacy rehearsals charge voice-route openings. Session-continuity acceptance charges every
provider connection attempt, including SDK reconnects and fallbacks. The default cap is 30
until the owner approves a run-specific total. The existing ledger is never initialized here.
Audio seconds are tracked separately from provider output and token usage.
"""
from __future__ import annotations

import fcntl
import json
import math
import os
from contextlib import contextmanager
from dataclasses import dataclass

DEFAULT_CAP = 30


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Budget:
    path: str
    cap: int = DEFAULT_CAP

    @contextmanager
    def _locked(self):
        # The owner supplies an existing ledger. Missing/corrupt data fails closed.
        with open(self.path, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                data = json.load(fh)
                runs, audio = data["runs"], data["audio_s"]
                if (type(runs) is not int or runs < 0 or isinstance(audio, bool)
                        or not isinstance(audio, (int, float))
                        or not math.isfinite(audio) or audio < 0):
                    raise ValueError("Invalid live budget ledger")
                yield fh, data
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _read(self) -> dict[str, float]:
        with self._locked() as (_, state):
            return {"runs": state["runs"], "audio_s": state["audio_s"]}

    def used(self) -> int:
        return int(self._read()["runs"])

    def spend_run(self) -> int:
        """Reserve one attempt before opening, including SDK reconnects/fallbacks."""
        with self._locked() as (fh, state):
            if state["runs"] >= self.cap:
                raise BudgetExceeded(f"{state['runs']} live runs used, cap is {self.cap}")
            state["runs"] += 1
            self._write(fh, state)
            return int(state["runs"])

    def add_audio(self, seconds: float) -> None:
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Invalid audio duration")
        with self._locked() as (fh, state):
            state["audio_s"] += seconds
            self._write(fh, state)

    def summary(self) -> dict[str, float]:
        return self._read()

    @staticmethod
    def _write(fh, state: dict[str, float]) -> None:
        fh.seek(0)
        json.dump(state, fh)
        fh.truncate()
        fh.flush()
        os.fsync(fh.fileno())
