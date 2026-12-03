"""M2 event ordering regressions and multilingual read-back verification."""
from services.core.understanding.phrases import readback_matches
from services.core.voice import messages as m
from tests.voice.sim import Sim, of


def test_late_final_confirmation_expires_before_transcript_is_processed():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.1)
    acts = sim.send(m.InputTranscript("haan confirm", True), dt=31)
    assert not of(acts, m.SubmitConfirmation)
    assert of(acts, m.CloseWindow)[0].reason == "expired"


def test_expired_tap_does_not_submit_between_timer_ticks():
    sim = Sim()
    sim.armed_window()
    assert not of(sim.send(m.TapConfirm(), dt=31), m.SubmitConfirmation)


def test_delayed_close_for_replaced_window_preserves_current_window():
    sim = Sim()
    sim.open_window(nonce="new")
    sim.send(m.DomainSignal("confirmation.window", "D1", 3,
                            {"state": "closed", "nonce": "old", "reason": "replaced"}))
    assert sim.state.window is not None and sim.state.window.nonce == "new"


def test_localized_readback_keeps_english_parts_quantity_and_money_critical():
    critical = ["manzoor|anumatinchu|authorise", "r410a refrigerant gas|gas", "2 kg|2000 g", "6400"]
    assert readback_matches("Final repair manzoor. 2 kilo gas. Customer charge 6,400 rupaye", critical)
    assert readback_matches("Repair anumatinchu. gas 2 kg. 6400 రూపాయలు", critical)
    assert not readback_matches("Repair manzoor. gas 3 kilo. 6400 rupaye", critical)
