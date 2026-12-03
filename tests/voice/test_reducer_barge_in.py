"""Barge-in: the earliest sign of new speech advances the turn once, then flushes playback."""
from services.core.voice import messages as m
from tests.voice.sim import Sim, kinds, of


def speaking_sim() -> Sim:
    sim = Sim()
    sim.model_speaks()
    return sim


def test_voice_activity_advances_the_turn_before_the_flush():
    sim = speaking_sim()
    acts = sim.send(m.VoiceActivity(start=True), dt=0.2)
    assert kinds(acts) == [m.AdvanceTurn, m.FlushPlayback]
    assert of(acts, m.AdvanceTurn)[0].turn == 1 and sim.state.turn == 1


def test_interrupted_after_voice_activity_does_not_advance_a_second_time():
    sim = speaking_sim()
    sim.send(m.VoiceActivity(start=True), dt=0.2)
    acts = sim.send(m.Interrupted())
    assert of(acts, m.AdvanceTurn) == [] and sim.state.turn == 1


def test_interrupted_on_its_own_still_advances_and_flushes():
    sim = speaking_sim()
    acts = sim.send(m.Interrupted(), dt=0.2)
    assert kinds(acts) == [m.AdvanceTurn, m.FlushPlayback] and sim.state.turn == 1


def test_speech_while_the_model_is_silent_advances_but_does_not_flush():
    sim = Sim()
    acts = sim.send(m.VoiceActivity(start=True))
    assert kinds(acts) == [m.AdvanceTurn]


def test_a_second_burst_after_the_first_ended_is_a_new_turn():
    sim = Sim()
    sim.run(m.VoiceActivity(start=True), m.VoiceActivity(start=False))
    acts = sim.send(m.VoiceActivity(start=True), dt=2.0)
    assert of(acts, m.AdvanceTurn)[0].turn == 2


def test_two_starts_without_an_end_are_one_burst():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))
    assert of(sim.send(m.VoiceActivity(start=True), dt=0.1), m.AdvanceTurn) == []


def test_browser_interrupt_then_voice_activity_is_one_advance():
    sim = speaking_sim()
    first = sim.send(m.BrowserInterrupt(), dt=0.1)
    second = sim.send(m.VoiceActivity(start=True), dt=0.05)
    assert len(of(first, m.AdvanceTurn)) == 1 and of(second, m.AdvanceTurn) == []


def test_audio_still_in_flight_after_a_barge_in_is_dropped():
    sim = speaking_sim()
    sim.send(m.VoiceActivity(start=True), dt=0.2)
    assert sim.send(m.ModelAudio(b"late"), dt=0.05) == []


def test_audio_after_the_server_confirms_the_interruption_plays_again():
    sim = speaking_sim()
    sim.run(m.VoiceActivity(start=True), m.Interrupted())
    acts = sim.send(m.ModelAudio(b"new reply"), dt=1.0)
    assert of(acts, m.PlayAudio) == [m.PlayAudio(b"new reply")]


def test_normal_audio_plays():
    sim = Sim()
    assert of(sim.send(m.ModelAudio(b"x")), m.PlayAudio) == [m.PlayAudio(b"x")]


def test_a_lost_activity_end_does_not_block_for_ever():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))
    sim.wait(5)
    assert sim.state.speech_open  # negative: still open at 5 s
    sim.wait(6)
    assert not sim.state.speech_open
