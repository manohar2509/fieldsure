"""The ADK implementation of `LiveModelAdapter`.

One `LlmAgent` in `Runner.run_live`. This module turns ADK events into reducer events and our
calls into `LiveRequestQueue` calls. It is the only voice module that imports ADK, apart from
the session store.

What the spike found (docs/runbook.md, "Voice spike"):
- ADK handles the provider's `go_away` itself. It reconnects with the resumption handle about
  50 ms later and never yields the event, so this adapter cannot see it. The reducer renews the
  connection on its own timer instead.
- `voice_activity` and `interrupted` arrive together when the model is speaking, and
  `voice_activity` also arrives when it is not. It is the earliest speech boundary.
- The Live connection needs the ADK session to exist first. Creating that session on Agent
  Engine takes about 1.6 s, so the session service creates it in the background (see
  `session_store.DeferredCreateSessionService`) and this adapter never waits for it.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.events.event import Event as AdkEvent
from google.adk.models.base_llm import BaseLlm
from google.genai import types

from services.core.voice import messages as m
from services.core.voice.messages import Event, Mode

log = logging.getLogger(__name__)

_SECONDS = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*s?\s*$")


def _seconds(value: Any) -> float | None:
    """Durations arrive as strings such as "30s" or "0.200s"."""
    if value is None:
        return None
    if hasattr(value, "total_seconds"):
        return float(value.total_seconds())
    found = _SECONDS.match(str(value))
    return float(found.group(1)) if found else None


def build_run_config(mode: Mode) -> RunConfig:
    """Audio replies, transcripts both ways, resumption and context compression (arch. section 4).

    The voice-activity mode is fixed when the Live session opens, so push to talk and
    always-listening are two different session configurations (spike result b).
    """
    cfg: dict[str, Any] = {
        "streaming_mode": StreamingMode.BIDI,
        "response_modalities": [types.Modality.AUDIO],
        "input_audio_transcription": types.AudioTranscriptionConfig(),
        "output_audio_transcription": types.AudioTranscriptionConfig(),
        "session_resumption": types.SessionResumptionConfig(),
        "context_window_compression": types.ContextWindowCompressionConfig(
            sliding_window=types.SlidingWindow()
        ),
        "explicit_vad_signal": True,
    }
    if mode is Mode.PTT:
        cfg["realtime_input_config"] = types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        )
    return RunConfig(**cfg)


def translate(ev: AdkEvent, at: float, turn: int) -> list[Event]:
    """One ADK event as zero or more reducer events. `turn` is the turn generation that a tool
    call made now belongs to. The order is: speech boundary, transcripts, tools, audio, usage,
    then turn end, so a reducer sees the cause before the effect."""
    out: list[Event] = []
    va = ev.voice_activity
    if va is not None and va.voice_activity_type in (
        types.VoiceActivityType.ACTIVITY_START, types.VoiceActivityType.ACTIVITY_END
    ):
        out.append(m.VoiceActivity(
            start=va.voice_activity_type == types.VoiceActivityType.ACTIVITY_START,
            audio_offset_s=_seconds(va.audio_offset), at=at))
    if ev.interrupted:
        out.append(m.Interrupted(at=at))
    if ev.input_transcription and ev.input_transcription.text is not None:
        out.append(m.InputTranscript(ev.input_transcription.text,
                                     bool(ev.input_transcription.finished), at))
    if ev.output_transcription and ev.output_transcription.text is not None:
        out.append(m.OutputTranscript(ev.output_transcription.text,
                                      bool(ev.output_transcription.finished), at))
    for part in (ev.content.parts or []) if ev.content else []:
        if part.function_call is not None:
            call = part.function_call
            out.append(m.ToolCallRequested(call.id or call.name or "", call.name or "", turn, at))
        elif part.function_response is not None:
            resp = part.function_response
            reply = resp.response if isinstance(resp.response, dict) else {}
            phase = reply.get("phase")
            out.append(m.ToolCallFinished(
                resp.id or resp.name or "", phase if isinstance(phase, str) else None, at,
                name=resp.name or "",
                error_code=reply.get("code") if reply.get("ok") is False else None,
                say_aloud=reply.get("say_aloud")))
        elif part.inline_data is not None and part.inline_data.data:
            out.append(m.ModelAudio(part.inline_data.data, at))
    if ev.go_away is not None:
        out.append(m.GoAway(_seconds(ev.go_away.time_left) or 0.0, at))
    if ev.usage_metadata is not None:
        out.append(_usage(ev.usage_metadata, at))
    if ev.turn_complete:
        status = ev.interaction_status
        out.append(m.TurnComplete(
            None if status is None else {"IDLE": "idle", "IN_PROGRESS": "in_progress"}.get(
                status.value if hasattr(status, "value") else str(status)),
            at))
    if ev.error_code or ev.error_message:
        out.append(m.LiveDisconnected(f"{ev.error_code}: {ev.error_message}", at))
    return out


def _usage(u: types.GenerateContentResponseUsageMetadata, at: float) -> m.Usage:
    """Token counts by direction and modality. The totals alone do not price audio."""
    def by_modality(details, wanted: str) -> int:
        return sum(d.token_count or 0 for d in details or [] if str(d.modality).endswith(wanted))

    return m.Usage(
        prompt_audio=by_modality(u.prompt_tokens_details, "AUDIO"),
        prompt_text=by_modality(u.prompt_tokens_details, "TEXT"),
        output_audio=by_modality(u.candidates_tokens_details, "AUDIO"),
        output_text=by_modality(u.candidates_tokens_details, "TEXT"),
        thoughts=u.thoughts_token_count or 0,
        cached=u.cached_content_token_count or 0,
        at=at,
    )


def _is_model_output(ev: AdkEvent) -> bool:
    return bool(ev.output_transcription or ev.get_function_calls() or (
        ev.content and any(p.inline_data for p in ev.content.parts or [])))


class AdkLiveConnection:
    """One `run_live` call, pumped into a queue of reducer events."""

    def __init__(
        self,
        runner: Any,
        *,
        user_id: str,
        session_id: str,
        run_config: RunConfig,
        clock: Callable[[], float] = time.monotonic,
        turn_source: Callable[[], int] = lambda: 0,
        on_model_event: Callable[[], None] = lambda: None,
        on_close: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._on_model_event = on_model_event
        self._on_close = on_close
        self._close_task: asyncio.Task[None] | None = None
        self._queue = LiveRequestQueue()
        self._out: asyncio.Queue[Event | None] = asyncio.Queue()
        self._clock = clock
        self._turn = turn_source
        self._closing = False
        self._ready = asyncio.Event()
        self._ready_error: str | None = None
        self._task = asyncio.create_task(
            self._pump(runner, user_id, session_id, run_config), name=f"live-{session_id}")

    async def _pump(self, runner: Any, user_id: str, session_id: str, cfg: RunConfig) -> None:
        reason = "ended"
        try:
            async for ev in runner.run_live(
                user_id=user_id, session_id=session_id, live_request_queue=self._queue,
                run_config=cfg,
            ):
                if ev.error_code or ev.error_message:
                    self._ready_error = "Live provider rejected initialization"
                    self._ready.set()
                elif (_is_model_output(ev) or ev.live_session_resumption_update is not None
                      or ev.usage_metadata is not None or ev.turn_complete):
                    self._ready.set()
                if _is_model_output(ev):
                    self._on_model_event()  # ADK runs a tool only after we let go of the event
                for item in translate(ev, self._clock(), self._turn()):
                    await self._out.put(item)
                    # Runner resumes function execution when this yielded ADK event is
                    # released. Wait until the gateway handled each translated event,
                    # especially its database turn fence, before advancing the runner.
                    await self._out.join()
        except asyncio.CancelledError:
            reason = "closed"
            raise
        except Exception as exc:  # the stream broke: tell the reducer, never raise into the app
            log.warning("live stream failed: %r", exc)
            reason = f"error: {exc!r}"
        finally:
            if not self._ready.is_set():
                self._ready_error = "Live provider ended before readiness"
                self._ready.set()
            await self._out.put(m.LiveDisconnected("closed" if self._closing else reason,
                                                   self._clock()))
            await self._out.put(None)

    async def wait_ready(self) -> None:
        """Require provider-origin evidence, not just a scheduled run_live task."""
        await asyncio.wait_for(self._ready.wait(), timeout=20)
        if self._ready_error is not None:
            raise ConnectionError(self._ready_error)

    async def events(self) -> AsyncIterator[Event]:
        while (item := await self._out.get()) is not None:
            try:
                yield item
            finally:
                # Gateway asks for the next item only after reducer actions complete.
                # Cancellation also acknowledges a yielded item; close() cancels any
                # producer still waiting without requiring another model response.
                self._out.task_done()

    async def send_audio(self, pcm16_16k: bytes) -> None:
        self._queue.send_realtime(types.Blob(data=pcm16_16k, mime_type="audio/pcm;rate=16000"))

    async def send_text(self, text: str) -> None:
        self._queue.send_content(types.Content(role="user", parts=[types.Part(text=text)]))

    async def activity_start(self) -> None:
        self._queue.send_activity_start()

    async def activity_end(self) -> None:
        self._queue.send_activity_end()

    async def close(self) -> None:
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
        await asyncio.shield(self._close_task)

    async def _close(self) -> None:
        self._closing = True
        self._queue.close()
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self._task
        if self._on_close is not None:
            try:
                await asyncio.wait_for(self._on_close(), timeout=5)
            except Exception:
                log.warning("ADK session cleanup did not complete", exc_info=True)


class AdkLiveAdapter:
    """Opens Live sessions for one agent. `runner` is an ADK `Runner` (or a fake with the same
    `run_live` signature in tests). The session itself is created by the session service."""

    def __init__(
        self,
        runner: Any,
        *,
        session_service: Any,
        app_name: str,
        clock: Callable[[], float] = time.monotonic,
        turn_source: Callable[[], int] = lambda: 0,
        on_model_event: Callable[[], None] = lambda: None,
        session_state: Callable[[], dict] = dict,
    ) -> None:
        self._on_model_event = on_model_event
        self._runner = runner
        self._svc = session_service
        self._app = app_name
        self._clock = clock
        self._turn = turn_source
        self._state = session_state

    async def open(
        self, *, user_id: str, session_id: str, mode: Mode, first_turn: str | None = None
    ) -> AdkLiveConnection:
        # The session service answers at once and writes the remote session in the background,
        # so this is not on the critical path (about 1.6 s on Agent Engine otherwise).
        await self._svc.create_session(
            app_name=self._app, user_id=user_id, session_id=session_id, state=self._state())
        conn = AdkLiveConnection(
            self._runner, user_id=user_id, session_id=session_id,
            run_config=build_run_config(mode), clock=self._clock, turn_source=self._turn,
            on_model_event=self._on_model_event,
            on_close=lambda: self._close_store(user_id, session_id))
        if first_turn:
            await conn.send_text(first_turn)  # the queue holds it until the socket is up
        return conn

    async def _close_store(self, user_id: str, session_id: str) -> None:
        try:
            flush = getattr(self._svc, "flush_session", None)
            if flush is not None:
                await flush(app_name=self._app, user_id=user_id, session_id=session_id)
        finally:
            # DatabaseSessionService owns an async engine. Dispose its idle pool after
            # this stream; the same service may reconnect on application renewal.
            close = getattr(self._svc, "close", None)
            if close is not None:
                await close()


def build_agent(
    *, model: str | BaseLlm, instruction: str, tools: list, before_tool_callback: Any,
    after_tool_callback: Any = None,
) -> LlmAgent:
    """The one agent: no sub-agents, no transfer, no graph (architecture section 1)."""
    return LlmAgent(
        name="fieldsure_voice", model=model, instruction=instruction, tools=tools,
        before_tool_callback=before_tool_callback, after_tool_callback=after_tool_callback,
    )
