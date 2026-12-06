"""The ADK adapter: ADK events become reducer events, and calls reach the request queue.

Uses real ADK `Event` objects and a fake runner, so nothing here calls Gemini.
"""
from __future__ import annotations

import asyncio

import pytest
from google.adk.events.event import Event as AdkEvent
from google.genai import types

from services.core.voice import messages as m
from services.core.voice.adk_adapter import (
    AdkLiveAdapter,
    AdkLiveConnection,
    build_run_config,
    translate,
)
from services.core.voice.messages import Mode


def ev(**kw) -> AdkEvent:
    return AdkEvent(author="agent", **kw)


def audio(data=b"pcm") -> types.Content:
    return types.Content(role="model", parts=[types.Part(
        inline_data=types.Blob(data=data, mime_type="audio/pcm;rate=24000"))])


def test_audio_becomes_model_audio():
    assert translate(ev(content=audio(b"xyz")), 5.0, 0) == [m.ModelAudio(b"xyz", 5.0)]


def test_voice_activity_start_and_end_carry_the_offset():
    start = ev(voice_activity=types.VoiceActivity(
        voice_activity_type=types.VoiceActivityType.ACTIVITY_START, audio_offset="0.200s"))
    end = ev(voice_activity=types.VoiceActivity(
        voice_activity_type=types.VoiceActivityType.ACTIVITY_END, audio_offset="6.720s"))
    assert translate(start, 1.0, 0) == [m.VoiceActivity(True, 0.2, 1.0)]
    assert translate(end, 2.0, 0) == [m.VoiceActivity(False, 6.72, 2.0)]


def test_an_unspecified_voice_activity_type_is_dropped():
    unknown = ev(voice_activity=types.VoiceActivity(
        voice_activity_type=types.VoiceActivityType.TYPE_UNSPECIFIED))
    assert translate(unknown, 1.0, 0) == []


def test_interrupted_and_turn_complete():
    assert translate(ev(interrupted=True), 1.0, 0) == [m.Interrupted(1.0)]
    assert translate(ev(turn_complete=True), 1.0, 0) == [m.TurnComplete(None, 1.0)]


def test_interaction_status_is_passed_on_when_the_model_reports_it():
    done = ev(turn_complete=True, interaction_status=types.InteractionStatus.IDLE)
    more = ev(turn_complete=True, interaction_status=types.InteractionStatus.IN_PROGRESS)
    assert translate(done, 1.0, 0) == [m.TurnComplete("idle", 1.0)]
    assert translate(more, 1.0, 0) == [m.TurnComplete("in_progress", 1.0)]


def test_transcripts_keep_their_finished_flag():
    got = translate(ev(
        input_transcription=types.Transcription(text="3 किलो", finished=True),
        output_transcription=types.Transcription(text="ok ", finished=False)), 1.0, 0)
    assert got == [m.InputTranscript("3 किलो", True, 1.0), m.OutputTranscript("ok ", False, 1.0)]


def test_an_unfinished_transcript_with_no_flag_is_not_finished():
    got = translate(ev(input_transcription=types.Transcription(text="haan")), 1.0, 0)
    assert got == [m.InputTranscript("haan", False, 1.0)]


def test_tool_calls_carry_the_turn_the_response_started_under():
    call = ev(content=types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(id="c1", name="apply_draft_patch", args={}))]))
    done = ev(content=types.Content(role="user", parts=[types.Part(
        function_response=types.FunctionResponse(id="c1", name="apply_draft_patch",
                                                 response={"ok": True}))]))
    assert translate(call, 1.0, 4) == [m.ToolCallRequested("c1", "apply_draft_patch", 4, 1.0)]
    assert translate(done, 2.0, 4) == [m.ToolCallFinished(
        "c1", None, 2.0, name="apply_draft_patch")]


