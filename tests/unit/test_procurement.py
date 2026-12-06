"""Procurement rules, state order, lead time and wording (CR37). No database."""
import pytest

from services.core.domain import procurement
from services.core.domain.cancellation import (
    CancellationSelection,
    ReservationLine,
    evaluate_cancellation,
)
from services.core.domain.contracts import DraftBody, DraftLine, ErrorCode, RuleId, ToolError
from services.core.domain.rules.evaluate import Snapshot, evaluate
from services.core.domain.vocab import Fulfilment


def snap(limit, cost=420000):
    return Snapshot(
        limits={"PT": (1, 4)}, fitted={"PT"}, stock={}, sources={"BUY": "procurement", "VAN": "van"},
        tech_cap_paise=10**9, client_cap_paise=10**9, part_cost_paise={"PT": cost},
        procurement_limit_paise=limit)


def draft(source, qty=1):
    return DraftBody(work_order_id="WO", lines=[DraftLine(
        part_id="PT", qty=qty, warehouse_id=source, coverage="excluded", billable=True,
        rate_paise=500000, amount_paise=500000 * qty)])


def r12(findings):
    return [f for f in findings if f.rule == RuleId.R12]


def test_r12_warns_above_the_limit_so_a_manager_must_approve():
    found = r12(evaluate(draft("BUY"), snap(limit=419999)))
    assert [f.severity for f in found] == ["warn"] and found[0].code == ErrorCode.APPROVAL_REQUIRED


def test_r12_is_only_information_at_or_below_the_limit():
    assert [f.severity for f in r12(evaluate(draft("BUY"), snap(limit=420000)))] == ["info"]


def test_r12_ignores_parts_taken_from_a_van():
    assert r12(evaluate(draft("VAN"), snap(limit=1))) == []


def test_r12_counts_the_quantity():
    assert [f.severity for f in r12(evaluate(draft("BUY", 2), snap(limit=800000)))] == ["warn"]


def test_state_only_moves_forward():
    assert procurement.can_advance("requested", Fulfilment.ORDERED)
    assert procurement.can_advance("ordered", Fulfilment.RECEIVED)
    assert not procurement.can_advance("received", Fulfilment.ORDERED)
    assert not procurement.can_advance("ordered", Fulfilment.ORDERED)
    assert not procurement.can_advance(None, Fulfilment.RECEIVED)


def test_lead_time_prefers_the_part_then_the_server_default(monkeypatch):
    assert procurement.lead_range(5, 7) == (5, 7)
    assert procurement.lead_range(None, None) == (2, 3)
    monkeypatch.setenv("PROCUREMENT_DEFAULT_LEAD_DAYS_MIN", "4")
    monkeypatch.setenv("PROCUREMENT_DEFAULT_LEAD_DAYS_MAX", "6")
    assert procurement.lead_range(None, None) == (4, 6)
    assert procurement.erp_lead_range(3) == (3, 4)


def test_cost_limit_setting_has_a_conservative_default(monkeypatch):
    monkeypatch.delenv("PROCUREMENT_COST_LIMIT_PAISE", raising=False)
    assert procurement.cost_limit_paise() == 500_000
    monkeypatch.setenv("PROCUREMENT_COST_LIMIT_PAISE", "100000")
    assert procurement.cost_limit_paise() == 100_000
    monkeypatch.setenv("PROCUREMENT_COST_LIMIT_PAISE", "lots")
    assert procurement.cost_limit_paise() == 500_000


@pytest.mark.parametrize("language,text", [
    ("en", "ordered, about 2 to 3 days"), ("hi-en", "lagbhag 2 to 3 din"),
    ("te-en", "dadapu 2 to 3 rojulu")])
def test_the_source_is_said_as_a_range(language, text):
    assert text in procurement.source_phrase(2, 3, language)


def test_waiting_note_names_the_part_and_is_empty_when_all_arrived():
    waiting = [procurement.PartLine("Pressure transducer", "ordered", 2, 3)]
    assert "Pressure transducer" in procurement.waiting_note(waiting)
    assert "2 to 3 days" in procurement.waiting_note(waiting)
    done = [procurement.PartLine("Pressure transducer", "received", 2, 3)]
    assert procurement.waiting_note(done) == ""


def line(fulfilment):
    return ReservationLine("OP", 1, "OP:1", "PT", "BUY", 1, 1, 0, 0, False, 1, True, fulfilment)


@pytest.mark.parametrize("state,ok", [("requested", True), ("ordered", False), ("received", False)])
def test_only_a_requested_part_can_be_cancelled(state, ok):
    result = evaluate_cancellation("OP", 1, 1, [line(state)],
                                   [CancellationSelection("OP", 1, "OP:1", 1)])
    assert isinstance(result, ToolError) is (not ok)
    if not ok:
        assert result.code == ErrorCode.ILLEGAL_STATE
