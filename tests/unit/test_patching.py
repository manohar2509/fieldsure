"""Pure patch logic: no database."""
import pytest

from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    ToolContext,
    ToolError,
)
from services.core.domain.rules.patching import Catalog, apply_patch

CATALOG = Catalog(
    limits={"RF-410A": (1, 6000), "PT-01": (1, 4), "EV-01": (1, 2), "PT-D": (1, 4)},
    warehouses=frozenset({"V-17", "DEPOT-MADHAPUR"}),
    fitted=frozenset({"RF-410A", "PT-01", "EV-01"}),  # PT-D exists but is not fitted
)
CTX = ToolContext(session_id="s", turn_id=0)


def patch(**kw):
    return ApplyDraftPatch(ctx=CTX, **kw)


def line(part, qty, **kw):
    return DraftLine(part_id=part, qty=qty, **kw)


def run(lines, **kw):
    return apply_patch(lines, patch(**kw), CATALOG)


def test_add_creates_lines_in_order():
    out = run([], add=[line("RF-410A", 3000), line("PT-01", 1, warehouse_id="DEPOT-MADHAPUR")])
    assert [(ln.part_id, ln.qty) for ln in out] == [("RF-410A", 3000), ("PT-01", 1)]
    assert out[1].warehouse_id == "DEPOT-MADHAPUR"


def test_remove_then_set_qty_then_add_in_one_patch():
    start = [line("RF-410A", 3000), line("EV-01", 1)]
    out = run(start, remove_part_ids=["EV-01"], set_qty={"RF-410A": 2500}, add=[line("PT-01", 1)])
    assert [(ln.part_id, ln.qty) for ln in out] == [("RF-410A", 2500), ("PT-01", 1)]


def test_a_part_can_be_removed_and_added_back_in_one_patch():
    out = run([line("PT-01", 1)], remove_part_ids=["PT-01"],
              add=[line("PT-01", 1, warehouse_id="V-17")])
    assert out[0].warehouse_id == "V-17"


def test_the_input_lines_are_not_changed():
    start = [line("RF-410A", 3000)]
    run(start, set_qty={"RF-410A": 2000})
    assert start[0].qty == 3000


@pytest.mark.parametrize("kw,code", [
    ({"add": [line("NOPE", 1)]}, ErrorCode.UNKNOWN_PART),
    ({"add": [line("PT-D", 1)]}, ErrorCode.UNKNOWN_PART),            # exists, not fitted
    ({"set_qty": {"RF-410A": 7000}}, ErrorCode.QTY_OUT_OF_RANGE),    # above the 6,000 g bound
    ({"add": [line("PT-01", 5)]}, ErrorCode.QTY_OUT_OF_RANGE),
    ({"add": [line("PT-01", 1, warehouse_id="NOWHERE")]}, ErrorCode.UNKNOWN_WAREHOUSE),
    ({"remove_part_ids": ["EV-01"]}, ErrorCode.UNKNOWN_LINE),
    ({"set_qty": {"EV-01": 1}}, ErrorCode.UNKNOWN_LINE),
    ({"set_qty": {"RF-410A": 0}}, ErrorCode.QTY_OUT_OF_RANGE),
    ({"set_qty": {"RF-410A": 6001}}, ErrorCode.QTY_OUT_OF_RANGE),
])
def test_invalid_patches_are_rejected(kw, code):
    result = run([line("RF-410A", 3000)], **kw)
    assert isinstance(result, ToolError) and result.code is code


def test_adding_a_part_already_on_the_draft_is_a_duplicate():
    result = run([line("PT-01", 1)], add=[line("PT-01", 2)])
    assert isinstance(result, ToolError) and result.code is ErrorCode.DUPLICATE_LINE


def test_a_new_line_above_the_bound_is_rejected():
    result = run([], add=[line("RF-410A", 7000)])
    assert isinstance(result, ToolError) and result.code is ErrorCode.QTY_OUT_OF_RANGE


def test_bounds_are_inclusive():
    assert not isinstance(run([], add=[line("RF-410A", 6000)]), ToolError)
    assert not isinstance(run([], add=[line("RF-410A", 1)]), ToolError)


def test_an_empty_patch_returns_the_same_lines():
    start = [line("RF-410A", 3000)]
    assert [ln.model_dump() for ln in run(start)] == [ln.model_dump() for ln in start]
