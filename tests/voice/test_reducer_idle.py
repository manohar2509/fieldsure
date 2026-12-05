"""Silence: gentle spoken checks, a safe pause, and the places where nothing may be said."""
from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from services.core.voice.idle import IdlePolicy
from services.core.voice.messages import Mode
from services.core.voice.reducer import WAITING_LIMIT_S
from tests.voice.sim import Sim, of

POLICY = IdlePolicy(nudge_first_s=20.0, nudge_second_s=50.0, pause_s=100.0)


def nudges(actions):
    return [a for a in of(actions, m.InjectText) if a.key.startswith("idle-nudge")]


def quiet_sim(**kw) -> Sim:
    return Sim(idle=POLICY, **kw)


def agent_finishes(sim: Sim) -> None:
    """The model speaks its line and the turn ends."""
    sim.send(m.ModelAudio(b"a"))
    sim.send(m.TurnComplete())
    sim.send(m.PlaybackDone(None))


# ---- the two checks ----------------------------------------------------------------------

def test_no_check_before_the_first_threshold():
    sim = quiet_sim()
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s - 2)) == []


def test_first_check_after_the_first_threshold_is_one_gentle_injection():
    sim = quiet_sim()
    acts = sim.wait_with_mic(POLICY.nudge_first_s + 1)
    first = nudges(acts)
    assert len(first) == 1 and "still there" in first[0].text
    assert "tool" in first[0].text  # it tells the model not to call one
    assert sim.state.model_busy and sim.state.nudges_sent == 1


def test_second_check_comes_later_and_says_a_pause_is_coming():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s + 1)
    agent_finishes(sim)
    assert nudges(sim.wait_with_mic(POLICY.nudge_second_s - POLICY.nudge_first_s - 4)) == []
    second = nudges(sim.wait_with_mic(6))
    assert len(second) == 1 and "pause" in second[0].text


def test_never_more_than_two_checks_per_silence():
    sim = quiet_sim()
    seen = []
    for _ in range(int(POLICY.pause_s) - 5):
        seen += nudges(sim.wait_with_mic(1))
        if sim.state.model_busy:
            agent_finishes(sim)
    assert len(seen) == 2 and sim.state.nudges_sent == 2


def test_our_own_check_does_not_restart_the_silence_clock():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s + 1)
    agent_finishes(sim)
    sim.wait_with_mic(POLICY.pause_s - POLICY.nudge_first_s - 5)
    sim.send(m.TurnComplete())
    closing = [a for a in sim.wait_with_mic(8) if isinstance(a, m.InjectText)]
    assert any(a.key.startswith("idle-pause") for a in closing)


def test_the_technician_speaking_starts_the_count_again():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s + 1)
    agent_finishes(sim)
    sim.send(m.VoiceActivity(start=True))
    sim.send(m.VoiceActivity(start=False), dt=1)
    assert sim.state.nudges_sent == 0 and not sim.state.nudge_turn
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s - 3)) == []
    assert len(nudges(sim.wait_with_mic(5))) == 1


def test_a_check_that_the_model_never_finishes_is_given_up():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s + 1)
    assert sim.state.model_busy
    sim.wait_with_mic(POLICY.nudge_turn_max_s + 2)
    assert not sim.state.nudge_turn and not sim.state.model_busy


# ---- nothing is said when someone is busy -------------------------------------------------

def test_no_check_while_the_model_is_in_the_middle_of_a_turn():
    sim = quiet_sim()
    sim.send(m.ModelAudio(b"a"))  # a long answer, no turn_complete yet
    assert nudges(sim.wait_with_mic(POLICY.pause_s)) == []
    assert not of(sim.log, m.CloseSession)


def test_no_check_while_a_tool_call_runs():
    sim = quiet_sim()
    sim.send(m.ToolCallRequested("c1", "validate_draft", 0))
    assert sim.state.tool_calls
    assert nudges(sim.wait_with_mic(POLICY.pause_s)) == []


def test_no_check_while_the_manager_decision_is_pending():
    sim = quiet_sim()
    sim.send(m.DomainSignal("approval.requested", "d1", 3))
    acts = sim.wait_with_mic(POLICY.pause_s + 30)
    assert nudges(acts) == [] and of(acts, m.CloseSession) == []
    assert not any(isinstance(a, m.InjectText) for a in acts)


def test_the_clock_starts_fresh_after_the_manager_decides():
    sim = quiet_sim()
    sim.send(m.DomainSignal("approval.requested", "d1", 3))
    sim.wait_with_mic(300)
    sim.send(m.DomainSignal("approval.decided", "d1", 3, {"decision": "rejected"}))
    agent_finishes(sim)
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s - 3)) == []
    assert len(nudges(sim.wait_with_mic(5))) == 1


def test_no_check_while_a_confirmation_window_is_open():
    sim = quiet_sim()
    sim.armed_window()
    acts = sim.wait_with_mic(25)
    assert nudges(acts) == [] and sim.state.window is not None


def test_no_check_after_the_job_is_committed():
    sim = quiet_sim(phase=Phase.COMMITTED)
    acts = sim.wait_with_mic(POLICY.pause_s - 5)
    assert nudges(acts) == []


def test_no_check_while_the_connection_is_down():
    sim = quiet_sim()
    sim.send(m.LiveDisconnected("network"))
    assert not sim.state.connected
    assert nudges(sim.wait(POLICY.nudge_first_s + 5)) == []