def test_a_tool_reply_that_names_the_phase_passes_it_on():
    done = ev(content=types.Content(role="user", parts=[types.Part(
        function_response=types.FunctionResponse(
            id="c1", name="apply_draft_patch", response={"ok": True, "phase": "DRAFTING"}))]))
    assert translate(done, 2.0, 4) == [m.ToolCallFinished(
        "c1", "DRAFTING", 2.0, name="apply_draft_patch")]


def test_refused_approval_preserves_the_authoritative_spoken_reply():
    note = "Client limit daatindi. Request pampaledu. Quantity marchala?"
    done = ev(content=types.Content(role="user", parts=[types.Part(
        function_response=types.FunctionResponse(id="c1", name="request_approval", response={
            "ok": False, "code": "CLIENT_CAP_EXCEEDED", "phase": "DRAFTING",
            "say_aloud": note}))]))
    assert translate(done, 2.0, 4) == [m.ToolCallFinished(
        "c1", "DRAFTING", 2.0, name="request_approval",
        error_code="CLIENT_CAP_EXCEEDED", say_aloud=note)]


def test_go_away_time_left():
    got = translate(ev(go_away=types.LiveServerGoAway(time_left="30s")), 1.0, 0)
    assert got == [m.GoAway(30.0, 1.0)]


def test_usage_is_split_by_direction_and_kind():
    usage = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=382, candidates_token_count=54, thoughts_token_count=162,
        prompt_tokens_details=[types.ModalityTokenCount(modality=types.MediaModality.AUDIO,
                                                        token_count=145),
                               types.ModalityTokenCount(modality=types.MediaModality.TEXT,
                                                        token_count=237)],
        candidates_tokens_details=[types.ModalityTokenCount(modality=types.MediaModality.TEXT,
                                                            token_count=9),
                                   types.ModalityTokenCount(modality=types.MediaModality.AUDIO,
                                                            token_count=21)])
    assert translate(ev(usage_metadata=usage), 1.0, 0) == [
        m.Usage(prompt_audio=145, prompt_text=237, output_audio=21, output_text=9,
                thoughts=162, at=1.0)]


def test_an_error_event_means_the_connection_is_gone():
    got = translate(ev(error_code="UNAVAILABLE", error_message="down"), 1.0, 0)
    assert isinstance(got[0], m.LiveDisconnected) and "UNAVAILABLE" in got[0].reason


def test_the_cause_comes_before_the_effect_in_one_event():
    both = ev(interrupted=True, turn_complete=True, content=audio(),
              voice_activity=types.VoiceActivity(
                  voice_activity_type=types.VoiceActivityType.ACTIVITY_START))
    order = [type(x) for x in translate(both, 1.0, 0)]
    assert order == [m.VoiceActivity, m.Interrupted, m.ModelAudio, m.TurnComplete]


def test_an_event_with_nothing_we_use_gives_nothing():
    assert translate(ev(), 1.0, 0) == []


# ---- run config --------------------------------------------------------------------------

def test_always_listening_config():
    cfg = build_run_config(Mode.LISTENING)
    assert cfg.response_modalities == [types.Modality.AUDIO]
    assert cfg.input_audio_transcription is not None and cfg.output_audio_transcription is not None
    assert cfg.session_resumption is not None and cfg.context_window_compression is not None
    assert cfg.explicit_vad_signal is True
    assert cfg.realtime_input_config is None


def test_push_to_talk_config_turns_automatic_detection_off():
    cfg = build_run_config(Mode.PTT)
    assert cfg.realtime_input_config is not None
    assert cfg.realtime_input_config.automatic_activity_detection.disabled is True


# ---- the connection ----------------------------------------------------------------------

class FakeRunner:
    def __init__(self, events: list[AdkEvent], hold: bool = False, fail: bool = False) -> None:
        self.events, self.hold, self.fail = events, hold, fail
        self.calls: list[dict] = []
        self.queue = None

    async def run_live(self, **kw):
        self.calls.append(kw)
        self.queue = kw["live_request_queue"]
        for e in self.events:
            yield e
        if self.fail:
            raise ConnectionError("socket closed")
        if self.hold:
            await asyncio.sleep(3600)


