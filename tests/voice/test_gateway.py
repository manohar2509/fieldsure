"""The gateway end to end with a fake Live source and fake ports: no Gemini, no network."""
from __future__ import annotations

import asyncio
import contextlib

import pytest

from services.core.voice import messages as m
from services.core.voice.gateway import Gateway
from services.core.voice.messages import Mode
from services.core.voice.tools import SessionRuntime
from tests.voice.fake_live import FakeClock, FakeLive

pytestmark = pytest.mark.asyncio


class FakePorts:
    def __init__(self) -> None:
        self.played: list[bytes] = []
        self.flushes = 0
        self.taps: list[str] = []
        self.turn = 0
        self.armed: list[m.ArmWindow] = []
        self.closed: list[m.CloseWindow] = []
        self.commits: list[m.SubmitConfirmation] = []
        self.commit_gate = asyncio.Event()
        self.new_sessions: list[tuple[str, Mode]] = []
        self.ended: list[str] = []
        self.controls: list[str] = []
        self.latencies: list[int] = []
        self.summary = "[system] Reconnected. Draft v3 holds R410A 3000 g."

    async def transcript(self, role: str, text: str, finished: bool) -> None:
        pass

    async def begin_playback(self, id: str, tap_only: bool = False) -> None:
        pass

    async def play(self, data: bytes) -> None:
        self.played.append(data)

    async def flush_playback(self) -> None:
        self.flushes += 1

    async def show_tap(self, reason: str) -> None:
        self.taps.append(reason)

    async def advance_turn(self, session_id: str) -> int:
        self.turn += 1
        return self.turn

    async def arm_window(self, action: m.ArmWindow) -> None:
        self.armed.append(action)

    async def close_window(self, action: m.CloseWindow) -> None:
        self.closed.append(action)

    async def submit_confirmation(self, action: m.SubmitConfirmation) -> None:
        self.commits.append(action)
        await self.commit_gate.wait()

    async def new_live_session(self, reason: str, mode: Mode) -> tuple[str, str | None]:
        self.new_sessions.append((reason, mode))
        return f"s{len(self.new_sessions) + 1}", self.summary

    async def session_control(self, action: str, reason: str | None = None) -> None:
        self.controls.append(action if reason is None else f"{action}:{reason}")

    async def session_ended(self, reason: str) -> None:
        self.ended.append(reason)

    async def latency_sample(self, ms: int) -> None:
        self.latencies.append(ms)


async def settle(n: int = 20) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


class Rig:
    def __init__(self, mode: Mode = Mode.LISTENING) -> None:
        self.clock = FakeClock()
        self.live = FakeLive([[], [], []], self.clock)
        self.ports = FakePorts()
        self.rt = SessionRuntime("T-17", "WO-4412", "VRF-05", "s1", begin=lambda: None,  # type: ignore[arg-type,return-value]
                                 make_fences=lambda c: None)  # type: ignore[arg-type,return-value]
        self.gw = Gateway(self.live, self.ports, self.rt, "T-17", clock=self.clock, mode=mode)
        self.task: asyncio.Task | None = None

    async def __aenter__(self) -> Rig:
        await self.gw.start()
        self.task = asyncio.create_task(self.gw.run())
        await settle()
        return self

    async def __aexit__(self, *exc) -> None:
        self.ports.commit_gate.set()
        await self.gw.stop()
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.task

    @property
    def conn(self):
        return self.live.connections[-1]

    async def model(self, *events: m.Event) -> None:
        for e in events:
            self.conn.push(e)
        await settle()

    async def tick(self, seconds: float) -> None:
        self.clock.now += seconds
        self.gw.feed(m.Tick(at=self.clock.now))
        await settle()

    async def arm(self) -> None:
        self.gw.feed(m.DomainSignal("confirmation.window", "D1", 3, {
            "state": "opened", "nonce": "n1", "critical": ["r410a", "3 kg"]}))
        await settle()
        await self.model(m.ModelAudio(b"a"), m.OutputTranscript("R410A, 3 kilos", finished=True),
                         m.TurnComplete())
        self.gw.feed(m.PlaybackDone("n1"))
        await settle()
        assert self.ports.armed

    async def user_says(self, text: str) -> None:
        await self.model(m.VoiceActivity(start=True))
        await self.model(m.VoiceActivity(start=False))
        await self.model(m.InputTranscript(text, finished=True))


async def test_model_audio_reaches_the_browser_and_mic_audio_reaches_the_model():
    async with Rig() as rig:
        await rig.model(m.ModelAudio(b"hello"))
        rig.gw.feed(m.MicAudio(b"mic"))
        await settle()
        assert rig.ports.played == [b"hello"]
        assert ("audio", b"mic") in rig.conn.sent