def test_a_new_connection_restarts_the_silence_clock():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s - 3)
    sim.send(m.LiveDisconnected("network"))
    sim.send(m.LiveReconnected(mode=Mode.LISTENING))
    assert sim.state.nudges_sent == 0 and sim.state.quiet_since == sim.t
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s - 3)) == []


def test_push_to_talk_gets_no_checks_but_still_pauses():
    sim = quiet_sim(mode=Mode.PTT)
    assert nudges(sim.wait(POLICY.pause_s - 5)) == []
    acts = sim.wait(10)
    assert any(isinstance(a, m.InjectText) and a.key.startswith("idle-pause") for a in acts)


# ---- the safe pause ----------------------------------------------------------------------

def _to_closing_line(sim: Sim) -> None:
    for _ in range(int(POLICY.pause_s) + 2):
        sim.wait_with_mic(1)
        if sim.state.pausing_since is not None:
            return
        if sim.state.model_busy:
            agent_finishes(sim)
    raise AssertionError("no closing line")


def test_the_pause_says_how_to_resume_then_pauses_and_closes_once():
    sim = quiet_sim()
    _to_closing_line(sim)
    line = [a for a in sim.log if isinstance(a, m.InjectText) and a.key.startswith("idle-pause")]
    assert len(line) == 1 and "saved" in line[0].text and "tap the microphone" in line[0].text
    assert not of(sim.log, m.CloseSession)  # the line is still being spoken
    agent_finishes(sim)
    sim.wait(1)
    assert of(sim.log, m.SessionControl) == [m.SessionControl("pause")]
    assert of(sim.log, m.CloseSession) == [m.CloseSession("idle_pause")]
    assert sim.state.closed


def test_a_closing_line_that_never_ends_does_not_hold_the_session_open():
    sim = quiet_sim()
    _to_closing_line(sim)
    assert not sim.state.closed
    acts = sim.wait(POLICY.pause_grace_s + 1)
    assert of(acts, m.CloseSession) == [m.CloseSession("idle_pause")]


def test_speaking_during_the_closing_line_cancels_the_pause():
    sim = quiet_sim()
    _to_closing_line(sim)
    sim.send(m.VoiceActivity(start=True))
    assert sim.state.pausing_since is None
    sim.send(m.VoiceActivity(start=False), dt=1)
    assert of(sim.wait(POLICY.pause_grace_s + 1), m.CloseSession) == []


def test_the_pause_never_touches_a_running_commit():
    sim = quiet_sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    assert sim.state.committing
    assert of(sim.wait(POLICY.pause_s + 20), m.CloseSession) == []


def test_waiting_for_the_manager_ends_with_a_pause_not_a_silent_close():
    sim = quiet_sim()
    sim.send(m.DomainSignal("approval.requested", "d1", 3))
    acts: list = []
    left = WAITING_LIMIT_S + 5
    while left > 0 and not sim.state.closed:
        acts += sim.wait(100)
        left -= 100
        if not sim.state.connected:
            sim.send(m.LiveReconnected(mode=Mode.LISTENING))
    assert of(acts, m.SessionControl) == [m.SessionControl("pause", "waiting_timeout")]
    assert of(acts, m.CloseSession) == [m.CloseSession("waiting_timeout")]


# ---- a microphone that delivers nothing ---------------------------------------------------

def test_a_live_microphone_in_a_quiet_room_gets_the_silence_check():
    sim = quiet_sim()
    first = nudges(sim.wait_with_mic(POLICY.nudge_first_s + 1))
    assert "still there" in first[0].text and "microphone" not in first[0].text.split("Say")[0]


def test_no_frames_at_all_gets_the_microphone_check():
    sim = quiet_sim()
    first = nudges(sim.wait(POLICY.nudge_first_s + 1))
    assert "No microphone audio" in first[0].text


def test_frames_that_stop_midway_get_the_microphone_check():
    sim = quiet_sim()
    sim.wait_with_mic(POLICY.nudge_first_s - 12)
    first = nudges(sim.wait(14))  # no frames for 14 s, the stall limit is 8
    assert first and "No microphone audio" in first[0].text


def test_frames_that_keep_arriving_never_look_stalled():
    sim = quiet_sim()
    sim.wait_with_mic(5)
    assert "No microphone audio" not in "".join(
        a.text for a in sim.log if isinstance(a, m.InjectText))


# ---- playback that never reports back (phone call, locked screen) --------------------------

def test_a_lost_playback_done_does_not_freeze_the_silence_clock():
    sim = quiet_sim()
    sim.send(m.ModelAudio(b"\x00" * 48000))  # one second of speech
    sim.send(m.TurnComplete())  # the browser never sends playback_done
    assert sim.state.playing
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s - 3)) == []
    assert len(nudges(sim.wait_with_mic(15))) == 1  # the clock ran from the end of the audio


def test_audio_that_is_still_within_its_own_length_does_hold_the_clock():
    sim = quiet_sim()
    sim.send(m.ModelAudio(b"\x00" * 48000 * 60))  # a minute of audio is queued in the browser
    sim.send(m.TurnComplete())
    assert nudges(sim.wait_with_mic(POLICY.nudge_first_s + 5)) == []
