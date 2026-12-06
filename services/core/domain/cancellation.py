"""Pure cancellation policy over an immutable, server-owned reservation snapshot.

``remaining_qty`` is the unissued reservation balance. ``dispatched_qty`` is a
subset of that balance and cannot be cancelled. Previously issued quantities
remain chargeable: cancelling unused stock must never erase charges for use.
No current catalogue rate or coverage is an input; the original price survives.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from services.core.domain import procurement
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.vocab import Fulfilment


@dataclass(frozen=True)
class ReservationLine:
    original_operation_id: str
    original_line_no: int
    reservation_id: str
    part_id: str
    warehouse_id: str
    original_qty: int
    remaining_qty: int
    issued_qty: int
    dispatched_qty: int
    reserve: bool
    rate_paise: int
    billable: bool
    fulfilment: str | None = None  # procurement lines only (CR37)


@dataclass(frozen=True)
class CancellationSelection:
    original_operation_id: str
    original_line_no: int
    reservation_id: str
    qty: int


@dataclass(frozen=True)
class CancellationRelease:
    """One selected entitlement reduction, with an explicit physical stock delta."""

    line: ReservationLine
    qty: int
    physical_release_qty: int
    remaining_qty: int
    amount_paise: int


@dataclass(frozen=True)
class RemainingLine:
    """Authorised quantity still chargeable, including any previously issued amount."""

    line: ReservationLine
    qty: int
    remaining_qty: int
    amount_paise: int


@dataclass(frozen=True)
class CancellationDecision:
    original_operation_id: str
    work_order_version: int
    releases: tuple[CancellationRelease, ...]
    remaining_lines: tuple[RemainingLine, ...]
    released_paise: int
    remaining_total_paise: int


def _integer(value: object, minimum: int) -> bool:
    # bool is an int subclass; accepting it would turn true into a one-unit release.
    return type(value) is int and value >= minimum


def _identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _ledger_error(line: ReservationLine) -> str | None:
    if not all(
        _identifier(value)
        for value in (
            line.original_operation_id,
            line.reservation_id,
            line.part_id,
            line.warehouse_id,
        )
    ):
        return "Reservation identifiers must be nonempty and exact"
    if not _integer(line.original_line_no, 1) or not _integer(line.original_qty, 1):
        return "Reservation line number and original quantity must be positive integers"
    if not all(
        _integer(value, 0)
        for value in (line.remaining_qty, line.issued_qty, line.dispatched_qty, line.rate_paise)
    ):
        return "Reservation balances and original rate must be nonnegative integers"
    if type(line.reserve) is not bool or type(line.billable) is not bool:
        return "Reservation flags must be booleans"
    if line.remaining_qty + line.issued_qty > line.original_qty:
        return "Reservation balances exceed the authorised quantity"
    if line.dispatched_qty > line.remaining_qty:
        return "Dispatched quantity exceeds the unissued reservation balance"
    return None


def evaluate_cancellation(
    original_operation_id: str,
    expected_work_order_version: int,
    current_work_order_version: int,
    reservations: Sequence[ReservationLine],
    selection: Sequence[CancellationSelection],
) -> CancellationDecision | ToolError:
    """Validate every reference and quantity before calculating an immutable decision.

    The caller must supply every line of the original authorisation, including
    fully released/issued lines, from one authoritative snapshot. This function
    cannot establish assignment or transaction locks; its workflow caller must.
    ``physical_release_qty`` is zero for procurement (``reserve=False``), while
    its unused commercial entitlement and estimate still decrease.
    """
    if not _identifier(original_operation_id) or not _integer(current_work_order_version, 1):
        return ToolError(code=ErrorCode.ILLEGAL_STATE, message="Invalid authorisation snapshot")
    if not _integer(expected_work_order_version, 1):
        return ToolError(
            code=ErrorCode.STALE_VERSION, message="A valid work-order version is required"
        )
    if expected_work_order_version != current_work_order_version:
        return ToolError(code=ErrorCode.STALE_VERSION, message="The work order changed")

    by_id: dict[str, ReservationLine] = {}
    line_numbers: set[int] = set()
    for line in reservations:
        problem = _ledger_error(line)
        if problem:
            return ToolError(code=ErrorCode.ILLEGAL_STATE, message=problem)
        if line.original_operation_id != original_operation_id:
            return ToolError(
                code=ErrorCode.OPERATION_CONFLICT,
                message="Reservation belongs to another authorisation",
            )
        if line.reservation_id in by_id or line.original_line_no in line_numbers:
            return ToolError(code=ErrorCode.ILLEGAL_STATE, message="Duplicate reservation identity")
        by_id[line.reservation_id] = line
        line_numbers.add(line.original_line_no)

    if not selection:
        return ToolError(code=ErrorCode.QTY_OUT_OF_RANGE, message="Choose at least one reservation")
    quantities: dict[str, int] = {}
    selected_numbers: set[int] = set()
    for item in selection:
        if (
            not _identifier(item.reservation_id)
            or not _identifier(item.original_operation_id)
            or not _integer(item.original_line_no, 1)
        ):
            return ToolError(
                code=ErrorCode.UNKNOWN_LINE, message="Invalid original reservation reference"
            )
        if not _integer(item.qty, 1):
            return ToolError(
                code=ErrorCode.QTY_OUT_OF_RANGE,
                message="Cancellation quantity must be a positive integer",
            )
        if item.reservation_id in quantities or item.original_line_no in selected_numbers:
            return ToolError(
                code=ErrorCode.DUPLICATE_LINE, message="A reservation was selected twice"
            )
        selected = by_id.get(item.reservation_id)
        if (
            selected is None
            or item.original_operation_id != original_operation_id
            or item.original_line_no != selected.original_line_no
        ):
            return ToolError(
                code=ErrorCode.UNKNOWN_LINE, message="No matching original reservation line"
            )
        if selected.fulfilment in (Fulfilment.ORDERED, Fulfilment.RECEIVED):
            # A part on a purchase order or already here is never dropped by a voice cancel.
            return ToolError(code=ErrorCode.ILLEGAL_STATE, message=procurement.ALREADY_ORDERED)
        if item.qty > selected.remaining_qty - selected.dispatched_qty:
            return ToolError(
                code=ErrorCode.OVER_RELEASE,
                message="Cancellation exceeds the unused, undispatched quantity",
            )
        quantities[item.reservation_id] = item.qty
        selected_numbers.add(item.original_line_no)

    releases = []
    remaining_lines = []
    for line in sorted(reservations, key=lambda value: value.original_line_no):
        qty = quantities.get(line.reservation_id, 0)
        remaining = line.remaining_qty - qty
        if qty:
            releases.append(
                CancellationRelease(
                    line=line,
                    qty=qty,
                    physical_release_qty=qty if line.reserve else 0,
                    remaining_qty=remaining,
                    amount_paise=qty * line.rate_paise if line.billable else 0,
                )
            )
        chargeable_qty = remaining + line.issued_qty
        if chargeable_qty:
            remaining_lines.append(
                RemainingLine(
                    line=line,
                    qty=chargeable_qty,
                    remaining_qty=remaining,
                    amount_paise=chargeable_qty * line.rate_paise if line.billable else 0,
                )
            )
    return CancellationDecision(
        original_operation_id=original_operation_id,
        work_order_version=current_work_order_version,
        releases=tuple(releases),
        remaining_lines=tuple(remaining_lines),
        released_paise=sum(line.amount_paise for line in releases),
        remaining_total_paise=sum(line.amount_paise for line in remaining_lines),
    )
