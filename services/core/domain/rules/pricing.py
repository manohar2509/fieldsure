"""Price draft lines from contract and catalogue data. Pure: no database.

The server sets coverage, who pays, rate and amount. Whatever the model sent for those fields
is overwritten (non-negotiable 1). A part the contract does not list has coverage "unknown" and
is charged until a rule escalates it, never assumed covered. Money is integer paise.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from services.core.domain.contracts import DraftLine


def round_half_up_paise(raw_bp: int) -> int:
    """Round basis-point paise (1/10,000 of a rupee-paisa product) once, half up."""
    if raw_bp < 0:
        raise ValueError("raw_bp must be non-negative")
    return (raw_bp + 5000) // 10000


def resolve_rate_paise(
    default_rate: int,
    *,
    tier: str | None,
    client_id: str | None,
    overrides: Sequence[tuple[str | None, str | None, int]],
) -> int:
    """Pick the most specific rate: client+tier -> client -> tier -> default."""
    if client_id and tier:
        for ov_client, ov_tier, rate in overrides:
            if ov_client == client_id and ov_tier == tier:
                return rate
    if client_id:
        for ov_client, ov_tier, rate in overrides:
            if ov_client == client_id and ov_tier is None:
                return rate
    if tier:
        for ov_client, ov_tier, rate in overrides:
            if ov_client is None and ov_tier == tier:
                return rate
    return default_rate


@dataclass(frozen=True)
class PricingInputs:
    contract_id: str | None  # None when no contract is valid today
    covered: Mapping[str, bool]  # part or service id -> covered by the contract
    rates: Mapping[str, int]  # part id -> unit price in paise
    labour_rates: Mapping[str, int] = field(default_factory=dict)  # service id -> rate in paise
    labour_multiplier_bp: int = 10000  # 10000 = 1.0000x


def coverage_of(inputs: PricingInputs, part_id: str) -> str:
    if part_id not in inputs.covered:
        return "unknown"
    return "covered" if inputs.covered[part_id] else "excluded"


def price_lines(lines: Sequence[DraftLine], inputs: PricingInputs) -> list[DraftLine]:
    priced = []
    for line in lines:
        coverage = coverage_of(inputs, line.part_id)
        billable = coverage != "covered"
        if line.line_kind == "labour":
            rate = inputs.labour_rates.get(line.part_id, inputs.rates.get(line.part_id, 0))
            amount = (
                round_half_up_paise(line.qty * rate * inputs.labour_multiplier_bp)
                if billable
                else 0
            )
            priced.append(line.model_copy(update={
                "warehouse_id": None,
                "coverage": coverage,
                "billable": billable,
                "rate_paise": rate,
                "amount_paise": amount,
            }))
        else:
            rate = inputs.rates[line.part_id]
            priced.append(line.model_copy(update={
                "coverage": coverage,
                "billable": billable,
                "rate_paise": rate,
                "amount_paise": line.qty * rate if billable else 0,
            }))
    return priced
