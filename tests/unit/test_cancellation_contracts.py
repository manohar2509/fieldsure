"""Approved CR15 keeps authorisation bytes stable and cancellation scope material."""

import pytest
from pydantic import ValidationError

from services.core.domain.contracts import (
    CancellationMetadata,
    CancellationSelection,
    DraftBody,
    DraftLine,
    ProposeCancellation,
    Receipt,
    ToolContext,
    canonical_hash,
)


def body(kind="authorise", **kw):
    return DraftBody(
        work_order_id="WO-4412",
        contract_id="C7",
        kind=kind,
        lines=[
            DraftLine(
                part_id="RF-410A",
                qty=2000,
                warehouse_id="V-17",
                coverage="excluded",
                billable=True,
                rate_paise=320,
                amount_paise=640000,
            )
        ],
        **kw,
    )


def scope(**kw):
    return CancellationMetadata(
        **{
            "original_operation_id": "OP-original",
            "expected_work_order_version": 2,
            "selections": [
                CancellationSelection(original_line_no=2, reservation_id="RES-gas", qty=2000)
            ],
            "remaining_total_paise": 0,
            **kw,
        }
    )


def test_authorisation_golden_hash_remains_unchanged():
    assert (
        canonical_hash(body()) == "917ddb91a7430cf8460a7ec7341329283269e1c8377675fe35f202ea95fa99b4"
    )


def test_cancel_requires_scope_and_authorisation_refuses_it():
    with pytest.raises(ValidationError):
        body("cancel")
    with pytest.raises(ValidationError):
        body(cancellation=scope())
    digest = canonical_hash(body("cancel", cancellation=scope()))
    for patch in [
        {"original_operation_id": "OP-other"},
        {"expected_work_order_version": 3},
        {"remaining_total_paise": 1},
        {
            "selections": [
                CancellationSelection(original_line_no=3, reservation_id="RES-other", qty=2000)
            ]
        },
    ]:
        assert canonical_hash(body("cancel", cancellation=scope(**patch))) != digest
    changed_notes = body("cancel", cancellation=scope(), notes="FYI")
    assert canonical_hash(changed_notes) == digest


@pytest.mark.parametrize("quantity", [True, False, 0, -1, 1.5, 1.0, "1"])
def test_proposal_rejects_non_strict_quantities(quantity):
    with pytest.raises(ValidationError):
        ProposeCancellation(
            ctx=ToolContext(session_id="s", turn_id=0),
            part_ids=["RF-410A"],
            original_operation_id="OP-original",
            expected_work_order_version=2,
            quantities={"RF-410A": quantity},
        )


def test_old_authorisation_receipt_still_parses():
    receipt = Receipt(
        operation_id="OP-original",
        kind="authorise",
        version=1,
        total_paise=640000,
        lines=body().lines,
    )
    assert receipt.original_operation_id is None and receipt.remaining_total_paise is None
