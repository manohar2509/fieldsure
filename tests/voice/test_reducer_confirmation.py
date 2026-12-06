"""The confirmation window: arms after playback, accepts one fresh "haan confirm", fails closed."""
from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from tests.voice.sim import Sim, kinds, of

# ---- arming ------------------------------------------------------------------------------

def test_window_arms_after_playback_when_the_read_back_has_every_critical_field():
    sim = Sim()
    sim.open_window()
    acts = sim.read_back("R410A, 3 kilos, no charge")
    arm = of(acts, m.ArmWindow)[0]
    assert arm.nonce == "n1" and arm.deadline == sim.t + 30
    assert sim.state.phase is Phase.AWAITING_CONFIRMATION


def test_playback_ending_during_the_tool_grace_still_arms_once_the_grace_runs_out():
    sim = Sim()
    sim.open_window()
    sim.run(m.ToolCallRequested("c1", "prepare_confirmation", sim.state.turn),
            m.ToolCallFinished("c1"))
    sim.model_speaks("R410A, 3 kilos, no charge")
    sim.send(m.TurnComplete())
    assert sim.state.model_busy  # the model may still carry on after the tool
    assert of(sim.send(m.PlaybackDone("n1"), dt=0.5), m.ArmWindow) == []
    assert of(sim.wait(1), m.ArmWindow) == []  # negative: the grace has not run out
    assert len(of(sim.wait(3), m.ArmWindow)) == 1
    assert sim.state.phase is Phase.AWAITING_CONFIRMATION


def test_numbers_may_be_words_or_digits_in_the_spoken_read_back():
    sim = Sim()
    sim.open_window()
    assert of(sim.read_back("R410A, teen kilo, free"), m.ArmWindow)


def test_wrong_quantity_in_the_read_back_does_not_arm():
    sim = Sim()
    sim.open_window()
    acts = sim.read_back("R410A, 2 kilos, no charge")
    assert of(acts, m.ArmWindow) == []
    assert of(acts, m.CloseWindow)[0].reason == "readback_mismatch"


def test_a_missing_part_in_the_read_back_does_not_arm():
    sim = Sim()
    sim.open_window()
    assert of(sim.read_back("3 kilos, no charge"), m.ArmWindow) == []


def test_a_failed_read_back_gets_one_retry_text_then_the_tap_button():
    sim = Sim()
    sim.open_window()
    first = sim.read_back("wrong words")
    assert "prepare_confirmation" in of(first, m.InjectText)[0].text
    assert of(first, m.ShowTapConfirm) == []
    sim.send(m.DomainSignal("confirmation.window", "D1", 3,
                            {"state": "opened", "nonce": "n2", "critical": ["r410a", "3 kg"]}))
    second = sim.read_back("still wrong")
    assert of(second, m.ShowTapConfirm)


def test_playback_done_from_earlier_audio_does_not_arm_or_fail_a_new_window():
    sim = Sim()
    sim.open_window()
    acts = sim.send(m.PlaybackDone("n1"), dt=0.1)  # nothing has been spoken for this window yet
    assert acts == [] and sim.state.window is not None and not sim.state.window.armed


def test_playback_done_while_the_model_is_still_speaking_waits():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    assert sim.send(m.PlaybackDone("n1"), dt=0.2) == []  # the turn is not over yet
    assert sim.state.window is not None and not sim.state.window.armed


def test_more_audio_after_a_playback_done_keeps_the_window_unarmed_until_the_next_one():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    sim.send(m.PlaybackDone("n1"), dt=0.2)  # a gap between chunks
    sim.send(m.ModelAudio(b"more"), dt=0.1)
    assert of(sim.send(m.TurnComplete(), dt=0.1), m.ArmWindow) == []  # audio is playing again
    assert of(sim.send(m.PlaybackDone("n1"), dt=0.5), m.ArmWindow)


def test_the_turn_ending_after_playback_arms_the_window():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, 3 kilos")
    sim.send(m.PlaybackDone("n1"), dt=0.2)
    assert of(sim.send(m.TurnComplete(), dt=0.1), m.ArmWindow)


def test_no_read_back_critical_fields_means_no_arming():
    sim = Sim()
    sim.open_window(critical=())
    assert of(sim.read_back("anything"), m.ArmWindow) == []


# ---- barge-in during the read-back -------------------------------------------------------

def test_speech_during_the_read_back_closes_the_window():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A, three")
    acts = sim.send(m.VoiceActivity(start=True), dt=0.3)
    assert of(acts, m.CloseWindow)[0].reason == "barge_in"
    assert sim.state.window is None and sim.state.phase is Phase.DRAFTING


def test_a_second_interrupted_read_back_falls_back_to_tap():
    sim = Sim()
    sim.open_window()
    sim.model_speaks("R410A")
    sim.run(m.VoiceActivity(start=True), m.Interrupted(), m.VoiceActivity(start=False))
    sim.open_window(nonce="n2")
    sim.model_speaks("R410A")
    acts = sim.send(m.VoiceActivity(start=True), dt=1.0)
    assert of(acts, m.ShowTapConfirm)


