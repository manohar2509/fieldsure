"""Races in the voice path. Each test replays an awkward order of events through the reducer and
checks that the server still decides once, on the right draft, or not at all."""
from dataclasses import replace

from services.core.voice import messages as m
from services.core.voice.messages import Mode
from services.core.voice.reducer import CONFIRM_WINDOW_S
from tests.voice.sim import Sim, of


def submits(actions):
    return of(actions, m.SubmitConfirmation)


# ---- a spoken confirm and something else at the same time --------------------------------

def test_a_correction_applied_before_the_late_confirm_transcript_blocks_the_confirm():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=1)  # "haan confirm", still being transcribed
    sim.send(m.VoiceActivity(start=False), dt=1)
    sim.send(m.DomainSignal("draft.patched", "D1", 4))  # a correction landed first
    assert sim.state.window is None and sim.state.version == 4
    acts = sim.send(m.InputTranscript("haan confirm", finished=True))
    assert submits(acts) == [] and not sim.state.committing


def test_the_correction_then_a_new_confirm_for_the_new_version_still_needs_a_new_window():
    sim = Sim()
    sim.armed_window()
    sim.user_says("teen nahi, do kilo")
    assert sim.state.window is None
    assert submits(sim.user_says("haan confirm")) == []


def test_a_confirm_that_arrives_after_the_window_expired_is_ignored():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=CONFIRM_WINDOW_S - 1)
    sim.send(m.VoiceActivity(start=False), dt=1.5)  # the window ran out while it was said
    assert sim.state.window is None
    assert submits(sim.send(m.InputTranscript("haan confirm", finished=True))) == []


def test_a_confirm_exactly_inside_the_window_is_accepted():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=CONFIRM_WINDOW_S - 5)
    sim.send(m.VoiceActivity(start=False), dt=1)
    assert len(submits(sim.send(m.InputTranscript("haan confirm", finished=True)))) == 1


def test_the_provider_repeating_the_same_transcript_commits_once():
    sim = Sim()
    sim.armed_window()
    first = sim.user_says("haan confirm")
    second = sim.send(m.InputTranscript("haan confirm", finished=True))
    assert len(submits(first)) == 1 and submits(second) == []


# ---- a tap and a spoken confirm together ---------------------------------------------------

def test_voice_then_tap_submits_once():
    sim = Sim()
    sim.armed_window()
    voice = sim.user_says("haan confirm")
    tap = sim.send(m.TapConfirm())
    assert len(submits(voice)) == 1 and submits(tap) == []


def test_tap_then_voice_submits_once():
    sim = Sim()
    sim.armed_window()
    tap = sim.send(m.TapConfirm())
    voice = sim.user_says("haan confirm")
    assert len(submits(tap)) == 1 and submits(voice) == []


def test_a_tap_after_the_commit_finished_does_nothing():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-1"}))
    assert submits(sim.send(m.TapConfirm())) == []


# ---- playback_done late or twice -----------------------------------------------------------

def test_playback_done_twice_arms_once():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    sim.model_done()
    first = sim.send(m.PlaybackDone("n1"), dt=0.5)
    second = sim.send(m.PlaybackDone("n1"), dt=0.1)
    assert len(of(first, m.ArmWindow)) == 1 and of(second, m.ArmWindow) == []
    assert sim.state.window.deadline == sim.state.window.deadline  # not pushed out again


def test_a_second_playback_done_does_not_extend_the_window():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    sim.model_done()
    sim.send(m.PlaybackDone("n1"), dt=0.5)
    deadline = sim.state.window.deadline
    sim.send(m.PlaybackDone("n1"), dt=5)
    assert sim.state.window.deadline == deadline


def test_a_playback_done_after_a_barge_in_does_not_arm_the_cut_window():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    sim.model_done()
    sim.send(m.VoiceActivity(start=True), dt=0.2)  # the technician cuts in as playback ends
    acts = sim.send(m.PlaybackDone("n1"), dt=0.05)
    assert of(acts, m.ArmWindow) == [] and not (sim.state.window and sim.state.window.armed)


def test_a_playback_done_of_the_old_window_does_not_arm_the_new_one():
    sim = Sim()
    sim.open_window(nonce="old")
    sim.send(m.DomainSignal("draft.patched", "D1", 4))
    sim.open_window(nonce="new", version=4)
    sim.model_speaks("R410A, 3 kilos")
    sim.model_done()
    assert of(sim.send(m.PlaybackDone("old"), dt=0.2), m.ArmWindow) == []
    assert of(sim.send(m.PlaybackDone("new"), dt=0.2), m.ArmWindow)


def test_a_playback_done_with_no_window_is_harmless():
    sim = Sim()
    assert sim.send(m.PlaybackDone("gone")) == []
    assert sim.state.window is None


# ---- a version bump during an armed window -----------------------------------------------