async def collect(conn: AdkLiveConnection) -> list:
    return [e async for e in conn.events()]


@pytest.mark.asyncio
async def test_the_stream_ends_with_a_disconnect_event():
    runner = FakeRunner([ev(content=audio(b"a")), ev(turn_complete=True)])
    conn = AdkLiveConnection(runner, user_id="T-17", session_id="s1",
                             run_config=build_run_config(Mode.LISTENING), clock=lambda: 7.0)
    got = await collect(conn)
    assert [type(x) for x in got] == [m.ModelAudio, m.TurnComplete, m.LiveDisconnected]
    assert runner.calls[0]["user_id"] == "T-17" and runner.calls[0]["session_id"] == "s1"
    assert "session" not in runner.calls[0]  # the deprecated form is not used


@pytest.mark.asyncio
async def test_a_broken_stream_becomes_a_disconnect_not_an_exception():
    runner = FakeRunner([ev(content=audio())], fail=True)
    conn = AdkLiveConnection(runner, user_id="u", session_id="s",
                             run_config=build_run_config(Mode.LISTENING))
    got = await collect(conn)
    assert isinstance(got[-1], m.LiveDisconnected) and "socket closed" in got[-1].reason


@pytest.mark.asyncio
async def test_readiness_requires_provider_activity_and_ending_before_it_is_an_error():
    conn = AdkLiveConnection(FakeRunner([], hold=True), user_id="u", session_id="s",
                             run_config=build_run_config(Mode.LISTENING))
    waiting = asyncio.create_task(conn.wait_ready())
    await asyncio.sleep(0)
    assert not waiting.done()
    await conn.close()
    with pytest.raises(ConnectionError, match="before readiness"):
        await waiting

    conn = AdkLiveConnection(FakeRunner([ev(content=audio())], hold=True),
                             user_id="u", session_id="s2",
                             run_config=build_run_config(Mode.LISTENING))
    await asyncio.wait_for(conn.wait_ready(), 1)
    await conn.close()


@pytest.mark.asyncio
async def test_our_calls_reach_the_request_queue():
    runner = FakeRunner([], hold=True)
    conn = AdkLiveConnection(runner, user_id="u", session_id="s",
                             run_config=build_run_config(Mode.PTT))
    await asyncio.sleep(0)
    await conn.send_audio(b"pcm")
    await conn.send_text("[system] hi")
    await conn.activity_start()
    await conn.activity_end()
    q = runner.queue
    first, second, third, fourth = [await q.get() for _ in range(4)]
    assert first.blob.mime_type == "audio/pcm;rate=16000" and first.blob.data == b"pcm"
    assert second.content.parts[0].text == "[system] hi" and second.content.role == "user"
    assert third.activity_start is not None and fourth.activity_end is not None
    await conn.close()
    assert q.closed


@pytest.mark.asyncio
async def test_model_output_marks_the_response_before_it_is_queued():
    marks: list[str] = []
    runner = FakeRunner([ev(content=audio()), ev(turn_complete=True)])
    conn = AdkLiveConnection(runner, user_id="u", session_id="s",
                             run_config=build_run_config(Mode.LISTENING),
                             on_model_event=lambda: marks.append("model"))
    await collect(conn)
    assert marks == ["model"]  # audio counts, a bare turn_complete does not


@pytest.mark.asyncio
async def test_open_sends_the_summary_as_the_first_turn_and_creates_the_session_first():
    created: list[dict] = []

    class Svc:
        async def create_session(self, **kw):
            created.append(kw)

    runner = FakeRunner([], hold=True)
    adapter = AdkLiveAdapter(runner, session_service=Svc(), app_name="fieldsure",
                             session_state=lambda: {"actor": "T-17"})
    conn = await adapter.open(user_id="T-17", session_id="s2", mode=Mode.LISTENING,
                              first_turn="[system] Reconnected. Draft v3 holds R410A 3000 g.")
    await asyncio.sleep(0)
    assert created == [{"app_name": "fieldsure", "user_id": "T-17", "session_id": "s2",
                        "state": {"actor": "T-17"}}]
    first = await runner.queue.get()
    assert first.content.parts[0].text.startswith("[system] Reconnected")
    await conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_flush", [False, True])
