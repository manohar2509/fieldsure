"""Real PostgreSQL tests for the 30-scenario eval runner and manual baseline logger."""

import pytest

from eval.manual_baseline import ManualRun, append_manual_run, summarize_manual
from eval.runner import run_local_suite

pytestmark = pytest.mark.integrity


def test_eval_local_suite_runs_all_30_scenarios_and_ablation(engine):
    report = run_local_suite(engine)
    card = report["scorecard"]
    ablation = report["ablation"]
    assert card["n_total"] == 30
    assert card["final_exact_match_clean"] == 1.0
    assert card["unauthorized_commits"] == 0
    assert card["duplicate_reservations"] == 0
    # Audio/cost fields remain unmeasured (None) until real Gemini audio runs.
    assert card["first_meaningful_audio_p50_ms"] is None
    assert card["cost_per_successful_workflow_inr"] is None
    assert ablation["fieldsure_unauthorized_commits"] == 0
    assert ablation["baseline_unauthorized_commits"] == 1


def test_manual_baseline_summary(tmp_path):
    log = tmp_path / "manual.jsonl"
    assert summarize_manual([])["n_tasks"] == 0
    r1 = ManualRun("M1", "WO-4412", 180.0, 420.0, 2, False)
    r2 = ManualRun("M2", "WO-4420", 240.0, 600.0, 3, True)
    append_manual_run(log, r1)
    append_manual_run(log, r2)
    summary = summarize_manual([r1, r2])
    assert summary["n_tasks"] == 2
    assert summary["avg_active_tech_seconds"] == 210.0
    assert summary["incorrect_records"] == 1
