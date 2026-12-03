"""Renewing the Live connection, disconnects, idle time, mode switch and usage."""
from dataclasses import replace

from services.core.domain.state.phase import Phase
from services.core.voice import messages as m
from services.core.voice.messages import Mode
from services.core.voice.reducer import IDLE_TIMEOUT_S, RENEW_AFTER_S, WAITING_LIMIT_S
from tests.voice.sim import Sim, of


def keep_alive(sim: Sim, total: float, step: float = 60.0) -> list:
    """Run the clock with some activity so the idle timeout does not fire first."""
    acts: list = []
    elapsed = 0.0
    while elapsed < total:
        acts += sim.send(m.DomainSignal("erp.sync", "D1", 3, {"state": "acked"}), dt=step)
        elapsed += step
    return acts


# ---- go_away and age ---------------------------------------------------------------------

def test_go_away_while_idle_renews_at_once():
    sim = Sim()
    acts = sim.send(m.GoAway(30))
    assert of(acts, m.RenewLive) == [m.RenewLive("go_away", Mode.LISTENING)]
    assert not sim.state.connected


def test_go_away_during_read_back_waits_for_the_window():
    sim = Sim()
    sim.open_window()
    assert of(sim.send(m.GoAway(30)), m.RenewLive) == []
    acts = sim.send(m.DomainSignal("confirmation.window", "D1", 3, {"state": "closed"}), dt=1)
    assert of(acts, m.RenewLive)


def test_go_away_during_confirmation_waits_for_a_commit_too():
    sim = Sim()
    sim.armed_window()
    sim.send(m.GoAway(30), dt=1)
    sim.user_says("haan confirm")
    assert sim.state.committing and not of(sim.log, m.RenewLive)
    done = sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-1"}), dt=1)
    assert of(done, m.InjectText) and not of(done, m.RenewLive)  # the receipt is spoken first
    assert of(sim.send(m.TurnComplete(), dt=3), m.RenewLive)


def test_go_away_with_no_time_left_in_a_window_fails_closed_to_tap_and_renews():
    sim = Sim()
    sim.armed_window()
    sim.send(m.GoAway(10), dt=0.5)
    acts = sim.wait(6)  # past the 10 s notice minus the 5 s margin
    assert of(acts, m.CloseWindow)[0].reason == "connection_ending"
    assert of(acts, m.ShowTapConfirm) and of(acts, m.RenewLive)


def test_go_away_never_renews_while_a_commit_is_running():
    sim = Sim()
    sim.armed_window()
    sim.send(m.GoAway(10))
    sim.user_says("haan confirm")
    assert of(sim.wait(30), m.RenewLive) == []


def test_go_away_waits_for_the_model_to_finish_speaking():
    sim = Sim()
    sim.model_speaks()
    assert of(sim.send(m.GoAway(30)), m.RenewLive) == []
    assert of(sim.send(m.TurnComplete(), dt=0.5), m.RenewLive)


def test_a_session_that_is_old_enough_renews_at_the_next_safe_moment():
    sim = Sim()
    acts = keep_alive(sim, RENEW_AFTER_S + 60)
    assert of(acts, m.RenewLive) == [m.RenewLive("age", Mode.LISTENING)]


def test_a_young_session_does_not_renew():
    sim = Sim()
    assert of(keep_alive(sim, RENEW_AFTER_S - 120), m.RenewLive) == []


def test_age_renewal_is_deferred_while_waiting_for_a_confirmation():
    sim = Sim()
    keep_alive(sim, RENEW_AFTER_S - 20, step=20.0)
    sim.armed_window()
    assert sim.state.phase is Phase.AWAITING_CONFIRMATION
    sim.send(m.Tick(), dt=25)  # past the soft limit, window still open
    assert not of(sim.log, m.RenewLive)
    assert of(sim.wait(10), m.RenewLive)  # the window ran out, so it is safe now


