"""The thin executor around the reducer.

It owns one voice session: it opens the Live connection, feeds every event (model, browser,
domain, timer) through `on_event` one at a time, and performs the actions that come back. It
holds no rules. If it needs an `if` about confirmation or turns, that `if` belongs in the reducer.

The browser and the database are reached only through `Ports`, so the gateway runs in tests
with a fake Live source and fake ports. The WebSocket route and the Postgres ports are glue
for the app layer.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from services.core.understanding.transcript import is_non_speech
from services.core.voice import messages as m
from services.core.voice.guardrails import server_tools
from services.core.voice.idle import IdlePolicy
from services.core.voice.latency import LatencyMeter
from services.core.voice.live import LiveConnection, LiveModelAdapter
from services.core.voice.messages import Event, Mode
from services.core.voice.reducer import VoiceState, on_event
from services.core.voice.tools import SessionRuntime
from services.core.voice.usage_log import UsageSink, UsageTally

log = logging.getLogger(__name__)
TICK_S = 1.0


class Ports(Protocol):
    """Everything the gateway does outside the Live connection."""

    async def transcript(self, role: str, text: str, finished: bool) -> None: ...
    async def begin_playback(self, id: str, tap_only: bool = False) -> None: ...
    async def play(self, data: bytes) -> None: ...
    async def flush_playback(self) -> None: ...
    async def show_tap(self, reason: str) -> None: ...
    async def advance_turn(self, session_id: str) -> int:
        """`domain.sessions.advance_turn`. Returns the new turn generation."""
        ...
    async def arm_window(self, action: m.ArmWindow) -> None: ...
    async def close_window(self, action: m.CloseWindow) -> None: ...
    async def submit_confirmation(self, action: m.SubmitConfirmation) -> None:
        """Write the confirmation and commit. Reports back with a `commit.done` or
        `commit.rejected` DomainSignal through `Gateway.feed`."""
        ...
    async def new_live_session(self, reason: str, mode: Mode) -> tuple[str, str | None]:
        """Open a new session in Postgres (new epoch, open windows closed). Returns the session
        id and the server summary to send as the first turn (None for no summary)."""
        ...
    async def session_control(
        self, action: Literal["pause", "end"], reason: str | None = None
    ) -> None: ...
    async def session_ended(self, reason: str) -> None: ...
    async def latency_sample(self, ms: int) -> None:
        """One response time: end of the technician's speech to the first agent audio."""
        ...


