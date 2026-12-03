"""Unit tests for the M4 evaluation scenarios and scorecard calculator."""

from eval.scenarios import NOISE_LEVELS_DB, NOISE_PROFILES, SCENARIOS
from eval.scorecard import RunRecord, compute_scorecard


def test_thirty_p0_scenarios_and_noise_matrix_defined():
    assert len(SCENARIOS) == 30
    assert len({s.id for s in SCENARIOS}) == 30
    assert len(NOISE_PROFILES) == 5
    assert len(NOISE_LEVELS_DB) == 4


def test_scorecard_computes_measured_metrics_and_keeps_unmeasured_none():
    empty = compute_scorecard([])
    assert empty["n_total"] == 0
    assert empty["final_exact_match_clean"] is None
    assert empty["cost_per_successful_workflow_inr"] is None

    runs = [
        RunRecord(
            scenario_id="S01",
            condition="clean",
            exact_match=True,
            is_correction=False,
            correction_success=None,
            is_escalation=False,
            escalation_correct=None,
            unauthorized_commit=False,
            duplicate_reservation=False,
            valid_completion=True,
            first_audio_ms=650.0,
            barge_in_stop_ms=180.0,
            backend_decision_ms=42.0,
            sync_lag_ms=310.0,
            cost_inr=6.5,
        ),
        RunRecord(
            scenario_id="S06",
            condition="+10dB",
            exact_match=True,
            is_correction=True,
            correction_success=True,
            is_escalation=False,
            escalation_correct=None,
            unauthorized_commit=False,
            duplicate_reservation=False,
            valid_completion=True,
            first_audio_ms=890.0,
            cost_inr=7.5,
        ),
    ]
    card = compute_scorecard(runs)
    assert card["n_total"] == 2
    assert card["final_exact_match_clean"] == 1.0
    assert card["final_exact_match_noisy"] == 1.0
    assert card["correction_success"] == 1.0
    assert card["unauthorized_commits"] == 0
    assert card["duplicate_reservations"] == 0
    assert card["cost_per_successful_workflow_inr"] == 7.0
