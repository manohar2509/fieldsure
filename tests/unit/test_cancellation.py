"""Pure cancellation policy: exact entitlement, original prices and integer arithmetic."""

from dataclasses import FrozenInstanceError, replace

import pytest

from services.core.domain.cancellation import (
    CancellationDecision,
    CancellationSelection,
    ReservationLine,
    evaluate_cancellation,
)
from services.core.domain.contracts import ErrorCode, ToolError

GAS = ReservationLine(
    "OP-original", 2, "RES-gas", "RF-410A", "V-17", 2000, 2000, 0, 0, True, 320, True
)
SENSOR = ReservationLine(
    "OP-original", 1, "RES-sensor", "PT-01", "DEPOT", 1, 1, 0, 0, True, 420000, False
)


def choose(line=GAS, qty=2000):
    return CancellationSelection(
        line.original_operation_id, line.original_line_no, line.reservation_id, qty
    )


def evaluate(reservations=(GAS, SENSOR), selection=None, expected=2, current=2):
    return evaluate_cancellation(
        "OP-original",
        expected,
        current,
        reservations,
        [choose()] if selection is None else selection,
    )


def error(result, code):
    assert isinstance(result, ToolError)
    assert result.code == code


def test_full_gas_cancellation_keeps_sensor_and_removes_charge():
    decision = evaluate()
    assert isinstance(decision, CancellationDecision)
    assert decision.released_paise == 640000 and decision.remaining_total_paise == 0
    assert decision.releases[0].physical_release_qty == 2000
    assert decision.releases[0].remaining_qty == 0
    assert [(line.line.part_id, line.qty) for line in decision.remaining_lines] == [("PT-01", 1)]
    assert GAS.remaining_qty == 2000  # Pure decision, no caller-owned ledger mutation.


def test_partial_release_preserves_original_rate_and_covered_internal_cost():
    decision = evaluate(selection=[choose(qty=500)])
    assert decision.released_paise == 160000
    assert decision.remaining_total_paise == 480000
    gas = next(line for line in decision.remaining_lines if line.line == GAS)
    assert gas.qty == gas.remaining_qty == 1500
    assert gas.line.rate_paise == 320
    sensor = next(line for line in decision.remaining_lines if line.line == SENSOR)
    assert sensor.amount_paise == 0 and sensor.line.rate_paise == 420000


def test_previously_released_issued_and_dispatched_stock_stays_accounted_for():
    gas = replace(GAS, remaining_qty=1200, issued_qty=300, dispatched_qty=200)
    decision = evaluate(reservations=[gas], selection=[choose(gas, 1000)])
    assert decision.releases[0].remaining_qty == 200
    assert decision.remaining_lines[0].qty == 500  # 200 dispatched plus 300 already used.
    assert decision.remaining_total_paise == 160000
    assert decision.released_paise == 320000
    error(evaluate(reservations=[gas], selection=[choose(gas, 1001)]), ErrorCode.OVER_RELEASE)


def test_procurement_reduces_estimate_without_physical_stock_release():
    procurement = replace(GAS, reserve=False, warehouse_id="PROCUREMENT")
    decision = evaluate(reservations=[procurement], selection=[choose(procurement, 500)])
    assert decision.releases[0].physical_release_qty == 0
    assert decision.releases[0].qty == 500 and decision.released_paise == 160000
    assert decision.remaining_total_paise == 480000


def test_covered_reservation_can_be_cancelled_without_charging_customer():
    decision = evaluate(selection=[choose(SENSOR, 1)])
    assert decision.releases[0].physical_release_qty == 1
    assert decision.released_paise == 0 and decision.remaining_total_paise == 640000


@pytest.mark.parametrize("qty", [0, -1, True, False, 1.0, 0.5, "1", None])
def test_cancellation_qty_requires_positive_integer(qty):
    error(evaluate(selection=[choose(qty=qty)]), ErrorCode.QTY_OUT_OF_RANGE)


@pytest.mark.parametrize("expected,current", [(1, 2), (3, 2), (True, 2), (2.0, 2), (0, 2)])
def test_exact_work_order_revision_is_required(expected, current):
    error(evaluate(expected=expected, current=current), ErrorCode.STALE_VERSION)


@pytest.mark.parametrize(
    "changes",
    [
        {"original_qty": 0},
        {"original_qty": 2000.0},
        {"remaining_qty": 2001},
        {"remaining_qty": -1},
        {"remaining_qty": True},
        {"issued_qty": 1},
        {"issued_qty": -1},
        {"dispatched_qty": 2001},
        {"dispatched_qty": -1},
        {"rate_paise": -1},
        {"rate_paise": 320.0},
        {"billable": 1},
        {"reserve": 0},
        {"original_line_no": True},
        {"original_line_no": 0},
        {"reservation_id": ""},
        {"part_id": " "},
        {"warehouse_id": ""},
    ],
)
def test_malformed_authoritative_ledger_is_rejected(changes):
    gas = replace(GAS, **changes)
    error(evaluate(reservations=[gas], selection=[choose(gas)]), ErrorCode.ILLEGAL_STATE)


def test_snapshot_and_selection_references_must_match_original_authorisation():
    foreign = replace(GAS, original_operation_id="OP-foreign")
    error(evaluate(reservations=[foreign]), ErrorCode.OPERATION_CONFLICT)
    for changes in [
        {"original_operation_id": "OP-foreign"},
        {"original_line_no": 99},
        {"reservation_id": "RES-unknown"},
        {"original_line_no": False},
    ]:
        error(evaluate(selection=[replace(choose(), **changes)]), ErrorCode.UNKNOWN_LINE)


def test_duplicate_refs_and_unknown_refs_are_not_merged_or_ignored():
    error(evaluate(selection=[choose(), choose(qty=1)]), ErrorCode.DUPLICATE_LINE)
    error(evaluate(reservations=[GAS, GAS]), ErrorCode.ILLEGAL_STATE)
    error(
        evaluate(reservations=[GAS, replace(SENSOR, original_line_no=2)]), ErrorCode.ILLEGAL_STATE
    )
    error(evaluate(selection=[]), ErrorCode.QTY_OUT_OF_RANGE)
    error(evaluate(reservations=[]), ErrorCode.UNKNOWN_LINE)


@pytest.mark.parametrize(
    "remaining,issued,dispatched,qty",
    [(0, 0, 0, 1), (0, 2000, 0, 1), (2000, 0, 2000, 1), (1000, 0, 0, 1001)],
)
def test_cannot_release_exhausted_used_dispatched_or_excess_qty(remaining, issued, dispatched, qty):
    gas = replace(GAS, remaining_qty=remaining, issued_qty=issued, dispatched_qty=dispatched)
    error(evaluate(reservations=[gas], selection=[choose(gas, qty)]), ErrorCode.OVER_RELEASE)


def test_deterministic_order_and_immutable_decision():
    first = evaluate(selection=[choose(), choose(SENSOR, 1)])
    second = evaluate(reservations=[SENSOR, GAS], selection=[choose(SENSOR, 1), choose()])
    assert first == second
    assert first.remaining_lines == ()
    with pytest.raises(FrozenInstanceError):
        first.released_paise = 0
    with pytest.raises(FrozenInstanceError):
        first.releases[0].line.rate_paise = 0


def test_large_integer_and_subrupee_rates_have_no_rounding_or_repricing():
    gas = replace(GAS, original_qty=10**18, remaining_qty=10**18, rate_paise=7)
    decision = evaluate(reservations=[gas], selection=[choose(gas, 1)])
    assert decision.released_paise == 7
    assert decision.remaining_total_paise == (10**18 - 1) * 7
