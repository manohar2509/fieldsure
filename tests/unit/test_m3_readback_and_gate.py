"""Unit tests for M3 cancellation read-back and draft-kind-aware gate."""

from services.core.domain import readback
from services.core.domain.contracts import (
    CancellationMetadata,
    CancellationSelection,
    DraftBody,
    DraftLine,
)
from services.core.domain.results import PartInfo
from services.core.domain.state.gate import allowed_tools, check_gate
from services.core.domain.state.phase import Phase


def test_cancellation_readback_includes_operation_qty_released_and_remaining():
    body = DraftBody(
        work_order_id="WO-4412",
        kind="cancel",
        lines=[
            DraftLine(
                part_id="RF-410A",
                qty=2000,
                warehouse_id="V-17",
                billable=True,
                coverage="excluded",
                rate_paise=320,
                amount_paise=640000,
            )
        ],
        cancellation=CancellationMetadata(
            original_operation_id="OP-1",
            expected_work_order_version=2,
            reason="CUSTOMER_DECLINED",
            selections=[
                CancellationSelection(original_line_no=1, reservation_id="OP-1:1", qty=2000)
            ],
            remaining_total_paise=120000,
        ),
    )
    parts = {
        "RF-410A": PartInfo(
            part_id="RF-410A", name="R410A refrigerant gas", unit="g", min_qty=500, max_qty=10000
        )
    }
    warehouses = {"V-17": "Van V-17"}
    for lang in ("en", "hi-en", "te-en"):
        text, critical = readback.build(body, parts, warehouses, [("r410a", "RF-410A")], lang)
        assert "cancel" in critical
        assert "2 kg|2000 g" in critical
        assert "6400" in critical
        assert "1200" in critical
        assert "2 kg" in text


def test_cancel_draft_gate_allows_propose_cancellation_and_blocks_authorise_patch():
    for phase in (Phase.DRAFTING, Phase.READING_BACK, Phase.AWAITING_CONFIRMATION):
        assert check_gate("propose_cancellation", phase, draft_kind="cancel") is None
        err = check_gate("apply_draft_patch", phase, draft_kind="cancel")
        assert err is not None and err.code == "ILLEGAL_STATE"
        assert "propose_cancellation" in allowed_tools(phase, draft_kind="cancel")
        assert "request_approval" not in allowed_tools(phase, draft_kind="cancel")
