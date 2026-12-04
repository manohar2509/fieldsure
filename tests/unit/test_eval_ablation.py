"""The ablation's switches, without a database."""

from eval.ablation import (
    ARMS,
    SCENARIOS,
    Cell,
    _seams_removed,
    arms_for,
    markdown_table,
    outcomes_report,
)
from services.core.workflows import approvals, commit, confirmation, validation


def test_arm_and_scenario_keys_are_unique():
    assert len({a.key for a in ARMS}) == len(ARMS)
    assert len({s.key for s in SCENARIOS}) == len(SCENARIOS)


def test_the_db_check_arm_is_only_for_the_race():
    for scenario in SCENARIOS:
        has_it = any(a.drop_db_check for a in arms_for(scenario))
        assert has_it == (scenario.key == "last_unit_race")


def test_each_seam_is_switched_off_inside_the_block_and_restored_after():
    before = (
        approvals.decision_row,
        approvals.require_approval,
        commit.operation_id_for,
        commit.check_fences,
        confirmation.check_fences,
        validation.check_fences,
    )
    with _seams_removed(("revision_binding", "idempotency", "approval_requirement",
                         "session_fences")):
        assert approvals.decision_row is not before[0]
        assert approvals.require_approval(None, None, None) is None
        assert commit.operation_id_for("d") != commit.operation_id_for("d")
        assert commit.check_fences(None, None, None) is None
        assert confirmation.check_fences(None, None, None) is None
        assert validation.check_fences(None, None, None) is None
    assert before == (
        approvals.decision_row,
        approvals.require_approval,
        commit.operation_id_for,
        commit.check_fences,
        confirmation.check_fences,
        validation.check_fences,
    )


def test_governed_arm_changes_nothing():
    governed = ARMS[0]
    assert governed.removed == () and not governed.direct
    before = approvals.require_approval
    with _seams_removed(governed.removed):
        assert approvals.require_approval is before


def test_table_and_report_show_failures_over_runs():
    cell = Cell(n=30, failures=3)
    cell.outcomes["COMMITTED"] = 3
    cell.outcomes["APPROVAL_REQUIRED"] = 27
    results = {SCENARIOS[0].key: {"governed": Cell(n=30), "direct_tool": cell}}
    assert "| 0/30 | 3/30 |" in markdown_table(results)
    assert "COMMITTED x3" in outcomes_report(results)
