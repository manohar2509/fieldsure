"""Plain-Python audio helpers: WAV files, plant-room noise generators and SNR mixing.

No numpy, so the harness runs wherever the repository's own Python runs. Everything is seeded
and generated, so no recording and no licence is involved: the noise here is synthetic and
released with the repository.
"""
from __future__ import annotations

import math
import random
import wave
from array import array

RATE = 16000
NOISE_KINDS = ("compressor_hum", "fan_broadband", "impulsive_clatter", "crowd_babble")
SNR_LEVELS_DB = (20, 10, 5, 0)


def read_wav(path: str) -> list[float]:
    with wave.open(path, "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise ValueError(f"{path}: need 16 kHz mono 16 bit")
        raw = array("h")
        raw.frombytes(w.readframes(w.getnframes()))
    return [s / 32768 for s in raw]


def to_pcm16(samples: list[float]) -> bytes:
    out = array("h", (max(-32768, min(32767, round(s * 32768))) for s in samples))
    return out.tobytes()


def write_wav(path: str, samples: list[float]) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(to_pcm16(samples))


def rms(samples: list[float]) -> float:
    return math.sqrt(sum(s * s for s in samples) / len(samples)) if samples else 0.0


def active_rms(samples: list[float], frame: int = 320) -> float:
    """RMS over the frames that carry speech: frames above a tenth of the loudest frame's RMS.
    Pauses do not lower the speech level, so a stated SNR means speech against noise."""
    frames = [samples[i:i + frame] for i in range(0, len(samples) - frame + 1, frame)]
    levels = [rms(f) for f in frames]
    if not levels:
        return 0.0
    keep = [f for f, level in zip(frames, levels, strict=True) if level > 0.1 * max(levels)]
    return rms([s for f in keep for s in f])


# ---- noise generators ---------------------------------------------------------------------

def compressor_hum(n: int, rng: random.Random) -> list[float]:
    """Mains-related hum: 50 Hz harmonics with a slow load wobble and a little broadband."""
    base = 50 * (1 + rng.uniform(-0.01, 0.01))
    phases = [rng.uniform(0, 2 * math.pi) for _ in range(12)]
    wobble = rng.uniform(2.0, 4.0)
    out = []
    for i in range(n):
        t = i / RATE
        am = 1 + 0.3 * math.sin(2 * math.pi * wobble * t)
        v = sum(math.sin(2 * math.pi * base * h * t + phases[h - 1]) / h ** 0.8
                for h in range(1, 13))
        out.append(am * v + 0.05 * rng.gauss(0, 1))
    return out


def fan_broadband(n: int, rng: random.Random) -> list[float]:
    """Pink-ish broadband (Paul Kellet's filter) with a bump near 300 Hz for the fan's body."""
    b0 = b1 = b2 = 0.0
    lp = 0.0
    out = []
    for _ in range(n):
        w = rng.gauss(0, 1)
        b0 = 0.99765 * b0 + w * 0.0990460
        b1 = 0.96300 * b1 + w * 0.2965164
        b2 = 0.57000 * b2 + w * 1.0526913
        pink = b0 + b1 + b2 + w * 0.1848
        lp += 0.12 * (pink - lp)  # one-pole low pass pushes energy below ~300 Hz
        out.append(pink + 1.5 * lp)
    return out


def impulsive_clatter(n: int, rng: random.Random) -> list[float]:
    """Metal clatter: random hits, each a decaying resonance between 800 and 4000 Hz."""
    out = [0.0] * n
    t = 0
    while t < n:
        t += int(rng.expovariate(4.0) * RATE)  # about four hits a second
        freq = rng.uniform(800, 4000)
        decay = rng.uniform(0.015, 0.04) * RATE
        amp = rng.uniform(0.3, 1.0)
        for k in range(min(int(decay * 6), n - t)):
            if t + k >= n:
                break
            out[t + k] += amp * math.exp(-k / decay) * math.sin(2 * math.pi * freq * k / RATE)
    return out


def crowd_babble(n: int, rng: random.Random, voices: list[list[float]]) -> list[float]:
    """Several other speakers at once: the given clips looped at random offsets and speeds.
    With no clips (no synthetic voices available) it is band-limited modulated noise instead,
    which is not speech and is reported as such by the caller."""
    if not voices:
        out, lp = [], 0.0
        for i in range(n):
            lp += 0.35 * (rng.gauss(0, 1) - lp)
            out.append(lp * (1 + 0.8 * math.sin(2 * math.pi * 4 * i / RATE)))
        return out
    out = [0.0] * n
    for clip in voices:
        offset = rng.randrange(len(clip))
        for i in range(n):
            out[i] += clip[(offset + i) % len(clip)]
    return out


def make_noise(kind: str, n: int, seed: int,
               voices: list[list[float]] | None = None) -> list[float]:
    rng = random.Random(f"{kind}:{seed}")
    if kind == "compressor_hum":
        return compressor_hum(n, rng)
    if kind == "fan_broadband":
        return fan_broadband(n, rng)
    if kind == "impulsive_clatter":
        return impulsive_clatter(n, rng)
    if kind == "crowd_babble":
        return crowd_babble(n, rng, voices or [])
    raise ValueError(kind)


def mix_at_snr(speech: list[float], noise: list[float], snr_db: float) -> list[float]:
    """Noise scaled so that active speech RMS over noise RMS equals `snr_db`; peaks are scaled
    down together if the sum would clip, which keeps the ratio."""
    n = len(speech)
    noise = [noise[i % len(noise)] for i in range(n)]
    gain = active_rms(speech) / (rms(noise) * 10 ** (snr_db / 20)) if rms(noise) else 0.0
    mixed = [s + gain * x for s, x in zip(speech, noise, strict=True)]
    peak = max((abs(v) for v in mixed), default=0.0)
    scale = 0.9 / peak if peak > 0.9 else 1.0
    return [v * scale for v in mixed]


def measured_snr_db(speech: list[float], mixed: list[float]) -> float:
    """SNR recovered from the mix: speech is known, so the residual is the noise."""
    scale = sum(m * s for m, s in zip(mixed, speech, strict=True)) / max(
        sum(s * s for s in speech), 1e-12)
    residual = [m - scale * s for m, s in zip(mixed, speech, strict=True)]
    return 20 * math.log10(active_rms([scale * s for s in speech]) / max(rms(residual), 1e-12))
