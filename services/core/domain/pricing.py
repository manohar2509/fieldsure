"""Price draft lines from contract and catalogue data. Pure: no database.

The server sets coverage, who pays, rate and amount. Whatever the model sent for those fields
is overwritten (non-negotiable 1). A part the contract does not list has coverage "unknown" and
is charged until a rule escalates it, never assumed covered. Money is integer paise.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from services.core.domain.contracts import DraftLine


@dataclass(frozen=True)
class PricingInputs:
    contract_id: str | None  # None when no contract is valid today
    covered: Mapping[str, bool]  # part id -> covered by the contract
    rates: Mapping[str, int]  # part id -> unit price in paise


def coverage_of(inputs: PricingInputs, part_id: str) -> str:
    if part_id not in inputs.covered:
        return "unknown"
    return "covered" if inputs.covered[part_id] else "excluded"


def price_lines(lines: Sequence[DraftLine], inputs: PricingInputs) -> list[DraftLine]:
    priced = []
    for line in lines:
        coverage = coverage_of(inputs, line.part_id)
        billable = coverage != "covered"
        rate = inputs.rates[line.part_id]
        priced.append(line.model_copy(update={
            "coverage": coverage,
            "billable": billable,
            "rate_paise": rate,
            "amount_paise": line.qty * rate if billable else 0,
        }))
    return priced