# ---- accepting the confirmation ----------------------------------------------------------

def test_haan_confirm_after_arming_submits_one_confirmation():
    sim = Sim()
    sim.armed_window()
    acts = sim.user_says("haan confirm")
    sub = of(acts, m.SubmitConfirmation)
    assert len(sub) == 1
    assert (sub[0].nonce, sub[0].draft_id, sub[0].version, sub[0].source) == ("n1", "D1", 3, "voice")
    assert sub[0].turn == sim.state.turn and sim.state.committing and sim.state.window is None


def test_browser_start_and_delayed_provider_start_count_as_one_confirmation_burst():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.1)  # browser capture signal
    assert not of(sim.send(m.VoiceActivity(start=True), dt=0.1), m.CloseWindow)
    acts = sim.send(m.InputTranscript("haan confirm", finished=True), dt=0.1)
    assert len(of(acts, m.SubmitConfirmation)) == 1
    assert not sim.state.speech_open


def test_finished_transcript_closes_browser_burst_when_provider_omits_activity_end():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.1)
    sim.send(m.InputTranscript("haan", finished=True), dt=0.1)
    assert not sim.state.speech_open
    assert sim.state.window is None  # an incomplete confirmation never commits


def test_the_transcript_may_use_other_approved_phrases():
    for phrase in ("avunu confirm", "Yes, confirm.", "हाँ कन्फर्म"):
        sim = Sim()
        sim.armed_window()
        assert of(sim.user_says(phrase), m.SubmitConfirmation), phrase


def test_a_partial_transcript_is_never_a_confirmation():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.2)
    assert sim.send(m.InputTranscript("haan confirm", finished=False)) == []
    assert sim.state.window is not None


def test_bare_haan_is_rejected_and_closes_the_window():
    sim = Sim()
    sim.armed_window()
    acts = sim.user_says("haan")
    assert of(acts, m.SubmitConfirmation) == []
    assert of(acts, m.CloseWindow)[0].reason == "not_a_confirmation"


def test_haan_confirm_nahi_is_rejected():
    sim = Sim()
    sim.armed_window()
    acts = sim.user_says("haan confirm nahi")
    assert of(acts, m.SubmitConfirmation) == [] and of(acts, m.CloseWindow)


def test_a_correction_after_arming_closes_the_window():
    sim = Sim()
    sim.armed_window()
    acts = sim.user_says("teen nahi, do kilo")
    assert of(acts, m.SubmitConfirmation) == [] and of(acts, m.CloseWindow)


def test_a_late_transcript_of_an_earlier_utterance_is_ignored_and_the_window_stays_open():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True), dt=0.1)  # speech before the window armed
    sim.send(m.VoiceActivity(start=False), dt=0.5)
    sim.open_window()
    sim.read_back()
    late = sim.send(m.InputTranscript("haan confirm", finished=True), dt=0.1)
    assert of(late, m.SubmitConfirmation) == [] and of(late, m.CloseWindow) == []
    assert sim.state.window is not None and sim.state.window.armed
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation)  # the real one still works


def test_a_second_utterance_while_waiting_closes_the_window():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.2)
    sim.send(m.VoiceActivity(start=False), dt=0.3)
    acts = sim.send(m.VoiceActivity(start=True), dt=0.3)
    assert of(acts, m.CloseWindow)[0].reason == "competing_utterance"


def test_confirmation_is_accepted_only_once():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


def test_without_a_window_haan_confirm_does_nothing():
    sim = Sim()
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


# ---- expiry and tap ----------------------------------------------------------------------

def test_the_window_closes_after_30_seconds():
    sim = Sim()
    sim.armed_window()
    assert of(sim.wait(29), m.CloseWindow) == []
    assert of(sim.wait(2), m.CloseWindow)[0].reason == "expired"
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


def test_tap_confirms_an_open_window():
    sim = Sim()
    sim.armed_window()
    sub = of(sim.send(m.TapConfirm()), m.SubmitConfirmation)
    assert len(sub) == 1 and sub[0].source == "tap"


def test_tap_without_a_window_is_ignored():
    sim = Sim()
    acts = sim.send(m.TapConfirm())
    assert of(acts, m.SubmitConfirmation) == [] and kinds(acts) == [m.Log]


def test_a_patch_after_arming_drops_the_window_without_a_second_close_message():
    sim = Sim()
    sim.armed_window()
    acts = sim.send(m.DomainSignal("draft.patched", "D1", 4))
    assert of(acts, m.CloseWindow) == [] and sim.state.window is None
    assert sim.state.phase is Phase.DRAFTING
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


def test_commit_done_clears_the_commit_flag_and_the_phase():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-1", "outcome": "OK"}))
    assert not sim.state.committing and sim.state.phase is Phase.COMMITTED