async def test_barge_in_advances_the_turn_in_the_database_then_flushes_playback():
    async with Rig() as rig:
        await rig.model(m.ModelAudio(b"long answer"))
        await rig.model(m.VoiceActivity(start=True))
        assert rig.ports.turn == 1 and rig.ports.flushes == 1
        assert rig.rt.turn == 1  # tool calls from the old response now come back stale
        await rig.model(m.ModelAudio(b"late chunk"))  # in flight when the technician spoke
        assert rig.ports.played == [b"long answer"]
        await rig.model(m.Interrupted(), m.ModelAudio(b"new reply"))
        assert rig.ports.played == [b"long answer", b"new reply"] and rig.ports.turn == 1


async def test_the_response_turn_is_fixed_when_the_model_starts_and_goes_stale_after_barge_in():
    async with Rig() as rig:
        rig.rt.model_event()  # the adapter calls this for the first model output
        assert rig.rt.response_turn == 0
        await rig.model(m.VoiceActivity(start=True))
        assert rig.rt.turn == 1 and rig.rt.response_turn == 0  # an in-flight call is stale
        rig.rt.model_event()  # a new response starts
        assert rig.rt.response_turn == 1


async def test_go_away_renews_into_a_new_session_that_starts_with_the_server_summary():
    async with Rig() as rig:
        await rig.model(m.GoAway(30))
        assert rig.ports.new_sessions == [("go_away", Mode.LISTENING)]
        assert len(rig.live.opened) == 2
        assert rig.live.opened[1]["session"] == "s2"
        assert rig.live.opened[1]["first_turn"] == rig.ports.summary
        assert rig.live.connections[0].closed
        assert rig.rt.session_id == "s2" and rig.gw.state.connected


async def test_go_away_during_a_confirmation_does_not_renew_until_it_is_over():
    async with Rig() as rig:
        await rig.arm()
        await rig.model(m.GoAway(60))
        assert rig.ports.new_sessions == []
        rig.gw.feed(m.TapConfirm())
        await settle()
        assert len(rig.ports.commits) == 1 and rig.ports.new_sessions == []


async def test_a_duplicate_server_event_is_injected_once():
    async with Rig() as rig:
        signal = m.DomainSignal("approval.decided", "D1", 7, {"decision": "approved"})
        rig.gw.feed(signal)
        await settle()
        await rig.model(m.TurnComplete())
        rig.gw.feed(signal)
        await settle()
        assert rig.conn.texts() == ["[system] approval granted for draft v7. Call prepare_confirmation "
                                  "before speaking."]


async def test_nothing_is_injected_while_the_model_is_speaking():
    async with Rig() as rig:
        await rig.model(m.ModelAudio(b"x"))
        rig.gw.feed(m.DomainSignal("approval.decided", "D1", 7, {"decision": "approved"}))
        await settle()
        assert rig.conn.texts() == []
        await rig.model(m.TurnComplete())
        assert rig.conn.texts() == ["[system] approval granted for draft v7. Call prepare_confirmation "
                                  "before speaking."]


async def test_haan_confirm_starts_the_commit_without_blocking_the_audio_loop():
    async with Rig() as rig:
        await rig.arm()
        await rig.user_says("haan confirm")
        assert len(rig.ports.commits) == 1 and rig.ports.commits[0].source == "voice"
        rig.gw.feed(m.MicAudio(b"still flowing"))  # the commit has not finished yet
        await settle()
        assert ("audio", b"still flowing") in rig.conn.sent
        rig.ports.commit_gate.set()


