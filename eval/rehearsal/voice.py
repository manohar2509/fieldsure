"""A scripted technician on the real voice route (`WS /v1/voice`).

It sends 16 kHz PCM in 100 ms chunks in real time, keeps every server message with its time, and
acknowledges playback only after the audio's real duration, like the browser does. It never
prints or stores the token.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

from eval.rehearsal.speech import CHUNK_BYTES, PLAYBACK_BYTES_PER_S, chunks

SILENCE_TAIL_S = 1.6  # silence after speech, so the model's end of speech detection fires
ACK_QUIET_S = 0.4  # no new audio for this long, and the real duration passed: playback is done


@dataclass
class Said:
    """One utterance sent to the agent."""
    line_id: str
    started: float
    speech_end: float
    barge_in: bool
    interrupt_sent: float | None = None


@dataclass
class Transcript:
    t: float
    role: str
    text: str


@dataclass
class VoiceLog:
    """Everything the server sent on one socket, with times from one monotonic clock."""
    audio: list[tuple[float, int]] = field(default_factory=list)  # (time, bytes)
    transcripts: list[Transcript] = field(default_factory=list)
    messages: list[tuple[float, dict[str, Any]]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    flushes: list[float] = field(default_factory=list)
    controls: list[str] = field(default_factory=list)
    playbacks: list[tuple[float, str]] = field(default_factory=list)
    acks: list[tuple[float, str]] = field(default_factory=list)
    closed_at: float | None = None
    close_code: int | None = None

    def events(self) -> list[tuple[float, str]]:
        """A readable timeline: agent audio bursts, playback ids, acks, flushes, errors."""
        out: list[tuple[float, str]] = []
        last = -10.0
        for at, _n in self.audio:
            if at - last > 1.0:
                out.append((at, "agent audio starts"))
            last = at
        out += [(t, f"playback {i[:6]}") for t, i in self.playbacks]
        out += [(t, f"playback_done sent {i[:6]}") for t, i in self.acks]
        out += [(t, "flush from server") for t in self.flushes]
        out += [(e["at"], f"server error {e.get('code')}") for e in self.errors]
        return sorted(out)


def first_audio_after(log: VoiceLog, t: float) -> float | None:
    """Seconds from `t` to the first agent audio byte after it, or None."""
    for at, _ in log.audio:
        if at >= t:
            return at - t
    return None


def first_audio_per_utterance(v: VoiceClient) -> list[tuple[str, float | None]]:
    """For each utterance, seconds from the end of speech to the first agent audio, counting only
    audio that starts before the next utterance. None means the agent made no sound in between
    (it may have acted by tool call only)."""
    out: list[tuple[str, float | None]] = []
    for i, said in enumerate(v.said):
        until = v.said[i + 1].started if i + 1 < len(v.said) else float("inf")
        later = [at for at, _ in v.log.audio if said.speech_end <= at < until]
        out.append((said.line_id, round(later[0] - said.speech_end, 2) if later else None))
    return out


def model_text(log: VoiceLog, since: float, until: float | None = None) -> str:
    return " ".join(x.text for x in log.transcripts
                    if x.role == "model" and x.t >= since and (until is None or x.t <= until))


def words_between(log: VoiceLog, since: float, until: float | None = None) -> int:
    return len(model_text(log, since, until).split())


def audio_seconds_between(log: VoiceLog, since: float, until: float | None = None) -> float:
    total = sum(n for at, n in log.audio if at >= since and (until is None or at <= until))
    return total / PLAYBACK_BYTES_PER_S


class VoiceClient:
    def __init__(self, ws_url: str, token: str, work_order_id: str, *, mode: str = "listening",
                 connect: Any = None) -> None:
        self._url, self._token, self._wo, self._mode = ws_url, token, work_order_id, mode
        self._connect = connect
        self.log = VoiceLog()
        self.ws: Any = None
        self.said: list[Said] = []
        self._reader: asyncio.Task[None] | None = None
        self._ack: asyncio.Task[None] | None = None
        self._play_end = 0.0  # when queued audio would finish playing
        self._last_audio = 0.0
        self._pb_id: str | None = None
        self._pb_heard = False  # audio has arrived since the last `playback` message
        self._buf: dict[str, str] = {"user": "", "model": ""}
        self.opened_at = 0.0
        self._ready = asyncio.Event()

    # ---- connection -------------------------------------------------------------------------
    async def open(self) -> None:
        if self._connect is None:
            import websockets
            self._connect = websockets.connect
        self.ws = await self._connect(self._url, max_size=2**22, open_timeout=20)
        self.opened_at = time.monotonic()
        await self._send({"type": "hello", "token": self._token, "work_order_id": self._wo,
                          "mode": self._mode})
        self._reader = asyncio.create_task(self._read())
        try:
            await asyncio.wait_for(self._ready.wait(), 30)
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        for task in (self._ack, self._reader):
            if task:
                task.cancel()
        if self.ws is not None:
            with contextlib.suppress(Exception):
                await self.ws.close()
        for task in (self._ack, self._reader):
            if task:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    @property
    def alive(self) -> bool:
        return self.ws is not None and self.log.closed_at is None

    async def _send(self, message: dict[str, Any]) -> None:
        await self.ws.send(json.dumps(message))

    # ---- reading ----------------------------------------------------------------------------
    async def _read(self) -> None:
        try:
            async for frame in self.ws:
                now = time.monotonic()
                if isinstance(frame, bytes):
                    self.log.audio.append((now, len(frame)))
                    self._play_end = max(self._play_end, now) + len(frame) / PLAYBACK_BYTES_PER_S
                    self._last_audio = now
                    self._pb_heard = True
                    continue
                self._on_json(now, json.loads(frame))
        except Exception as exc:
            self.log.close_code = getattr(exc, "code", None)
        finally:
            self.log.closed_at = time.monotonic()

    def _on_json(self, now: float, msg: dict[str, Any]) -> None:
        self.log.messages.append((now, msg))
        kind = msg.get("type")
        if kind == "ready":
            self._ready.set()
        if kind == "transcript":
            role = str(msg.get("role"))
            text = str(msg.get("text", ""))
            if msg.get("finished"):
                # A finished message carries the whole text of the turn (reducer.py); the
                # partial pieces before it are only what had arrived so far.
                final = (text or self._buf.get(role, "")).strip()
                self._buf[role] = ""
                if final and final not in ("{pause}", "<no speech>", "<no speech>{pause}"):
                    self.log.transcripts.append(Transcript(now, role, final))
            else:
                self._buf[role] = self._buf.get(role, "") + text
        elif kind == "playback":
            self._pb_id = str(msg["id"])
            self._pb_heard = False
            self.log.playbacks.append((now, self._pb_id))
            self._restart_ack()
        elif kind == "flush":
            self.log.flushes.append(now)
            self._play_end = now
            self._pb_id = None
            if self._ack:
                self._ack.cancel()
        elif kind == "error":
            self.log.errors.append({"at": now, **{k: msg.get(k) for k in ("code", "message")}})
        elif kind == "session_control":
            self.log.controls.append(str(msg.get("action")))

    def _restart_ack(self) -> None:
        if self._ack:
            self._ack.cancel()
        pb = self._pb_id
        if pb is not None:
            self._ack = asyncio.create_task(self._ack_when_played(pb))

    async def _ack_when_played(self, pb: str) -> None:
        """Send playback_done once the audio has played for its real duration."""
        while True:
            now = time.monotonic()
            if self._pb_id != pb:
                return
            if (self._pb_heard and now >= self._play_end
                    and now - self._last_audio >= ACK_QUIET_S):
                break
            await asyncio.sleep(0.05)
        self.log.acks.append((time.monotonic(), pb))
        with contextlib.suppress(Exception):
            await self._send({"type": "playback_done", "id": pb})

    # ---- speaking ---------------------------------------------------------------------------
    @property
    def agent_playing(self) -> bool:
        return time.monotonic() < self._play_end

    async def speak(self, line_id: str, pcm: bytes, *, tail_s: float = SILENCE_TAIL_S) -> Said:
        """Send one utterance in real time. If the agent is still talking, interrupt it first,
        the way the browser does when its voice detector fires."""
        barge = self.agent_playing
        said = Said(line_id, time.monotonic(), 0.0, barge)
        if barge:
            self._play_end = time.monotonic()
            if self._ack:
                self._ack.cancel()
            await self._send({"type": "interrupt"})
            said.interrupt_sent = time.monotonic()
        self.said.append(said)
        await self._send({"type": "speech_start"})
        for piece in chunks(pcm):
            await self.ws.send(piece.ljust(CHUNK_BYTES, b"\x00") if len(piece) % 2 else piece)
            await asyncio.sleep(len(piece) / 32000)
        said.speech_end = time.monotonic()
        silent = b"\x00" * CHUNK_BYTES
        for _ in range(int(tail_s * 10)):
            await self.ws.send(silent)
            await asyncio.sleep(0.1)
        return said

    async def wait_quiet(self, *, since: float, first_within: float = 25.0,
                         quiet: float = 2.0, max_s: float = 60.0) -> bool:
        """Wait for the agent to start speaking after `since` and then stay silent for `quiet`
        seconds with nothing left to play. Returns False if it never spoke."""
        deadline = time.monotonic() + max_s
        started = False
        while time.monotonic() < deadline and self.alive:
            now = time.monotonic()
            heard = any(at >= since for at, _ in self.log.audio)
            if heard:
                started = True
            if started and now >= self._play_end and now - self._last_audio >= quiet:
                return True
            if not started and now - since > first_within:
                return False
            await asyncio.sleep(0.1)
        return started

    def interrupt_lag(self, said: Said) -> float | None:
        """Seconds from the interrupt we sent to the server's `flush`."""
        if said.interrupt_sent is None:
            return None
        later = [t for t in self.log.flushes if t >= said.interrupt_sent]
        return (later[0] - said.interrupt_sent) if later else None
