"""Pure pricing: the server decides coverage, who pays and money. No database."""
import pytest

from services.core.domain.contracts import DraftLine
from services.core.domain.rules.pricing import PricingInputs, price_lines

INPUTS = PricingInputs(
    contract_id="C7",
    covered={"PT-01": True, "EV-01": True, "RF-410A": False},
    rates={"PT-01": 420000, "EV-01": 650000, "RF-410A": 320, "NEW-1": 1000},
)


def price(*lines, inputs=INPUTS):
    return {ln.part_id: ln for ln in price_lines(list(lines), inputs)}


def test_excluded_part_is_billed_at_quantity_times_rate():
    gas = price(DraftLine(part_id="RF-410A", qty=2500))["RF-410A"]
    assert (gas.coverage, gas.billable, gas.rate_paise, gas.amount_paise) == \
        ("excluded", True, 320, 800000)


def test_covered_part_costs_the_customer_nothing_but_keeps_its_rate():
    sensor = price(DraftLine(part_id="PT-01", qty=1))["PT-01"]
    assert (sensor.coverage, sensor.billable, sensor.rate_paise, sensor.amount_paise) == \
        ("covered", False, 420000, 0)


def test_part_not_in_the_contract_is_unknown_and_charged():
    new = price(DraftLine(part_id="NEW-1", qty=3))["NEW-1"]
    assert (new.coverage, new.billable, new.amount_paise) == ("unknown", True, 3000)


def test_without_a_valid_contract_nothing_is_covered():
    none = PricingInputs(contract_id=None, covered={}, rates=INPUTS.rates)
    sensor = price(DraftLine(part_id="PT-01", qty=1), inputs=none)["PT-01"]
    assert (sensor.coverage, sensor.billable, sensor.amount_paise) == ("unknown", True, 420000)


@pytest.mark.parametrize("sent", [
    {"billable": False, "coverage": "covered", "rate_paise": 1, "amount_paise": 1},
    {"billable": True, "coverage": "excluded", "rate_paise": 999999, "amount_paise": 999999},
])
def test_whatever_the_model_sent_is_overwritten(sent):
    gas = price(DraftLine(part_id="RF-410A", qty=1000, **sent))["RF-410A"]
    assert (gas.billable, gas.coverage, gas.rate_paise, gas.amount_paise) == \
        (True, "excluded", 320, 320000)


def test_input_lines_are_not_changed_and_amounts_are_integers():
    original = DraftLine(part_id="RF-410A", qty=3)
    priced = price_lines([original], INPUTS)[0]
    assert original.amount_paise == 0 and isinstance(priced.amount_paise, int)
