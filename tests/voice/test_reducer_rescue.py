"""A read-back cut short by the technician must still get an answer.

Seen live on staging (rehearsal, 4 Dec 2026): the technician interrupted the read-back with a
correction, the transcript arrived, and the model ended its turn with no tool call (silent, or only saying it was updating the draft).
The correction was lost until the technician said it again. The server now hands the words back
to the model once. It never decides the correction itself.
"""
import pytest

from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from tests.voice.sim import Sim, of

SAID = "Ruko, gas sirf 2 kilo chahiye."


def interrupted_readback() -> Sim:
    sim = Sim()
    sim.open_window()
    sim.model_speaks("Final: repair ki manzoori.")  # the read-back is playing
    sim.send(m.VoiceActivity(start=True), dt=0.3)
    sim.send(m.Interrupted(), dt=0.01)
    sim.send(m.TurnComplete(), dt=0.1)  # the cut turn ends
    sim.send(m.VoiceActivity(start=False), dt=2.0)
    return sim


def test_a_silent_turn_after_an_interrupted_readback_hands_the_words_back_once():
    sim = interrupted_readback()
    sim.send(m.InputTranscript(SAID, finished=True), dt=0.5)
    acts = sim.send(m.TurnComplete(), dt=1.0)
    texts = [a.text for a in of(acts, m.InjectText)]
    assert len(texts) == 1 and SAID in texts[0] and texts[0].startswith("[system]")
    sim.send(m.InputTranscript("again", finished=True), dt=1.0)
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []  # only once


def test_no_hand_back_when_the_model_called_a_tool_after_the_interruption():
    sim = interrupted_readback()
    sim.send(m.ToolCallRequested("c1", "apply_draft_patch", sim.state.turn), dt=0.2)
    sim.send(m.ToolCallFinished("c1"), dt=0.1)
    sim.send(m.InputTranscript(SAID, finished=True), dt=0.3)
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []


def test_speech_alone_is_not_enough_the_model_must_call_a_tool():
    sim = interrupted_readback()
    sim.model_speaks("Draft update kar raha hoon, naya approval lena padega.")
    sim.send(m.InputTranscript(SAID, finished=True), dt=0.3)
    acts = sim.send(m.TurnComplete(), dt=1.0) + sim.send(m.PlaybackDone(None), dt=1.0)
    acts += sim.wait(5.0)
    assert len(of(acts, m.InjectText)) == 1


def test_a_silent_turn_without_an_interrupted_readback_is_left_alone():
    sim = Sim()
    sim.user_says("Manager ne approve kar diya hai")
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []


def test_a_marker_only_transcript_is_not_handed_back():
    sim = interrupted_readback()
    sim.send(m.InputTranscript("<no speech>{pause}", finished=True), dt=0.3)
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []


def test_a_cancel_turn_without_a_confirmation_window_gets_a_safe_next_step():
    sim = Sim(phase=Phase.COMMITTED)
    sim.send(m.ToolCallRequested("cancel-1", "propose_cancellation", sim.state.turn))
    sim.send(m.ToolCallFinished("cancel-1", phase="DRAFTING"))
    sim.model_speaks("Bas haan confirm boliye.")
    actions = sim.send(m.TurnComplete(), dt=0.5)
    actions += sim.wait(3.1)
    nudges = of(actions, m.InjectText)
    assert len(nudges) == 1
    assert "no read-back window open" in nudges[0].text
    assert "call prepare_confirmation" in nudges[0].text
    assert "If it returned an error" in nudges[0].text


def test_cancel_guard_does_not_nudge_when_the_confirmation_window_opened():
    sim = Sim(phase=Phase.COMMITTED)
    sim.send(m.ToolCallRequested("cancel-1", "propose_cancellation", sim.state.turn))
    sim.send(m.ToolCallFinished("cancel-1", phase="DRAFTING"))
    sim.open_window()
    sim.model_speaks("Read-back text")
    assert of(sim.send(m.TurnComplete(), dt=0.5), m.InjectText) == []


def test_non_cancel_tool_turn_does_not_trigger_the_cancel_guard():
    sim = Sim(phase=Phase.COMMITTED)
    sim.send(m.ToolCallRequested("context-1", "get_job_context", sim.state.turn))
    sim.send(m.ToolCallFinished("context-1", phase="DRAFTING"))
    assert of(sim.send(m.TurnComplete(), dt=0.5), m.InjectText) == []


@pytest.mark.parametrize("code", ["CLIENT_CAP_EXCEEDED", "INSUFFICIENT_STOCK"])
def test_refused_client_cap_request_gets_one_correction_without_entering_manager_wait(code):
    sim = Sim()
    sim.send(m.ToolCallRequested("approval-1", "request_approval", sim.state.turn))
    note = "Client limit daatindi. Request pampaledu. Quantity marchala?"
    sim.send(m.ToolCallFinished("approval-1", "DRAFTING", name="request_approval",
                               error_code=code, say_aloud=note))
    sim.model_speaks("Approval request manager ki pampinanu, chustunna.")
    actions = sim.send(m.TurnComplete(), dt=0.5) + sim.wait(3.1)
    nudges = of(actions, m.InjectText)
    assert len(nudges) == 1 and note in nudges[0].text
    assert "No request was sent" in nudges[0].text
    assert sim.state.phase == Phase.DRAFTING and sim.state.waiting_since is None
    assert of(sim.send(m.TurnComplete(status="idle"), dt=1), m.InjectText) == []


def test_successful_approval_request_does_not_get_a_refusal_correction():
    sim = Sim()
    sim.send(m.ToolCallRequested("approval-1", "request_approval", sim.state.turn))
    sim.send(m.ToolCallFinished("approval-1", "AWAITING_APPROVAL", name="request_approval"))
    actions = sim.send(m.TurnComplete(), dt=0.5) + sim.wait(3.1)
    assert of(actions, m.InjectText) == []
    assert sim.state.phase == Phase.AWAITING_APPROVAL and sim.state.waiting_since is not None