def test_at_the_hard_limit_an_open_window_is_closed_and_the_connection_renewed():
    sim = Sim()
    sim.armed_window()
    sim.state = replace(
        sim.state, renew_reason="age", renew_deadline=sim.t + 5,
        window=replace(sim.state.window, deadline=sim.t + 500))
    assert of(sim.wait(4), m.RenewLive) == []
    acts = sim.wait(2)
    assert of(acts, m.CloseWindow)[0].reason == "connection_ending"
    assert of(acts, m.ShowTapConfirm) and of(acts, m.RenewLive)


# ---- disconnects -------------------------------------------------------------------------

def test_a_drop_asks_for_a_new_session_at_once():
    sim = Sim()
    acts = sim.send(m.LiveDisconnected("network"))
    assert of(acts, m.RenewLive) == [m.RenewLive("disconnect", Mode.LISTENING)]


def test_a_drop_closes_an_open_window():
    sim = Sim()
    sim.armed_window()
    acts = sim.send(m.LiveDisconnected("network"))
    assert of(acts, m.CloseWindow)[0].reason == "reconnect"
    assert sim.state.window is None


def test_a_drop_during_commit_does_not_touch_the_window_and_renews_after_the_commit():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    acts = sim.send(m.LiveDisconnected("network"), dt=0.2)
    assert of(acts, m.CloseWindow) == [] and of(acts, m.RenewLive) == []
    assert sim.state.committing
    done = sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-9"}), dt=0.5)
    assert of(done, m.RenewLive) == [m.RenewLive("disconnect", Mode.LISTENING)]


def test_the_receipt_of_a_commit_that_finished_during_a_drop_is_not_lost():
    sim = Sim()
    sim.armed_window()
    sim.user_says("haan confirm")
    sim.send(m.LiveDisconnected("network"), dt=0.2)
    sim.send(m.DomainSignal("commit.done", "D1", 3, {"receipt_id": "R-9"}), dt=0.5)
    acts = sim.send(m.LiveReconnected(), dt=1.0)
    assert of(acts, m.InjectText)[0].text.startswith("[system] committed receipt R-9")


def test_audio_is_not_sent_while_disconnected_and_flows_again_after():
    sim = Sim()
    sim.send(m.LiveDisconnected("network"))
    assert of(sim.send(m.MicAudio(b"x")), m.SendAudio) == []
    sim.send(m.LiveReconnected(), dt=1.0)
    assert of(sim.send(m.MicAudio(b"x")), m.SendAudio) == [m.SendAudio(b"x")]


def test_tool_calls_and_busy_state_are_forgotten_on_a_drop():
    sim = Sim()
    sim.run(m.ModelAudio(b"a"), m.ToolCallRequested("c1", "get_job_context", 0))
    sim.send(m.LiveDisconnected("network"))
    assert not sim.state.model_busy and sim.state.tool_calls == frozenset()


def test_the_turn_generation_survives_a_reconnect_so_old_calls_stay_stale():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))
    sim.send(m.LiveDisconnected("network"), dt=1)
    sim.send(m.LiveReconnected(), dt=1)
    assert sim.state.turn == 1


# ---- mode switch -------------------------------------------------------------------------

def test_switching_to_push_to_talk_opens_a_new_session_in_that_mode():
    sim = Sim()
    acts = sim.send(m.ModeSwitchRequested(Mode.PTT))
    assert of(acts, m.RenewLive) == [m.RenewLive("switch_mode", Mode.PTT)]
    sim.send(m.LiveReconnected(mode=Mode.PTT), dt=1)
    assert sim.state.mode is Mode.PTT


def test_a_mode_switch_waits_for_a_confirmation_to_finish():
    sim = Sim()
    sim.armed_window()
    assert of(sim.send(m.ModeSwitchRequested(Mode.PTT)), m.RenewLive) == []


def test_asking_for_the_mode_it_already_has_does_nothing():
    sim = Sim()
    assert sim.send(m.ModeSwitchRequested(Mode.LISTENING)) == []


