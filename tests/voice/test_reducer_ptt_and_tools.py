"""Push to talk, and the reducer's own check of tool calls."""
from services.core.domain.contracts import ErrorCode
from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from services.core.voice.messages import Mode
from tests.voice.sim import Sim, kinds, of

# ---- push to talk ------------------------------------------------------------------------

def test_ptt_press_advances_the_turn_and_sends_the_activity_start():
    sim = Sim(Mode.PTT)
    acts = sim.send(m.PttStart())
    assert kinds(acts) == [m.AdvanceTurn, m.SendActivityStart]


def test_ptt_release_sends_the_activity_end():
    sim = Sim(Mode.PTT)
    sim.send(m.PttStart())
    assert kinds(sim.send(m.PttStop(), dt=2)) == [m.SendActivityEnd]


def test_audio_flows_only_while_the_button_is_held():
    sim = Sim(Mode.PTT)
    assert of(sim.send(m.MicAudio(b"before")), m.SendAudio) == []
    sim.send(m.PttStart())
    assert of(sim.send(m.MicAudio(b"during")), m.SendAudio) == [m.SendAudio(b"during")]
    sim.send(m.PttStop(), dt=2)
    assert of(sim.send(m.MicAudio(b"after")), m.SendAudio) == []


def test_voice_activity_events_are_ignored_in_push_to_talk():
    sim = Sim(Mode.PTT)
    assert sim.send(m.VoiceActivity(start=True)) == []
    assert sim.state.turn == 0


def test_pressing_while_the_model_talks_flushes_playback():
    sim = Sim(Mode.PTT)
    sim.model_speaks()
    assert kinds(sim.send(m.PttStart(), dt=0.2)) == [m.AdvanceTurn, m.FlushPlayback,
                                                    m.SendActivityStart]


def test_a_second_press_without_a_release_is_ignored():
    sim = Sim(Mode.PTT)
    sim.send(m.PttStart())
    assert sim.send(m.PttStart(), dt=0.1) == []


def test_ptt_press_in_an_always_listening_session_does_nothing_but_log():
    sim = Sim(Mode.LISTENING)
    assert kinds(sim.send(m.PttStart())) == [m.Log]
    assert sim.state.turn == 0


def test_always_listening_sends_audio_without_a_button():
    sim = Sim(Mode.LISTENING)
    assert of(sim.send(m.MicAudio(b"x")), m.SendAudio) == [m.SendAudio(b"x")]


def test_a_ptt_utterance_can_be_the_confirmation():
    sim = Sim(Mode.PTT)
    sim.armed_window()
    sim.send(m.PttStart(), dt=0.5)
    sim.send(m.PttStop(), dt=1.5)
    assert of(sim.send(m.InputTranscript("haan confirm", finished=True)), m.SubmitConfirmation)


# ---- tool calls --------------------------------------------------------------------------

def test_a_call_made_under_the_current_turn_is_accepted():
    sim = Sim()
    assert sim.send(m.ToolCallRequested("c1", "apply_draft_patch", 0)) == []
    assert "c1" in sim.state.tool_calls


def test_a_call_made_before_the_technician_spoke_again_is_rejected_as_stale():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))
    acts = sim.send(m.ToolCallRequested("c1", "apply_draft_patch", 0), dt=0.1)
    assert of(acts, m.RejectToolCall)[0].code == ErrorCode.STALE_TURN.value
    assert "c1" not in sim.state.tool_calls


def test_a_tool_that_is_not_legal_in_this_phase_is_rejected_with_the_legal_ones():
    sim = Sim(phase=Phase.IDLE)
    acts = sim.send(m.ToolCallRequested("c1", "request_approval", 0))
    rejected = of(acts, m.RejectToolCall)[0]
    assert rejected.code == ErrorCode.ILLEGAL_STATE.value
    assert "apply_draft_patch" in rejected.allowed_tools and "request_approval" not in rejected.allowed_tools


def test_there_is_no_commit_tool():
    for name in ("commit", "commit_draft", "confirm", "approve"):
        sim = Sim(phase=Phase.APPROVED)
        acts = sim.send(m.ToolCallRequested("c1", name, 0))
        assert of(acts, m.RejectToolCall), name


def test_the_phase_reported_by_a_tool_reply_is_mirrored():
    sim = Sim()
    sim.send(m.PhaseObserved("APPROVED"))
    assert sim.state.phase is Phase.APPROVED
    assert kinds(sim.send(m.PhaseObserved("NOT_A_PHASE"))) == [m.Log]
    assert sim.state.phase is Phase.APPROVED


def test_approval_and_patch_signals_move_the_phase():
    sim = Sim()
    sim.send(m.DomainSignal("approval.decided", "D1", 3, {"decision": "approved"}))
    assert sim.state.phase is Phase.APPROVED and sim.state.approved
    sim.send(m.DomainSignal("draft.patched", "D1", 4), dt=1)
    assert sim.state.phase is Phase.DRAFTING and not sim.state.approved


def test_the_phase_in_a_tool_reply_updates_the_reducer():
    sim = Sim(phase=Phase.IDLE)
    sim.send(m.ToolCallRequested("c1", "apply_draft_patch", 0))
    sim.send(m.ToolCallFinished("c1", phase="DRAFTING"))
    assert sim.state.phase is Phase.DRAFTING


def test_a_tool_reply_without_a_phase_leaves_it_alone():
    sim = Sim(phase=Phase.APPROVED)
    sim.send(m.ToolCallRequested("c1", "get_job_context", 0))
    sim.send(m.ToolCallFinished("c1"))
    assert sim.state.phase is Phase.APPROVED
