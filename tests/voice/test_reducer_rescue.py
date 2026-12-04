"""A read-back cut short by the technician must still get an answer.

Seen live on staging (rehearsal, 4 Dec 2026): the technician interrupted the read-back with a
correction, the transcript arrived, and the model ended its turn with no sound and no tool call.
The correction was lost until the technician said it again. The server now hands the words back
to the model once. It never decides the correction itself.
"""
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


def test_no_hand_back_when_the_model_answered_in_speech():
    sim = interrupted_readback()
    sim.model_speaks("Theek hai, gas kam kar di.")
    sim.send(m.InputTranscript(SAID, finished=True), dt=0.3)
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []


def test_a_silent_turn_without_an_interrupted_readback_is_left_alone():
    sim = Sim()
    sim.user_says("Manager ne approve kar diya hai")
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []


def test_a_marker_only_transcript_is_not_handed_back():
    sim = interrupted_readback()
    sim.send(m.InputTranscript("<no speech>{pause}", finished=True), dt=0.3)
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText) == []
