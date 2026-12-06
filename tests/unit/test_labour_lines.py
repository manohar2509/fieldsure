"""Unit tests for S3 labour and service lines (CR42): pricing, patching, evaluate, read-back, hash, and ERP invoice."""
from __future__ import annotations

import pytest

from services.core.domain import readback
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftBody,
    DraftLine,
    ErrorCode,
    RuleId,
    ToolError,
    canonical_hash,
)
from services.core.domain.results import PartInfo
from services.core.domain.rules.evaluate import Snapshot, evaluate
from services.core.domain.rules.patching import Catalog, apply_patch
from services.core.domain.rules.pricing import (
    PricingInputs,
    price_lines,
    resolve_rate_paise,
    round_half_up_paise,
)
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox.payload import SnapshotLine


def test_round_half_up_paise_and_rate_resolution():
    assert round_half_up_paise(10000) == 1
    assert round_half_up_paise(15000) == 2
    assert round_half_up_paise(14999) == 1
    assert round_half_up_paise(0) == 0
    with pytest.raises(ValueError):
        round_half_up_paise(-1)

    overrides = [
        (None, "gold", 50000),
        ("CL-01", None, 45000),
        ("CL-01", "gold", 40000),
    ]
    assert resolve_rate_paise(60000, tier="gold", client_id="CL-01", overrides=overrides) == 40000
    assert resolve_rate_paise(60000, tier="silver", client_id="CL-01", overrides=overrides) == 45000
    assert resolve_rate_paise(60000, tier="gold", client_id="CL-02", overrides=overrides) == 50000
    assert resolve_rate_paise(60000, tier=None, client_id="CL-02", overrides=overrides) == 60000


def test_price_lines_for_labour_covered_and_billable():
    inputs = PricingInputs(
        contract_id="CON-1",
        covered={"LAB-DIAGNOSTIC": True, "LAB-REPAIR-HR": False},
        rates={},
        labour_rates={"LAB-DIAGNOSTIC": 80000, "LAB-REPAIR-HR": 60000},
    )
    lines = [
        DraftLine(part_id="LAB-DIAGNOSTIC", qty=1, warehouse_id="VAN-1", line_kind="labour"),
        DraftLine(part_id="LAB-REPAIR-HR", qty=2, line_kind="labour"),
    ]
    priced = price_lines(lines, inputs)
    assert priced[0].warehouse_id is None
    assert priced[0].coverage == "covered"
    assert priced[0].billable is False
    assert priced[0].rate_paise == 80000
    assert priced[0].amount_paise == 0

    assert priced[1].coverage == "excluded"
    assert priced[1].billable is True
    assert priced[1].rate_paise == 60000
    assert priced[1].amount_paise == 120000


def test_patching_and_evaluate_labour_lines():
    catalog = Catalog(
        limits={"RF-410A": (100, 5000)},
        warehouses=frozenset({"VAN-1"}),
        fitted=frozenset({"RF-410A"}),
        labour_limits={"LAB-REPAIR-HR": (1, 8)},
    )
    ok = apply_patch(
        [],
        ApplyDraftPatch(
            ctx={"session_id": "S-1", "turn_id": 1},
            add=[DraftLine(part_id="LAB-REPAIR-HR", qty=3, line_kind="labour")],
        ),
        catalog,
    )
    assert not isinstance(ok, ToolError)
    assert len(ok) == 1 and ok[0].line_kind == "labour" and ok[0].warehouse_id is None

    dup = apply_patch(
        ok,
        ApplyDraftPatch(
            ctx={"session_id": "S-1", "turn_id": 2},
            add=[DraftLine(part_id="LAB-REPAIR-HR", qty=1, line_kind="labour")],
        ),
        catalog,
    )
    assert isinstance(dup, ToolError) and dup.code == ErrorCode.DUPLICATE_LINE

    unknown = apply_patch(
        [],
        ApplyDraftPatch(
            ctx={"session_id": "S-1", "turn_id": 1},
            add=[DraftLine(part_id="LAB-TRAVEL", qty=1, line_kind="labour")],
        ),
        catalog,
    )
    assert isinstance(unknown, ToolError) and unknown.code == ErrorCode.UNKNOWN_PART

    out_of_range = apply_patch(
        [],
        ApplyDraftPatch(
            ctx={"session_id": "S-1", "turn_id": 1},
            add=[DraftLine(part_id="LAB-REPAIR-HR", qty=12, line_kind="labour")],
        ),
        catalog,
    )
    assert isinstance(out_of_range, ToolError) and out_of_range.code == ErrorCode.QTY_OUT_OF_RANGE

    snap = Snapshot(
        limits={},
        fitted=set(),
        stock={},
        sources={},
        tech_cap_paise=100000,
        client_cap_paise=500000,
        labour_limits={"LAB-REPAIR-HR": (1, 8)},
    )
    priced = [
        DraftLine(
            part_id="LAB-REPAIR-HR",
            qty=2,
            line_kind="labour",
            billable=True,
            coverage="excluded",
            rate_paise=60000,
            amount_paise=120000,
        )
    ]
    findings = evaluate(DraftBody(work_order_id="WO-1", lines=priced), snap)
    assert any(f.rule == RuleId.R08 and f.code == ErrorCode.TECH_CAP_EXCEEDED for f in findings)
    assert not any(f.rule == RuleId.R07 for f in findings)


def test_readback_and_canonical_hash_and_erp_invoice_for_labour():
    parts_map = {
        "LAB-REPAIR-HR": PartInfo(
            part_id="LAB-REPAIR-HR",
            name="Technician repair labour",
            unit="hr",
            min_qty=1,
            max_qty=24,
        )
    }
    line = DraftLine(
        part_id="LAB-REPAIR-HR",
        qty=2,
        line_kind="labour",
        billable=True,
        coverage="excluded",
        rate_paise=60000,
        amount_paise=120000,
    )
    body = DraftBody(work_order_id="WO-1", lines=[line])
    en_text, _ = readback.build(body, parts_map, {}, [], "en")
    hi_text, _ = readback.build(body, parts_map, {}, [], "hi-en")
    te_text, _ = readback.build(body, parts_map, {}, [], "te-en")
    assert "2 hours Technician repair labour, charged" in en_text
    assert "2 ghante Technician repair labour, charged" in hi_text
    assert "2 gantalu Technician repair labour, charged" in te_text

    part_body = DraftBody(
        work_order_id="WO-1",
        lines=[DraftLine(part_id="LAB-REPAIR-HR", qty=2, line_kind="part")],
    )
    assert canonical_hash(body) != canonical_hash(part_body)

    snap_line = SnapshotLine(
        line_no=1,
        part_id="LAB-REPAIR-HR",
        unit="hr",
        qty=2,
        warehouse_id="",
        line_kind="labour",
        source_kind="service",
        reserve=False,
        coverage="excluded",
        billable=True,
        rate_paise=60000,
        amount_paise=120000,
    )
    assert snap_line.line_kind == "labour"

    erp = FakeErpAdapter()
    ref = erp.create_invoice(
        "op-1:complete:invoice",
        "WO-1",
        [
            {
                "part_id": "LAB-REPAIR-HR",
                "qty": 2,
                "rate_paise": 60000,
                "amount_paise": 120000,
                "client_id": "CL-01",
                "line_kind": "labour",
            }
        ],
    )
    assert ref.doctype == "Sales Invoice"
