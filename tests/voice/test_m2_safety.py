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


def test_indian_currency_grouping_matches_critical_amount():
    assert readback_matches("Customer charge ₹1,23,456.50", ["123456.50"])
    assert not readback_matches("Customer charge ₹1,23,456.50", ["123456.51"])


def test_unarmed_window_expires_after_server_readback_timeout():
    sim = Sim()
    sim.open_window()
    acts = sim.wait(121)
    assert of(acts, m.CloseWindow)[0].reason == "expired"
    assert sim.state.window is None


def test_stale_or_unbound_playback_done_cannot_arm_current_window():
    sim = Sim()
    sim.open_window(nonce="new")
    sim.model_speaks("R410A 3 kg")
    sim.send(m.TurnComplete())
    assert not of(sim.send(m.PlaybackDone("old")), m.ArmWindow)
    assert not of(sim.send(m.PlaybackDone(None)), m.ArmWindow)
    assert of(sim.send(m.PlaybackDone("new")), m.ArmWindow)


def test_playback_overflow_closes_readback_without_inventing_a_speech_turn():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A 3 kg")
    before = sim.state.turn
    acts = sim.send(m.PlaybackFailed("n1", "overflow"))
    assert of(acts, m.CloseWindow) and of(acts, m.FlushPlayback)
    assert not sim.state.speech_open and sim.state.turn == before
    assert not of(sim.send(m.PlaybackDone("n1")), m.ArmWindow)


def test_tap_recovery_window_never_arms_on_old_transcript_or_tail_audio():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A 3 kg")
    sim.send(m.DomainSignal("confirmation.window", "D1", 3,
                           {"state": "opened", "nonce": "tap", "critical": ["r410a", "3 kg"],
                            "tap_only": True}))
    assert sim.state.readback_text == "" and sim.state.failed_readbacks == 0
    sim.model_speaks("R410A 3 kg")
    sim.send(m.TurnComplete())
    assert not of(sim.send(m.PlaybackDone("tap")), m.ArmWindow)
    assert of(sim.send(m.TapConfirm()), m.SubmitConfirmation)


def test_delayed_original_commit_does_not_clear_new_cancellation_readback_window():
    sim = Sim()
    sim.send(m.DomainSignal("commit.done", "authorise", 1,
                            {"receipt_id": "OP-authorise", "outcome": "REPAIR_AUTHORISED"}))
    sim.send(m.DomainSignal("draft.patched", "cancel", 1))
    sim.send(m.DomainSignal("confirmation.window", "cancel", 1,
                           {"state": "opened", "nonce": "cancel-window", "critical": ["cancel"]}))
    sim.send(m.DomainSignal("commit.done", "authorise", 1,
                           {"receipt_id": "OP-authorise", "outcome": "REPAIR_AUTHORISED"}))
    assert sim.state.window is not None and sim.state.window.nonce == "cancel-window"
    assert sim.state.draft_id == "cancel"