@dataclass
class Gateway:
    adapter: LiveModelAdapter
    ports: Ports
    runtime: SessionRuntime
    user_id: str
    clock: Callable[[], float] = time.monotonic
    mode: Mode = Mode.LISTENING
    idle: IdlePolicy | None = None  # None reads FIELDSURE_IDLE_* from the environment
    state: VoiceState = field(init=False)
    dropped_mic_frames: int = 0
    actions_seen: deque[m.Action] = field(default_factory=lambda: deque(maxlen=256))
    usage_sink: UsageSink | None = None
    usage_trace: bool = False

    def __post_init__(self) -> None:
        if self.idle is None:
            self.idle = IdlePolicy.from_env(os.environ)
        self.state = VoiceState.start(self.clock(), self.mode, self.idle)
        self._inbox: asyncio.Queue[Event | None] = asyncio.Queue(maxsize=256)
        self._conn: LiveConnection | None = None
        self._pump: asyncio.Task[None] | None = None
        self._ticker: asyncio.Task[None] | None = None
        self._done = asyncio.Event()
        self._submissions: set[asyncio.Task[None]] = set()
        self.usage = UsageTally(self.runtime.work_order_id, self.clock, self.usage_sink,
                                trace=self.usage_trace)
        self._latency = LatencyMeter()

    # ---- inputs from outside the model ------------------------------------------------

    def feed(self, event: Event) -> None:
        """Browser messages and domain signals come in here. Stamps the time if missing."""
        if getattr(event, "at", 1.0) == 0.0:
            event = replace(event, at=self.clock())
        if isinstance(event, m.MicAudio) and self._inbox.qsize() >= self._inbox.maxsize * 3 // 4:
            # A slow database call or a renewal must not turn 50 audio frames a second into a
            # crash. Audio is lossy, controls are not, so audio is dropped first.
            self.dropped_mic_frames += 1
            return
        self._inbox.put_nowait(event)

    # ---- life cycle -------------------------------------------------------------------

    async def start(self, first_turn: str | None = None) -> None:
        self.usage.open(self.runtime.session_id)
        self._conn = await self.adapter.open(
            user_id=self.user_id, session_id=self.runtime.session_id, mode=self.mode,
            first_turn=first_turn)
        self._pump = asyncio.create_task(self._pump_model(self._conn))
        if self._ticker is None:
            self._ticker = asyncio.create_task(self._tick())

    async def run(self) -> None:
        """Process events until the session ends."""
        while not self._done.is_set():
            event = await self._inbox.get()
            if event is None:
                break
            try:
                if (isinstance(event, m.InputTranscript) and self.runtime.require_capture
                        and not self.runtime.capture_seen):
                    continue  # A restored provider transcript is not fresh technician speech.
                if isinstance(event, m.DomainSignal) and event.kind in (
                        "draft.patched", "approval.requested", "approval.decided",
                        "approval.superseded", "commit.done", "confirmation.window"):
                    refresh = getattr(self.adapter, "refresh", None)
                    if refresh is not None:
                        current = await refresh()
                        if current:
                            draft = current.get("draft") or {}
                            if event.draft_id and event.draft_id != draft.get("draft_id"):
                                continue
                            if event.version is not None and event.version != draft.get("version"):
                                continue
                            # Delayed notifications must not regress the reducer or claim an
                            # approval that was superseded before this connection observed it.
                            if event.kind == "draft.patched" and current["phase"] != "DRAFTING":
                                continue
                            if (event.kind == "approval.decided"
                                    and event.data.get("decision") == "approved"
                                    and current["phase"] != "APPROVED"):
                                continue
                if isinstance(event, (m.InputTranscript, m.OutputTranscript)):
                    if isinstance(event, m.InputTranscript) and event.finished:
                        # Only a current finalized utterance can reopen mutation permissions.
                        # A finished transcript comes from this Live connection and is itself
                        # evidence of fresh technician speech when no activity burst was
                        # reported. If bursts do exist, accept only a transcript for the sole
                        # current burst; an older delayed transcript must not unlock the guard.
                        bursts = self.state.bursts
                        fresh = not bursts or (
                            len(bursts) == 1 and bursts[0].turn == self.state.turn
                            and event.at >= bursts[0].started_at
                        )
                        if fresh and event.text.strip() and not is_non_speech(event.text):
                            if not self.runtime.accept_input(event.text):
                                await self.ports.flush_playback()
                                # An unrelated transcript must not reach the confirmation matcher.
                                self.state, refused_actions = on_event(
                                    self.state, m.BrowserInterrupt(at=event.at))
                                for refused_action in refused_actions:
                                    await self._execute(refused_action)
                                self.runtime.input_blocked = True
                                self.runtime.permitted_tools = server_tools("rejected-input")
                                await self.ports.session_ended("rejected_input")
                                await self.ports.session_control("pause")
                                self.state = replace(self.state, closed=True, connected=False)
                                break
                            self.runtime.opening_wait = False
                    await self.ports.transcript(
                        "user" if isinstance(event, m.InputTranscript) else "model",
                        event.text, event.finished)
                self.usage.observe(event)
                ms = self._latency.observe(event)
                if ms is not None:
                    await self.ports.latency_sample(ms)
                self.state, actions = on_event(self.state, event)
                for action in actions:
                    self.actions_seen.append(action)
                    await self._execute(action)
                if self.state.closed:
                    break
            finally:
                self._inbox.task_done()
        await self.stop()

    async def wait_ready(self) -> None:
        """Production ADK confirms provider activity; disposable fakes may open immediately."""
        wait = getattr(self._conn, "wait_ready", None)
        if wait is not None:
            await wait()

    async def stop(self) -> None:
        self._done.set()
        self.usage.close()
        for task in (self._pump, self._ticker):
            if task is not None:
                task.cancel()
        for task in (self._pump, self._ticker):
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
        # A commit already executing owns its transaction. Let it finish and retrieve its
        # result even when the browser disconnected; cancellation cannot undo a thread's SQL.
        if self._submissions:
            await asyncio.shield(asyncio.gather(*self._submissions, return_exceptions=True))

    async def _pump_model(self, conn: LiveConnection) -> None:
        async for event in conn.events():
            self._inbox.put_nowait(event)
            # ADK resumes tool execution after yielding its event. Finish fence changes
            # before letting it continue, so a barge-in cannot race the tool callback.
            await self._inbox.join()

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            self._inbox.put_nowait(m.Tick(at=self.clock()))

    # ---- actions ------------------------------------------------------------------------

    async def _execute(self, action: m.Action) -> None:
        conn = self._conn
        match action:
            case m.SendAudio(data) if conn:
                await conn.send_audio(data)
            case m.PlayAudio(data):
                if not self.runtime.input_blocked:
                    await self.ports.play(data)
            case m.FlushPlayback():
                await self.ports.flush_playback()
            case m.SendActivityStart() if conn:
                await conn.activity_start()
            case m.SendActivityEnd() if conn:
                await conn.activity_end()
            case m.AdvanceTurn(turn):
                real = await self.ports.advance_turn(self.runtime.session_id)
                self.runtime.user_spoke(real)
                if real != turn:
                    log.warning("turn counters differ: reducer %s, database %s", turn, real)
            case m.InjectText(text, key) if conn:
                permissions = server_tools(key)
                if permissions is not None:
                    self.runtime.permitted_tools = permissions
                self.runtime.server_inputs.append(text)
                await conn.send_text(text)
            case m.BeginPlayback(id, tap_only):
                if self.runtime.require_capture:
                    self.runtime.capture_seen = False
                await self.ports.begin_playback(id, tap_only)
            case m.ArmWindow():
                await self.ports.arm_window(action)
            case m.CloseWindow():
                await self.ports.close_window(action)
            case m.SubmitConfirmation():
                # Runs on its own so a slow commit never blocks audio or barge-in.
                task = asyncio.create_task(self.ports.submit_confirmation(action))
                self._submissions.add(task)
                task.add_done_callback(self._submission_finished)
            case m.ShowTapConfirm(reason):
                await self.ports.show_tap(reason)
            case m.RejectToolCall(call_id, code):
                log.info("tool call %s rejected by the reducer: %s", call_id, code)
            case m.RenewLive(reason, mode):
                await self._renew(reason, mode)
            case m.SessionControl(command):
                await self.ports.session_control(command, action.reason)
            case m.CloseSession(reason):
                await self.ports.session_ended(reason)
            case m.Log(message):
                log.info(message)
            case _:
                pass

    def _submission_finished(self, task: asyncio.Task[None]) -> None:
        self._submissions.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("confirmation submission failed", exc_info=task.exception())

    async def _renew(self, reason: str, mode: Mode) -> None:
        """Close this Live session and open the next one, starting with a server summary."""
        old = self._conn
        old_pump = self._pump
        self._conn = None
        if old_pump is not None:
            old_pump.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await old_pump
        if old is not None:
            await old.close()
        session_id, summary = await self.ports.new_live_session(reason, mode)
        self.runtime.session_id = session_id
        self.runtime.user_spoke(0)
        self.state = replace(self.state, turn=0)
        self.mode = mode
        await self.start(first_turn=summary)
        # Renewal runs inside the inbox executor. Publish completion before returning to
        # controls accumulated while open() awaited, so they see the new effective mode.
        self.state, actions = on_event(self.state, m.LiveReconnected(mode=mode, at=self.clock()))
        for action in actions:
            await self._execute(action)
