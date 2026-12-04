"""Noise sources beyond the ones in `eval.voice_accuracy.audio`: wind, one other talker, and the
echo of the agent's own voice coming back into the microphone. Plain Python, seeded, no files."""
from __future__ import annotations

import math
import random

from eval.voice_accuracy import audio

RATE = audio.RATE
KINDS = ("compressor_hum", "fan_broadband", "wind", "second_talker", "agent_echo")


def wind(n: int, rng: random.Random) -> list[float]:
    """Wind buffeting the microphone: low rumble whose strength rises and falls in gusts of
    one to three seconds, with a little hiss on top."""
    out: list[float] = []
    lp = 0.0
    gust = 0.5
    target = rng.uniform(0.2, 1.0)
    step = 0
    for _ in range(n):
        if step <= 0:
            target = rng.uniform(0.1, 1.0)
            step = int(rng.uniform(1.0, 3.0) * RATE)
        step -= 1
        gust += (target - gust) * 0.0004
        lp += 0.03 * (rng.gauss(0, 1) - lp)  # one-pole low pass: energy below ~80 Hz
        out.append(gust * (6.0 * lp + 0.25 * rng.gauss(0, 1)))
    return out


def speaker_echo(voice: list[float], n: int, rng: random.Random) -> list[float]:
    """The agent's own voice as the microphone hears it from the phone speaker: a small speaker
    (no bass), the direct path plus three room reflections, and the line looped to fill `n`."""
    taps = [(int(0.040 * RATE), 1.0), (int(0.090 * RATE), 0.5), (int(0.160 * RATE), 0.3),
            (int(0.260 * RATE), 0.15)]
    hp = 0.0
    thin = []
    for s in voice:  # one-pole high pass near 300 Hz: a phone speaker has no low end
        hp += 0.12 * (s - hp)
        thin.append(s - hp)
    out = [0.0] * n
    offset = rng.randrange(max(len(thin), 1))
    for i in range(n):
        for delay, gain in taps:
            j = i - delay
            if j >= 0:
                out[i] += gain * thin[(offset + j) % len(thin)]
    return out


def make(kind: str, n: int, seed: int, *, talker: list[float] | None = None,
         agent: list[float] | None = None) -> list[float]:
    """`n` samples of the named noise. `talker` is another person's recorded line and `agent`
    the agent's recorded line, both only used by the kinds that need them."""
    rng = random.Random(f"{kind}:{seed}")
    if kind == "wind":
        return wind(n, rng)
    if kind == "second_talker":
        return audio.crowd_babble(n, rng, [talker] if talker else [])
    if kind == "agent_echo":
        if not agent:
            raise ValueError("agent_echo needs the agent's line")
        return speaker_echo(agent, n, rng)
    return audio.make_noise(kind, n, seed)


def scale_to_db_below(clip: list[float], reference_rms: float, db: float) -> list[float]:
    """The clip scaled so its active RMS is `db` dB relative to `reference_rms` (0 is as loud as
    the reference, -10 is a third of the level)."""
    level = audio.active_rms(clip)
    gain = reference_rms * 10 ** (db / 20) / level if level else 0.0
    out = [s * gain for s in clip]
    peak = max((abs(v) for v in out), default=0.0)
    return [v * 0.9 / peak for v in out] if peak > 0.9 else out


def db(ratio: float) -> float:
    return 20 * math.log10(max(ratio, 1e-12))