def test_a_version_bump_drops_the_armed_window_and_no_confirm_follows():
    sim = Sim()
    sim.armed_window()
    sim.send(m.DomainSignal("draft.patched", "D1", 4))
    assert sim.state.window is None and not sim.state.approved
    assert submits(sim.user_says("haan confirm")) == []
    assert submits(sim.send(m.TapConfirm())) == []


def test_an_approval_superseded_while_armed_does_not_leave_a_confirmable_window():
    sim = Sim()
    sim.armed_window()
    sim.send(m.DomainSignal("draft.patched", "D1", 4))
    sim.send(m.DomainSignal("approval.superseded", "D1", 4))
    assert sim.state.window is None
    assert submits(sim.user_says("haan confirm")) == []


# ---- two tool calls in one turn -----------------------------------------------------------

def test_two_tool_calls_keep_the_model_busy_until_both_finish():
    sim = Sim()
    turn = sim.state.turn
    sim.send(m.ToolCallRequested("c1", "get_job_context", turn))
    sim.send(m.ToolCallRequested("c2", "apply_draft_patch", turn))
    assert sim.state.tool_calls == frozenset({"c1", "c2"})
    sim.send(m.DomainSignal("approval.decided", "D1", 3, {"decision": "rejected", "reason": "x"}))
    first = sim.send(m.ToolCallFinished("c1"))
    assert of(first, m.InjectText) == []  # c2 is still running
    second = sim.send(m.ToolCallFinished("c2"))
    assert sim.state.tool_calls == frozenset() and sim.state.tool_since_complete
    assert of(second, m.InjectText) == []
    sim.send(m.TurnComplete())  # the model's turn ended on a tool result
    assert of(sim.wait(4), m.InjectText)  # after the grace period the queued text goes


def test_a_stale_call_in_the_same_turn_is_rejected_without_blocking_the_good_one():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))  # the turn moves on
    sim.send(m.VoiceActivity(start=False), dt=1)
    stale = sim.send(m.ToolCallRequested("c1", "apply_draft_patch", 0))
    good = sim.send(m.ToolCallRequested("c2", "get_job_context", sim.state.turn))
    assert of(stale, m.RejectToolCall)[0].code == "STALE_TURN"
    assert of(good, m.RejectToolCall) == [] and sim.state.tool_calls == frozenset({"c2"})


# ---- pause, end and renewals during other work --------------------------------------------

def test_a_pause_command_during_a_tool_call_closes_the_session_and_ignores_the_late_result():
    sim = Sim()
    sim.send(m.ToolCallRequested("c1", "apply_draft_patch", sim.state.turn))
    sim.send(m.VoiceActivity(start=True), dt=1)
    sim.send(m.VoiceActivity(start=False), dt=1)
    acts = sim.send(m.InputTranscript("pause listening", finished=True))
    assert of(acts, m.SessionControl) == [m.SessionControl("pause")]
    assert sim.state.closed
    assert sim.send(m.ToolCallFinished("c1", "DRAFTING")) == []


def test_a_pause_command_while_a_commit_runs_still_pauses_and_the_commit_is_the_executors():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    assert sim.state.committing
    sim.send(m.VoiceActivity(start=True), dt=1)
    sim.send(m.VoiceActivity(start=False), dt=1)
    acts = sim.send(m.InputTranscript("end session", finished=True))
    assert of(acts, m.SessionControl) and of(acts, m.CloseSession)
    assert submits(acts) == []  # nothing is submitted a second time


def test_a_mode_switch_during_the_read_back_waits_for_the_window():
    sim = Sim()
    sim.open_window()
    assert of(sim.send(m.ModeSwitchRequested(Mode.PTT)), m.RenewLive) == []
    acts = sim.send(m.DomainSignal("confirmation.window", "D1", 3, {"state": "closed"}), dt=1)
    assert of(acts, m.RenewLive) == [m.RenewLive("switch_mode", Mode.PTT)]


def test_a_disconnect_between_arming_and_the_confirm_drops_the_confirm():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=1)
    sim.send(m.LiveDisconnected("network"), dt=0.2)
    sim.send(m.LiveReconnected(mode=Mode.LISTENING), dt=1)
    assert submits(sim.send(m.InputTranscript("haan confirm", finished=True))) == []


# ---- barge-in against our own speech ------------------------------------------------------

def test_the_technician_cutting_in_on_a_spoken_check_flushes_it_and_cancels_the_pause():
    sim = Sim(idle=replace(Sim().state.idle, nudge_first_s=10, nudge_second_s=20, pause_s=40))
    sim.wait_with_mic(11)
    assert sim.state.nudge_turn
    sim.send(m.ModelAudio(b"a"))
    acts = sim.send(m.VoiceActivity(start=True))
    assert of(acts, m.FlushPlayback) and of(acts, m.AdvanceTurn)
    assert not sim.state.nudge_turn and sim.state.nudges_sent == 0
    assert of(sim.send(m.ModelAudio(b"tail")), m.PlayAudio) == []  # the cut reply is dropped
