"""How long the session waits in silence, and what it does about it. Pure data, no I/O.

The reducer holds the rules. This file holds the numbers and reads them from environment
variables, so a plant with a slow crew can change them without a code change. The gateway reads
the environment once and hands the policy to the reducer.

    FIELDSURE_IDLE_NUDGE1_S   first gentle spoken check after this much silence (default 25)
    FIELDSURE_IDLE_NUDGE2_S   second check, which also says the session will pause (default 60)
    FIELDSURE_IDLE_PAUSE_S    safe pause: the draft stays, the line says how to resume (default 120)
    FIELDSURE_MIC_STALL_S     no microphone frames for this long means the mic is not delivering
                              (a locked phone, a hidden tab, a revoked permission) (default 8)

A value that is not a number, or not above zero, falls back to its default. The three silence
times must grow (first < second < pause); if they do not, all three fall back together.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

ENV_NUDGE1 = "FIELDSURE_IDLE_NUDGE1_S"
ENV_NUDGE2 = "FIELDSURE_IDLE_NUDGE2_S"
ENV_PAUSE = "FIELDSURE_IDLE_PAUSE_S"
ENV_MIC_STALL = "FIELDSURE_MIC_STALL_S"


@dataclass(frozen=True)
class IdlePolicy:
    nudge_first_s: float = 25.0
    nudge_second_s: float = 60.0
    pause_s: float = 120.0
    pause_grace_s: float = 12.0  # how long the closing line may take before the pause is forced
    nudge_turn_max_s: float = 20.0  # a check the model never finished is given up after this
    min_nudge_gap_s: float = 15.0  # never two spoken checks closer than this
    mic_stall_s: float = 8.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> IdlePolicy:
        default = cls()

        def read(name: str, fallback: float) -> float:
            try:
                value = float(environ.get(name, ""))
            except ValueError:
                return fallback
            return value if value > 0 else fallback

        first = read(ENV_NUDGE1, default.nudge_first_s)
        second = read(ENV_NUDGE2, default.nudge_second_s)
        pause = read(ENV_PAUSE, default.pause_s)
        if not first < second < pause:
            first, second, pause = default.nudge_first_s, default.nudge_second_s, default.pause_s
        return cls(nudge_first_s=first, nudge_second_s=second, pause_s=pause,
                   mic_stall_s=read(ENV_MIC_STALL, default.mic_stall_s))


DEFAULT_IDLE = IdlePolicy()