# ---- idle time and usage -----------------------------------------------------------------

def test_two_minutes_of_silence_ends_the_session():
    sim = Sim()
    assert of(sim.wait(IDLE_TIMEOUT_S - 5), m.CloseSession) == []
    assert of(sim.wait(10), m.CloseSession) == [m.CloseSession("idle_timeout")]
    assert sim.send(m.VoiceActivity(start=True)) == []  # a closed session ignores events


def test_speaking_resets_the_idle_timer():
    sim = Sim()
    sim.wait(100)
    sim.send(m.VoiceActivity(start=True))
    sim.send(m.VoiceActivity(start=False), dt=1)
    assert of(sim.wait(100), m.CloseSession) == []


def test_an_open_window_keeps_the_session_alive():
    sim = Sim()
    sim.armed_window()
    sim.wait(25)
    assert of(sim.log, m.CloseSession) == []


def _waiting_sim() -> Sim:
    sim = Sim()
    sim.send(m.DomainSignal("approval.requested", "d1", 3))
    assert sim.state.phase is Phase.AWAITING_APPROVAL
    return sim


def _wait_through(sim: Sim, seconds: float) -> list:
    """Wait in steps shorter than a renewal, reconnecting whenever the executor renews."""
    out: list = []
    left = seconds
    while left > 0:
        step = min(left, 100.0)
        out += sim.wait(step)
        left -= step
        if of(out, m.RenewLive) and not sim.state.connected:
            sim.send(m.LiveReconnected(mode=Mode.LISTENING))
    return out


def test_a_draft_waiting_for_the_manager_is_not_closed_for_idleness():
    sim = _waiting_sim()
    assert of(_wait_through(sim, 900), m.CloseSession) == []


def test_drafting_still_closes_after_the_idle_timeout():
    sim = Sim(phase=Phase.DRAFTING)
    assert of(sim.wait(IDLE_TIMEOUT_S + 1), m.CloseSession) == [m.CloseSession("idle_timeout")]


def test_a_waiting_session_closes_after_the_hard_limit():
    sim = _waiting_sim()
    assert of(_wait_through(sim, WAITING_LIMIT_S - 100), m.CloseSession) == []
    assert of(_wait_through(sim, 150), m.CloseSession) == [m.CloseSession("waiting_timeout")]


def test_renewing_the_connection_does_not_restart_the_hard_limit():
    sim = _waiting_sim()
    sim.wait(RENEW_AFTER_S + 1)
    assert of(sim.log, m.RenewLive)
    sim.send(m.LiveReconnected(mode=Mode.LISTENING))
    assert of(_wait_through(sim, WAITING_LIMIT_S - RENEW_AFTER_S - 120), m.CloseSession) == []
    assert of(_wait_through(sim, 150), m.CloseSession) == [m.CloseSession("waiting_timeout")]


def test_after_the_manager_decides_the_idle_timer_runs_again():
    sim = _waiting_sim()
    _wait_through(sim, 600)
    sim.send(m.DomainSignal("approval.decided", "d1", 3, {"decision": "rejected"}))
    assert sim.state.waiting_since is None
    assert of(sim.wait(IDLE_TIMEOUT_S - 5), m.CloseSession) == []
    assert of(sim.wait(10), m.CloseSession) == [m.CloseSession("idle_timeout")]


def test_a_disconnect_while_waiting_reopens_the_session():
    sim = _waiting_sim()
    sim.send(m.LiveDisconnected("network"))
    assert of(sim.log, m.RenewLive)[-1].reason == "disconnect"


def test_usage_tokens_add_up_by_kind():
    sim = Sim()
    sim.send(m.Usage(prompt_audio=145, prompt_text=237, output_audio=21, thoughts=162))
    sim.send(m.Usage(prompt_audio=10, output_text=9))
    assert sim.state.tokens == {"prompt_audio": 155, "prompt_text": 237, "output_audio": 21,
                                "output_text": 9, "thoughts": 162}
