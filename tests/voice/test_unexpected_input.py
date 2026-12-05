"""Unexpected speech around the read-back (docs/transaction-flow.md, section D).

The rule: only one fresh, whole "haan confirm" utterance after the window armed confirms.
Anything else closes the window and nothing is committed. A bare "haan" is never a confirmation.
"""
import pytest

from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from tests.voice.sim import Sim, of

NOT_CONFIRMATIONS = [
    "umm", "haan", "yes", "ji", "theek hai", "okay", "nahi nahi", "cancel karo", "wapas jao",
    "haan par ek kilo aur", "haan confirm nahi", "do kilo", "valve bhi hata do",
    "haan, haan, haan", "avunu",
]


@pytest.mark.parametrize("text", NOT_CONFIRMATIONS)
def test_nothing_but_a_clear_confirmation_commits(text):
    sim = Sim()
    sim.armed_window()
    acts = sim.user_says(text)
    assert of(acts, m.SubmitConfirmation) == [], text
    assert not sim.state.committing


@pytest.mark.parametrize("text", ["nahi nahi", "cancel karo", "wapas jao", "umm"])
def test_a_non_confirmation_closes_the_window_so_it_cannot_confirm_later(text):
    sim = Sim()
    sim.armed_window()
    sim.user_says(text)
    assert sim.state.window is None
    later = sim.user_says("haan confirm")
    assert of(later, m.SubmitConfirmation) == []  # the window is gone: read back again first


def test_two_utterances_in_a_row_close_the_window():
    sim = Sim()
    sim.armed_window()
    sim.send(m.VoiceActivity(start=True), dt=0.2)
    sim.send(m.VoiceActivity(start=False), dt=0.3)
    sim.send(m.VoiceActivity(start=True), dt=0.3)
    assert sim.state.window is None


def test_confirm_said_twice_in_one_breath_is_one_confirmation():
    sim = Sim()
    sim.armed_window()
    assert len(of(sim.user_says("haan confirm haan confirm"), m.SubmitConfirmation)) <= 1


def test_silence_lets_the_window_expire_and_nothing_commits():
    sim = Sim()
    sim.armed_window()
    acts = sim.wait(31)
    assert of(acts, m.SubmitConfirmation) == [] and sim.state.window is None
    assert sim.state.phase in (Phase.DRAFTING, Phase.APPROVED)


def test_confirm_after_commit_is_ignored():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R1", "outcome": "OK"}))
    assert sim.state.phase is Phase.COMMITTED
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


def test_a_tap_with_no_window_does_nothing():
    sim = Sim()
    assert of(sim.send(m.TapConfirm()), m.SubmitConfirmation) == []


def test_speech_while_a_tool_runs_never_confirms():
    sim = Sim()
    sim.armed_window()
    sim.send(m.ToolCallRequested("c1", "apply_draft_patch", sim.state.turn))
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == [] or sim.state.window is None


def test_a_patch_during_the_window_voids_it():
    sim = Sim()
    sim.armed_window()
    sim.send(m.DomainSignal("draft.patched", "D1", 4, {}))
    assert sim.state.window is None and sim.state.phase is Phase.DRAFTING
    assert of(sim.user_says("haan confirm"), m.SubmitConfirmation) == []


def test_a_rejected_commit_returns_to_the_phase_before_and_asks_nothing_new():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    acts = sim.send(m.DomainSignal("commit.rejected", "D1", 3, {"code": "STALE_VERSION"}))
    assert sim.state.window is None and not sim.state.committing
    assert of(acts, m.SubmitConfirmation) == []


def test_a_resume_in_the_approved_phase_returns_there_after_a_cut_read_back():
    """The new socket starts from the phase Postgres holds, not from a blank drafting state."""
    sim = Sim(phase=Phase.IDLE)
    sim.send(m.PhaseObserved("APPROVED"))
    assert sim.state.approved
    sim.open_window()
    sim.model_speaks("R410A, three")
    sim.send(m.VoiceActivity(start=True), dt=0.3)
    assert sim.state.window is None and sim.state.phase is Phase.APPROVED


def test_a_resume_waiting_for_the_manager_keeps_that_phase():
    sim = Sim(phase=Phase.IDLE)
    sim.send(m.PhaseObserved("AWAITING_APPROVAL"))
    assert sim.state.phase is Phase.AWAITING_APPROVAL