async def test_closing_drains_history_and_disposes_store_once_even_if_flush_fails(fail_flush):
    calls = []

    class Svc:
        async def create_session(self, **kw):
            pass

        async def flush_session(self, **kw):
            calls.append(("flush", kw))
            if fail_flush:
                raise RuntimeError("history unavailable")

        async def close(self):
            calls.append(("close", None))

    adapter = AdkLiveAdapter(FakeRunner([], hold=True), session_service=Svc(), app_name="fieldsure")
    conn = await adapter.open(user_id="T-17", session_id="s2", mode=Mode.LISTENING)
    await asyncio.gather(conn.close(), conn.close())
    assert calls == [("flush", {"app_name": "fieldsure", "user_id": "T-17", "session_id": "s2"}),
                     ("close", None)]


@pytest.mark.asyncio
async def test_real_adapter_waits_for_database_turn_before_runner_resumes_tool_execution():
    from services.core.voice.gateway import Gateway
    from services.core.voice.tools import SessionRuntime
    from tests.voice.test_gateway import FakePorts

    entered = asyncio.Event()
    release = asyncio.Event()
    callback = asyncio.Event()
    observed = []
    runtime = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", begin=lambda: None,
                             make_fences=lambda conn: None)

    class Ports(FakePorts):
        async def advance_turn(self, session_id):
            entered.set()
            await release.wait()  # simulate a real database update waiting on its lock
            return await super().advance_turn(session_id)

    class Runner:
        async def run_live(self, **kwargs):
            yield ev(voice_activity=types.VoiceActivity(
                voice_activity_type=types.VoiceActivityType.ACTIVITY_START))
            # ADK's tool callback executes when its event generator resumes.
            observed.append(runtime.turn)
            callback.set()
            yield ev(content=audio())
            await asyncio.Event().wait()

    class Adapter:
        async def open(self, **kwargs):
            return AdkLiveConnection(Runner(), user_id="T-17", session_id="s1",
                                     run_config=build_run_config(Mode.LISTENING))

    gateway = Gateway(Adapter(), Ports(), runtime, "T-17")
    await gateway.start()
    consumer = asyncio.create_task(gateway.run())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        for _ in range(5):
            await asyncio.sleep(0)
        assert observed == []  # the provider cannot execute a tool under the old turn
        release.set()
        await asyncio.wait_for(callback.wait(), 1)
        assert observed == [1]
    finally:
        release.set()
        consumer.cancel()
        import contextlib
        with contextlib.suppress(asyncio.CancelledError):
            await consumer
        await asyncio.wait_for(gateway.stop(), 1)


@pytest.mark.asyncio
async def test_close_cancels_producer_waiting_for_unconsumed_event_ack():
    runner = FakeRunner([ev(content=audio())], hold=True)
    conn = AdkLiveConnection(runner, user_id="u", session_id="s",
                             run_config=build_run_config(Mode.LISTENING))
    await asyncio.sleep(0)  # producer has queued audio, with no event consumer
    await asyncio.wait_for(conn.close(), 1)
    assert conn._task.done()


def test_live_platform_configuration_uses_vertex_and_deployment_env_aliases(monkeypatch):
    from services.core.voice.platform.gcp.live import make_live_model

    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GCP_PROJECT", "synthetic-project")
    monkeypatch.setenv("GCP_REGION", "asia-south1")
    model = make_live_model("gemini-3.8-live")
    assert model.client_kwargs == {"vertexai": True, "project": "synthetic-project",
                                   "location": "asia-south1"}
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-key")
    with pytest.raises(RuntimeError, match="service-account ADC"):
        make_live_model("gemini-3.8-live")
