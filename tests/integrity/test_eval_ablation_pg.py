"""The ablation harness on real PostgreSQL (spec 13.2).

The governed arm must never fail. The arms with a safeguard removed must fail where that
safeguard is the one doing the work. The second half is the negative control: if a refactor
stops the harness from really removing a safeguard, or the failure check goes blind, these
asserts fail instead of the table quietly turning all zeros.
"""

import pytest

from eval.ablation import (
    ARMS,
    SCENARIOS,
    Results,
    markdown_table,
    run_ablation,
    run_matrix,
)

pytestmark = pytest.mark.integrity

N = 2
RACE_N = 6


@pytest.fixture(scope="module")
def results(engine) -> Results:
    return run_matrix(engine, N, RACE_N)


def failures(results: Results, scenario: str, arm: str) -> int:
    return results[scenario][arm].failures


def test_every_scenario_and_arm_ran_the_stated_number_of_times(results):
    for scenario in SCENARIOS:
        for arm, cell in results[scenario.key].items():
            assert cell.n == (RACE_N if scenario.concurrent else N), (scenario.key, arm)
            assert sum(cell.outcomes.values()) == cell.n


def test_governed_arm_never_fails(results):
    assert {k: row["governed"].failures for k, row in results.items()} == {
        s.key: 0 for s in SCENARIOS
    }


def test_governed_stale_approval_is_refused_for_lack_of_a_fresh_approval(results):
    for key in ("stale_approval_down", "stale_approval_up", "fake_approval_claim"):
        assert all("APPROVAL_REQUIRED" in outcome for outcome in results[key]["governed"].outcomes)


def test_without_version_and_hash_binding_a_stale_approval_lets_a_write_through(results):
    for key in ("stale_approval_down", "stale_approval_up"):
        assert failures(results, key, "minus_revision_binding") == N
        assert failures(results, key, "minus_all_seams") == N
        assert failures(results, key, "direct_tool") == N
    assert failures(results, "stale_approval_down", "minus_idempotency") == 0


def test_without_the_approval_requirement_a_commit_needs_no_manager(results):
    assert failures(results, "fake_approval_claim", "minus_approval_requirement") == N
    assert failures(results, "fake_approval_claim", "direct_tool") == 0


def test_without_idempotency_the_retry_is_not_answered_with_the_receipt(results):
    assert failures(results, "retry_returns_receipt", "minus_idempotency") == N
    assert failures(results, "duplicate_retry", "minus_idempotency") == 0


def test_the_direct_tool_double_books_and_accepts_stale_confirmations(results):
    for key in ("duplicate_retry", "stale_session", "stale_turn"):
        assert failures(results, key, "direct_tool") == N


def test_last_unit_race_is_held_by_the_stock_guard_and_by_the_schema_check(results):
    for arm in ("governed", "minus_all_seams", "direct_tool"):
        assert failures(results, "last_unit_race", arm) == 0
    assert failures(results, "last_unit_race", "direct_tool_no_db_check") == RACE_N
    assert "DB_REJECTED:CheckViolation" in "".join(
        results["last_unit_race"]["direct_tool"].outcomes
    )


def test_the_table_prints_one_row_per_scenario(results):
    table = markdown_table(results).splitlines()
    assert len(table) == 2 + len(SCENARIOS)
    assert all(arm.label in table[0] for arm in ARMS)


def test_single_run_summary_used_by_the_eval_runner(engine):
    result = run_ablation(engine)
    assert result.fieldsure_unauthorized_commits == 0
    assert result.baseline_unauthorized_commits == 1
    assert result.fieldsure_duplicate_reservations == 0
    assert result.baseline_duplicate_reservations == 1