async def test_a_disconnect_during_commit_leaves_the_window_to_the_commit_then_reconnects():
    async with Rig() as rig:
        await rig.arm()
        await rig.user_says("haan confirm")
        assert len(rig.ports.commits) == 1
        rig.conn.drop("network")
        await settle()
        assert rig.ports.closed == []  # the commit owns the window
        assert rig.ports.new_sessions == []  # and the reconnect waits for it
        rig.ports.commit_gate.set()
        rig.gw.feed(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-4412-1"}))
        await settle()
        assert rig.ports.new_sessions == [("disconnect", Mode.LISTENING)]
        assert rig.live.opened[1]["first_turn"] == rig.ports.summary
        # The receipt is announced once, in the new session, and not twice.
        await rig.model(m.TurnComplete())
        assert sum("R-4412-1" in t for c in rig.live.connections for t in c.texts()) == 1


async def test_a_drop_with_an_open_window_closes_it_and_opens_a_new_session():
    async with Rig() as rig:
        await rig.arm()
        rig.conn.drop("network")
        await settle()
        assert [c.reason for c in rig.ports.closed] == ["reconnect"]
        assert rig.ports.new_sessions == [("disconnect", Mode.LISTENING)]


async def test_push_to_talk_sends_activity_signals_and_gates_audio():
    async with Rig(Mode.PTT) as rig:
        rig.gw.feed(m.MicAudio(b"before"))
        rig.gw.feed(m.PttStart())
        rig.gw.feed(m.MicAudio(b"held"))
        rig.gw.feed(m.PttStop())
        await settle()
        assert rig.conn.sent == [("activity", "start"), ("audio", b"held"), ("activity", "end")]


async def test_switching_modes_opens_a_new_session_in_the_new_mode():
    async with Rig() as rig:
        rig.gw.feed(m.ModeSwitchRequested(Mode.PTT))
        await settle()
        assert rig.live.opened[1]["mode"] is Mode.PTT and rig.gw.state.mode is Mode.PTT


async def test_long_silence_ends_with_a_pause_the_browser_will_not_retry():
    async with Rig() as rig:
        await rig.tick(130)  # the closing line is asked for
        assert rig.ports.ended == [] and any("pausing" in t for t in rig.conn.texts())
        await rig.model(m.ModelAudio(b"a"), m.TurnComplete())
        rig.gw.feed(m.PlaybackDone(None))
        await rig.tick(1)
        assert rig.ports.controls == ["pause"] and rig.ports.ended == ["idle_pause"]


async def test_a_late_transcript_replayed_after_arming_does_not_confirm():
    async with Rig() as rig:
        await rig.model(m.VoiceActivity(start=True))
        await rig.model(m.VoiceActivity(start=False))
        await rig.arm()
        await rig.model(m.InputTranscript("haan confirm", finished=True))
        assert rig.ports.commits == []
        await rig.user_says("haan confirm")
        assert len(rig.ports.commits) == 1
        rig.ports.commit_gate.set()


async def test_voice_pause_closes_capture_protocol_session_and_model_without_renewal():
    async with Rig() as rig:
        await rig.arm()
        await rig.user_says("వినడం ఆపు")
        assert rig.ports.controls == ["pause"]
        assert rig.ports.ended == ["voice_pause"]
        assert rig.ports.closed[-1].reason == "connection_ending"
        assert not rig.ports.commits and rig.conn.closed
        assert rig.gw.state.closed and not rig.ports.new_sessions
        rig.gw.feed(m.LiveDisconnected("late disconnect"))
        await settle()
        assert not rig.ports.new_sessions


async def test_voice_end_waits_for_an_already_executing_commit_without_cancelling_it():
    async with Rig() as rig:
        await rig.arm()
        await rig.user_says("haan confirm")
        assert len(rig.ports.commits) == 1
        await rig.user_says("end voice session")
        assert rig.ports.controls == ["end"] and rig.ports.ended == ["voice_end"]
        assert rig.task is not None and not rig.task.done()
        assert not rig.ports.commit_gate.is_set()
        rig.ports.commit_gate.set()
        await settle()
        assert rig.task.done() and not rig.task.cancelled()
        assert not rig.ports.new_sessions


async def test_push_to_talk_finalized_command_is_also_server_controlled():
    async with Rig(Mode.PTT) as rig:
        rig.gw.feed(m.PttStart())
        rig.gw.feed(m.PttStop())
        await settle()
        await rig.model(m.InputTranscript("end session", True))
        assert rig.ports.controls == ["end"] and rig.conn.closed


async def test_a_flood_of_mic_frames_while_the_executor_is_busy_drops_audio_never_controls():
    gw = Gateway(FakeLive(), FakePorts(), SessionRuntime(  # type: ignore[arg-type]
        "T-17", "WO-4412", "VRF-05", "s1", begin=lambda: None, make_fences=lambda c: None),  # type: ignore[arg-type,return-value]
        "T-17", clock=FakeClock())
    for _ in range(1000):  # nobody is draining the inbox, as during a slow database call
        gw.feed(m.MicAudio(b"\x00\x00"))
    gw.feed(m.TapConfirm())  # a control message still gets in
    assert gw.dropped_mic_frames > 700
    assert gw._inbox.qsize() <= 256 and gw._inbox.qsize() >= 192


@pytest.mark.parametrize("text", ["go on", "Haan, poora read-back kijiye."])
async def test_resume_readback_guard_unlocks_on_a_finished_transcript_without_voice_activity(text):
    async with Rig() as r:
        r.rt.opening_wait = True
        # Input transcription may arrive without a separate voice-activity event. The finished
        # transcript still proves fresh speech from this Live session.
        await r.model(m.InputTranscript(text, True))
        assert not r.rt.opening_wait


@pytest.mark.parametrize("text", ["", "<no speech>{pause}"])
async def test_resume_readback_guard_stays_closed_for_empty_or_non_speech_transcripts(text):
    async with Rig() as r:
        r.rt.opening_wait = True
        await r.model(m.InputTranscript(text, True))
        assert r.rt.opening_wait


async def test_resume_readback_guard_ignores_partial_transcripts():
    async with Rig() as r:
        r.rt.opening_wait = True
        await r.model(m.InputTranscript("go on", False))
        assert r.rt.opening_wait


async def test_restored_provider_transcript_requires_new_capture_marker():
    async with Rig() as r:
        r.rt.opening_wait = True
        r.rt.require_capture = True
        await r.model(m.InputTranscript("haan confirm", True))
        assert r.rt.opening_wait and not r.rt.last_utterance
        r.rt.capture_seen = True
        await r.model(m.InputTranscript("what is the status", True))
        assert not r.rt.opening_wait
        assert r.rt.last_utterance == "what is the status"


@pytest.mark.parametrize("opening_approval,event_version,unlocked", [
    (None, 2, False), (("D1", 2), 1, False), (("D1", 2), 2, True),
])
async def test_only_matching_new_awaited_approval_unlocks_resume_readback(
    opening_approval, event_version, unlocked
):
    from services.core.voice.socket import feed_domain

    async with Rig() as r:
        r.rt.opening_wait = True
        r.rt.opening_approval = opening_approval
        queue = asyncio.Queue()
        task = asyncio.create_task(feed_domain(queue, r.gw, r.rt))
        await queue.put({"event": "approval.decided", "work_order_id": r.rt.work_order_id,
                         "draft_id": "D1", "version": event_version, "decision": "approved"})
        await settle()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        assert r.rt.opening_wait is not unlocked


async def test_superseded_opening_approval_cannot_unlock_readback_later():
    from services.core.voice.socket import feed_domain

    async with Rig() as r:
        r.rt.opening_wait = True
        r.rt.opening_approval = ("D1", 2)
        queue = asyncio.Queue()
        task = asyncio.create_task(feed_domain(queue, r.gw, r.rt))
        for kind, version in [("draft.patched", 3), ("approval.decided", 2)]:
            await queue.put({"event": kind, "work_order_id": r.rt.work_order_id,
                             "draft_id": "D1", "version": version, "decision": "approved"})
        await settle()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        assert r.rt.opening_wait
        assert r.rt.opening_approval is None


async def test_long_repair_utterance_unlocks_opening_but_older_turn_does_not():
    async with Rig() as r:
        r.rt.opening_wait = True
        await r.model(m.VoiceActivity(True, at=1),
                      m.InputTranscript("Replace valve and add refrigerant", True, at=25))
        assert not r.rt.opening_wait
    async with Rig() as r:
        r.rt.opening_wait = True
        await r.model(m.VoiceActivity(True, at=1), m.VoiceActivity(False, at=2),
                      m.VoiceActivity(True, at=3), m.InputTranscript("go on", True, at=25))
        assert r.rt.opening_wait


async def test_approval_captured_during_opening_is_replayed_without_lost_unlock():
    async with Rig() as r:
        r.rt.opening_wait = True
        r.rt.opening_capture = True
        r.rt.opening_event("approval.decided", "D1", 2, "approved")
        assert r.rt.opening_wait
        # Apply the database snapshot after the worker returns, then replay its raced events.
        r.rt.opening_approval = ("D1", 2)
        r.rt.opening_capture = False
        captured, r.rt.opening_events = r.rt.opening_events, []
        for event in captured:
            r.rt.opening_event(*event)
        assert not r.rt.opening_wait


async def test_mode_requested_while_adapter_opens_is_applied_after_renewal_completes(monkeypatch):
    async with Rig() as r:
        opening = asyncio.Event()
        release = asyncio.Event()
        real_open = r.live.open

        async def blocked_open(**kwargs):
            if kwargs["mode"] is Mode.PTT:
                opening.set()
                await release.wait()
            return await real_open(**kwargs)

        monkeypatch.setattr(r.live, "open", blocked_open)
        r.gw.feed(m.ModeSwitchRequested(Mode.PTT))
        await asyncio.wait_for(opening.wait(), 1)
        # This control reaches the inbox while renewal still shows the previous mode.
        r.gw.feed(m.ModeSwitchRequested(Mode.LISTENING))
        release.set()
        await settle(60)
        assert [item["mode"] for item in r.live.opened] == [
            Mode.LISTENING, Mode.PTT, Mode.LISTENING]
        assert r.gw.state.connected and r.gw.state.mode is Mode.LISTENING
