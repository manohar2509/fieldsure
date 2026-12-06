"""Browser wire protocol with fake Live; authentication and assignment stay server side."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from services.core.app.auth import issue_token
from services.core.db.repo.store import User, WorkOrder
from services.core.voice import messages as m
from services.core.voice.socket import receive_controls, router
from tests.voice.fake_live import FakeClock, FakeLive

KEY = "test-key-" * 8


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    app = FastAPI()
    app.include_router(router)
    app.state.engine = SimpleNamespace(begin=lambda: nullcontext(None))

    class Hub:
        @contextmanager
        def subscribe(self):
            import asyncio
            yield asyncio.Queue()
    app.state.hub = Hub()
    import time
    live = FakeLive([[m.OutputTranscript("Ready", True), m.ModelAudio(b"\0\0")]],
                    FakeClock(time.monotonic()))
    app.state.voice_adapter_factory = lambda runtime: live
    monkeypatch.setattr("services.core.voice.socket.auth.get_user_account",
                        lambda conn, actor: {"language": "en", "status": "active",
                                             "role": "technician"})
    monkeypatch.setattr("services.core.voice.socket.store.get_user",
                        lambda conn, actor: User(actor, "technician"))
    monkeypatch.setattr("services.core.voice.socket.store.get_work_order", lambda conn, job:
                        WorkOrder(job, "open", "CL-01", "VRF-02", "T-17", 650000))
    monkeypatch.setattr("services.core.voice.socket.scope_job_context",
                        lambda conn, serial_no, reply: reply.update(fitted_parts=[]))
    active = {}
    def opened(conn, actor, session):
        active[actor] = session
        return 1
    monkeypatch.setattr("services.core.voice.socket.sessions.open_session", opened)
    monkeypatch.setattr("services.core.voice.socket.sessions.PgFences.active_session",
                        lambda self, actor: active.get(actor))
    monkeypatch.setattr("services.core.voice.socket.conversations.bind", lambda *a, **kw: "C-1")
    monkeypatch.setattr("services.core.voice.socket.conversations.release", lambda *a: None)
    monkeypatch.setattr("services.core.voice.socket.erp_deliveries.refused_authorisation",
                        lambda *a: None)
    monkeypatch.setattr("services.core.voice.socket.pending_pickup_names", lambda *a: [])
    monkeypatch.setattr(
        "services.core.voice.socket.procurement_wf.waiting_note", lambda *a: "")
    monkeypatch.setattr("services.core.voice.socket.confirmation.close_open_windows",
                        lambda *args: 0)
    monkeypatch.setattr("services.core.voice.socket.sessions.close_session", lambda *args: None)
    monkeypatch.setattr("services.core.voice.socket.tools.get_job_context", lambda *args:
                        SimpleNamespace(model_dump_json=lambda: '{"work_order_id":"WO-4412"}'))
    return app


def hello(actor="T-17", role="technician"):
    return {"type": "hello", "token": issue_token(actor, role, key=KEY),
            "work_order_id": "WO-4412", "mode": "listening"}


@pytest.mark.asyncio
async def test_browser_speech_boundaries_reach_confirmation_reducer():
    import json

    class Browser:
        def __init__(self):
            self.frames = iter((
                {"type": "websocket.receive", "text": json.dumps({"type": "speech_start"})},
                {"type": "websocket.disconnect"},
            ))

        async def receive(self):
            return next(self.frames)

    events = []
    runtime = SimpleNamespace(transport_ready=True, capture_seen=False,
                              permitted_tools=None)
    ports = SimpleNamespace(rt=runtime)
    gateway = SimpleNamespace(feed=events.append)
    await receive_controls(Browser(), gateway, ports)
    assert runtime.capture_seen
    assert [event.start for event in events] == [True]
    assert all(isinstance(event, m.VoiceActivity) for event in events)


@pytest.mark.asyncio
async def test_playback_setup_failure_is_bound_to_the_open_confirmation_nonce(monkeypatch):
    from services.core.voice.socket import SocketPorts

    class Conn:
        def execute(self, _query):
            return SimpleNamespace(scalar_one_or_none=lambda: "current-nonce")

    @contextmanager
    def begin():
        yield Conn()

    monkeypatch.setattr(
        "services.core.voice.socket.store.current_draft",
        lambda _conn, _work_order: SimpleNamespace(id="draft-1"),
    )
    runtime = SimpleNamespace(
        session_id="session-1", work_order_id="WO-4412", begin=begin,
    )
    events = []
    ports = SocketPorts(SimpleNamespace(), runtime)
    ports.gateway = SimpleNamespace(feed=events.append)

    await ports.playback_setup_failed()

    assert events == [m.PlaybackFailed("current-nonce", "setup_timeout")]


def test_hello_authenticates_before_audio_and_streams_pcm_and_transcripts(app):
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json() == {"type": "mode", "mode": "listening"}
        assert ws.receive_json() == {"type": "ready"}
        assert ws.receive_json() == {"type": "transcript", "role": "model",
                                     "text": "Ready", "finished": True}
        assert ws.receive_bytes() == b"\0\0"
        ws.send_json({"type": "playback_done"})
        assert ws.receive_json()["type"] == "error"  # old unbound protocol is refused
        ws.send_json({"type": "playback_done", "id": None})
        ws.send_json({"type": "hello", "token": "again"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "set_mode", "mode": "invalid"})
        assert ws.receive_json()["type"] == "error"
        ws.send_bytes(b"odd")
        assert ws.receive_json()["type"] == "error"


def test_a_marker_only_transcript_is_sent_empty_so_no_bubble_shows(app):
    import time
    app.state.voice_adapter_factory = lambda runtime: FakeLive(
        [[m.OutputTranscript("<!-- Silent -->", True), m.OutputTranscript("Ready", True),
          m.ModelAudio(b"\0\0")]], FakeClock(time.monotonic()))
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json() == {"type": "mode", "mode": "listening"}
        assert ws.receive_json() == {"type": "ready"}
        assert ws.receive_json() == {"type": "transcript", "role": "model", "text": "",
                                     "finished": True}
        assert ws.receive_json()["text"] == "Ready"


@pytest.mark.parametrize("message", [hello(role="manager"), hello(actor="T-22"),
                                     {**hello(), "token": "bad"},
                                     {**hello(), "turn_id": 99}, {"type": "ptt_start"}])
def test_invalid_authentication_or_foreign_job_is_closed_before_model_opens(app, message):
    called = []
    app.state.voice_adapter_factory = lambda runtime: called.append(runtime)
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(message)
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1008
    assert not called


def test_token_in_url_is_rejected(app):
    with TestClient(app) as client, client.websocket_connect("/v1/voice?token=secret") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1008


def test_binary_first_frame_and_oversized_hello_are_policy_violations(app):
    with TestClient(app) as client:
        for payload in (b"\0\0", " " * 8193):
            with client.websocket_connect("/v1/voice") as ws:
                if isinstance(payload, bytes):
                    ws.send_bytes(payload)
                else:
                    ws.send_text(payload)
                with pytest.raises(WebSocketDisconnect) as exc:
                    ws.receive_json()
                assert exc.value.code == 1008


@pytest.mark.asyncio
async def test_domain_notifications_filter_jobs_and_confirmation_session():
    import asyncio
    import contextlib
    from datetime import UTC, datetime, timedelta

    from services.core.voice.socket import feed_domain

    queue = asyncio.Queue()
    events = []
    runtime = SimpleNamespace(session_id="current", work_order_id="WO-4412", tap_only_next=False,
                              opening_wait=True, opening_approval=None, opening_event=lambda *args: None)
    gateway = SimpleNamespace(feed=events.append)
    task = asyncio.create_task(feed_domain(queue, gateway, runtime))
    queue.put_nowait({"event": "approval.decided", "work_order_id": "other"})
    queue.put_nowait({"event": "confirmation.window", "state": "opened",
                      "work_order_id": "WO-4412", "correlation_id": "old:0"})
    queue.put_nowait({"event": "confirmation.window", "state": "opened",
                      "work_order_id": "WO-4412", "correlation_id": "current:0",
                      "expires_at": (datetime.now(UTC) + timedelta(seconds=120)).isoformat()})
    queue.put_nowait({"event": "approval.decided", "work_order_id": "WO-4412",
                      "decision": "approved"})
    for _ in range(5):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert len(events) == 2
    assert 119 < events[0].data["ttl_s"] <= 120
    assert events[1].kind == "approval.decided"


def test_the_resume_summary_carries_the_context_and_the_resume_rules():
    from services.core.voice.socket import resume_summary

    text = resume_summary('{"phase": "AWAITING_APPROVAL"}')
    assert text.startswith("[system] Reconnected.")
    assert '{"phase":"AWAITING_APPROVAL"}' in text
    assert "never call anything confirmed or approved" in text
    assert "Do not list the draft again" in text


def test_a_first_connect_greets_and_a_reconnect_does_not_say_back():
    from services.core.voice.socket import resume_summary

    first = resume_summary("{}", "connect")
    assert "ask what repair or parts they need" in first and "you are back" not in first
    assert "never call anything confirmed or approved" in first


@pytest.mark.parametrize("error", [TimeoutError, ConnectionError])
def test_provider_initialization_failure_never_reports_ready(app, monkeypatch, error):
    async def unavailable(self):
        raise error("provider unavailable")
    monkeypatch.setattr("services.core.voice.socket.Gateway.wait_ready", unavailable)
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json()["type"] == "mode"
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_json()
        assert caught.value.code == 1013


def test_registry_refusal_closes_before_model_start(app, monkeypatch):
    from services.core.domain.contracts import ErrorCode, ToolError

    monkeypatch.setattr("services.core.voice.socket.conversations.bind", lambda *a, **kw:
                        ToolError(code=ErrorCode.STALE_SESSION, message="Replaced"))
    live = app.state.voice_adapter_factory(None)
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_json()
        assert caught.value.code == 1008
    assert live.opened == []


def test_takeover_during_provider_initialization_never_reports_ready(app, monkeypatch):
    async def replaced(self):
        monkeypatch.setattr("services.core.voice.socket.sessions.PgFences.active_session",
                            lambda self, actor: "replacement")
    monkeypatch.setattr("services.core.voice.socket.Gateway.wait_ready", replaced)
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json()["type"] == "mode"
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_json()
        assert caught.value.code == 1008


def test_browser_disconnect_cancels_provider_readiness_wait(app, monkeypatch):
    import asyncio
    from threading import Event

    entered, cancelled = Event(), Event()

    async def waiting(self):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr("services.core.voice.socket.Gateway.wait_ready", waiting)
    with TestClient(app) as client:
        with client.websocket_connect("/v1/voice") as ws:
            ws.send_json(hello())
            assert ws.receive_json()["type"] == "mode"
            assert entered.wait(timeout=2)
        assert cancelled.wait(timeout=2)


@pytest.mark.parametrize("language, label", [
    ("en", "English"), ("hi-en", "Hindi with English technical terms"),
    ("te-en", "Telugu with English technical terms"),
])
def test_saved_profile_language_is_trusted_first_model_context(app, monkeypatch, language, label):
    monkeypatch.setattr("services.core.voice.socket.auth.get_user_account",
                        lambda conn, actor: {"language": language, "status": "active",
                                             "role": "technician"})
    live = app.state.voice_adapter_factory(None)
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json()["type"] == "mode"
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        summary = live.opened[0]["first_turn"]
        assert f"Server-selected profile language: {label}." in summary
        assert "Greet in a few words of Hinglish" not in summary
        assert "code-mixing never change this default" in summary
        assert "spoken language-switch request" in summary
        assert "Speak the server read-back verbatim" in summary


def test_voice_end_protocol_arrives_before_socket_closes_and_fences_model(app, monkeypatch):
    import time

    closed = []
    monkeypatch.setattr("services.core.voice.socket.sessions.advance_turn", lambda *args: 1)
    monkeypatch.setattr("services.core.voice.socket.sessions.close_session",
                        lambda conn, session: closed.append(session))
    live = FakeLive([[m.VoiceActivity(True), m.VoiceActivity(False),
                      m.InputTranscript("end voice session", True), m.ModelAudio(b"late")]],
                    FakeClock(time.monotonic()))
    app.state.voice_adapter_factory = lambda runtime: live
    with TestClient(app) as client, client.websocket_connect("/v1/voice") as ws:
        ws.send_json(hello())
        assert ws.receive_json() == {"type": "mode", "mode": "listening"}
        assert ws.receive_json() == {"type": "ready"}
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json() == {"type": "flush"}
        assert ws.receive_json() == {"type": "session_control", "action": "end"}
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1000
    assert closed and live.connections[0].closed


def test_resume_history_is_capped_by_size_and_cut_once_the_draft_is_summarised():
    from services.core.voice.socket import HISTORY_CHARS, TURN_CHARS, resume_summary

    turns = [{"speaker": "user", "text": f"turn {i} " + "x" * 400} for i in range(8)]
    text = resume_summary('{"phase": "IDLE"}', "reconnect", "en", recent_turns=turns)
    assert text.count('"kind": "user", "untrusted_text": "turn') * 1 <= HISTORY_CHARS // 10 and "turn 7" in text
    assert "x" * (TURN_CHARS + 1) not in text
    assert "turn 0" not in text  # the oldest turns are the ones that go
    with_draft = resume_summary('{"phase": "DRAFTING"}', "reconnect", "en", recent_turns=turns,
                                draft_summary="2 pc Valve")
    assert with_draft.count('"kind": "user", "untrusted_text": "turn') == 2 and "turn 7" in with_draft


def test_the_newest_turn_is_kept_even_when_it_alone_exceeds_the_size_cap():
    from services.core.voice.socket import _history

    kept = _history([{"speaker": "user", "text": "y" * 1000}], draft_summarised=False)
    assert len(kept) == 1 and len(kept[0]["text"]) == 160
