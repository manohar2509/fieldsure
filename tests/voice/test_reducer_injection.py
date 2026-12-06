"""Server text turns: only when the model is done, nobody is speaking and no window is open."""
from services.core.voice import messages as m
from tests.voice.sim import Sim, of


def approved(version=7) -> m.DomainSignal:
    return m.DomainSignal("approval.decided", "D1", version, {"decision": "approved"})


def test_an_approval_is_injected_when_everything_is_quiet():
    sim = Sim()
    acts = sim.send(approved())
    assert of(acts, m.InjectText) == [
        m.InjectText("[system] approval granted for draft v7. Call prepare_confirmation "
                                  "before speaking.", "approval.decided:D1:7:approved")]


def test_a_rejection_carries_the_reason_code():
    sim = Sim()
    acts = sim.send(m.DomainSignal("approval.decided", "D1", 5,
                                   {"decision": "rejected", "reason": "OVER_CAP"}))
    text = of(acts, m.InjectText)[0].text
    assert "manager rejected v5" in text and "Do not call a tool" in text
    assert '"untrusted_text": "OVER_CAP"' in text


def test_nothing_is_injected_while_the_model_is_speaking():
    sim = Sim()
    sim.model_speaks()
    assert of(sim.send(approved(), dt=0.1), m.InjectText) == []
    assert of(sim.send(m.TurnComplete(), dt=0.1), m.InjectText)  # now it goes


def test_nothing_is_injected_while_the_technician_is_speaking():
    sim = Sim()
    sim.send(m.VoiceActivity(start=True))
    assert of(sim.send(approved(), dt=0.1), m.InjectText) == []
    assert of(sim.send(m.VoiceActivity(start=False), dt=0.5), m.InjectText)


def test_nothing_is_injected_while_a_tool_call_runs():
    sim = Sim()
    sim.send(m.ToolCallRequested("c1", "get_job_context", 0))
    assert of(sim.send(approved()), m.InjectText) == []
    sim.send(m.ToolCallFinished("c1"))
    sim.send(m.TurnComplete(), dt=0.1)
    assert of(sim.wait(4), m.InjectText)  # after the grace period for the model to carry on


def test_the_same_event_is_injected_once():
    sim = Sim()
    first = sim.send(approved())
    sim.send(m.TurnComplete(), dt=1.0)
    again = sim.send(approved(), dt=1.0)
    assert len(of(first, m.InjectText)) == 1 and of(again, m.InjectText) == []
    assert of(sim.send(approved(), dt=1.0), m.InjectText) == []


def test_a_duplicate_that_arrives_while_the_first_is_queued_is_not_queued_twice():
    sim = Sim()
    sim.model_speaks()
    sim.run(approved(), approved())
    assert len(sim.state.pending) == 1


def test_a_new_version_is_a_new_event():
    sim = Sim()
    sim.send(approved(7))
    sim.send(m.TurnComplete(), dt=1.0)
    assert of(sim.send(approved(8), dt=1.0), m.InjectText)


def test_injections_go_out_one_at_a_time():
    sim = Sim()
    sim.model_speaks()
    sim.send(approved(7), dt=0.1)
    sim.send(m.DomainSignal("commit.rejected", "D1", 7, {"code": "STALE_VERSION"}), dt=0.1)
    first = sim.send(m.TurnComplete(), dt=0.1)
    assert len(of(first, m.InjectText)) == 1
    assert len(sim.state.pending) == 1
    assert of(sim.send(m.TurnComplete(), dt=1.0), m.InjectText)  # the model finished replying


def test_nothing_is_injected_while_a_window_is_open():
    sim = Sim()
    sim.open_window()
    assert of(sim.send(approved(), dt=0.1), m.InjectText) == []
    closed = sim.send(m.DomainSignal("confirmation.window", "D1", 3, {"state": "closed"}), dt=0.1)
    assert of(closed, m.InjectText)  # held until the window was gone


def test_commit_done_is_injected_with_the_receipt():
    sim = Sim()
    acts = sim.send(m.DomainSignal("commit.done", "D1", 3, {
        "receipt_id": "R-4412-1", "outcome": "REPAIR_AUTHORIZED", "sync": "PENDING"}))
    assert of(acts, m.InjectText)[0].text == (
        "[system] committed receipt R-4412-1; outcome REPAIR_AUTHORIZED; sync PENDING")


def test_a_commit_rejection_is_injected_with_the_code():
    sim = Sim()
    acts = sim.send(m.DomainSignal("commit.rejected", "D1", 3, {"code": "STALE_VERSION"}))
    assert of(acts, m.InjectText)[0].text == "[system] request rejected: STALE_VERSION"


def test_a_successful_sync_is_not_announced_but_a_failed_one_is():
    sim = Sim()
    assert of(sim.send(m.DomainSignal("erp.sync", "D1", 3, {"state": "acked"})), m.InjectText) == []
    assert of(sim.send(m.DomainSignal("erp.sync", "D1", 3, {"state": "failed"})), m.InjectText)


def test_a_tool_turn_keeps_the_model_busy_until_it_carries_on_or_the_grace_runs_out():
    sim = Sim()
    sim.run(m.ToolCallRequested("c1", "get_job_context", 0), m.ToolCallFinished("c1"))
    sim.send(m.TurnComplete())
    assert sim.state.model_busy
    sim.wait(2)
    assert sim.state.model_busy  # negative: still within the grace period
    sim.wait(2)
    assert not sim.state.model_busy


def test_a_turn_without_tools_ends_the_model_busy_state_at_once():
    sim = Sim()
    sim.model_speaks()
    sim.send(m.TurnComplete())
    assert not sim.state.model_busy


def test_the_model_reporting_idle_or_in_progress_overrides_the_guess():
    sim = Sim()
    sim.run(m.ToolCallRequested("c1", "get_job_context", 0), m.ToolCallFinished("c1"))
    sim.send(m.TurnComplete(status="idle"))
    assert not sim.state.model_busy
    sim.model_speaks()
    sim.send(m.TurnComplete(status="in_progress"))
    assert sim.state.model_busy
