"""Apply a patch to draft lines. Pure: no database, no clock.

The caller loads a `Catalog` (limits, sources, parts fitted to the asset) and gets back the new
lines or a `ToolError`. Nothing is changed unless the whole patch is valid.

One part may be on the draft more than once when each line has its own source (S1d, CR39). When
the model names no source, `Catalog.plan` decides the split from stock: van, then depot, then
procurement. A part and source pair is still on the draft only once.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from services.core.domain.contracts import ApplyDraftPatch, DraftLine, ErrorCode, ToolError

# part id, quantity -> (source, quantity) portions in fill order, or None when no source fits
Planner = Callable[[str, int], list[tuple[str, int]] | None]


@dataclass(frozen=True)
class Catalog:
    limits: Mapping[str, tuple[int, int]]  # part id -> (min qty, max qty)
    warehouses: frozenset[str]
    fitted: frozenset[str]  # part ids fitted to this job's equipment
    plan: Planner | None = None  # the server's split; None keeps a line without a source as is
    # service_id -> (min, max)
    labour_limits: Mapping[str, tuple[int, int]] = field(default_factory=dict)


def _error(code: ErrorCode, message: str) -> ToolError:
    return ToolError(code=code, message=message)


def _total_error(catalog: Catalog, part_id: str, lines: Sequence[DraftLine]) -> ToolError | None:
    is_labour = any(ln.line_kind == "labour" for ln in lines)
    limits_map = catalog.labour_limits if is_labour else catalog.limits
    low, high = limits_map[part_id]
    if low <= sum(ln.qty for ln in lines) <= high:
        return None
    return _error(ErrorCode.QTY_OUT_OF_RANGE,
                  f"{part_id} quantity must be between {low} and {high}")


def _add_error(
    catalog: Catalog, current: Sequence[DraftLine], line: DraftLine
) -> ToolError | None:
    if line.line_kind == "labour":
        if line.part_id not in catalog.labour_limits:
            return _error(ErrorCode.UNKNOWN_PART, f"Unknown service {line.part_id}")
        if any(ln.part_id == line.part_id for ln in current):
            return _error(ErrorCode.DUPLICATE_LINE, f"{line.part_id} is already on the draft")
        return None
    if line.part_id not in catalog.limits:
        return _error(ErrorCode.UNKNOWN_PART, f"Unknown part {line.part_id}")
    if line.part_id not in catalog.fitted:
        return _error(ErrorCode.UNKNOWN_PART, f"{line.part_id} is not fitted to this equipment")
    same = [ln for ln in current if ln.part_id == line.part_id]
    if same and line.warehouse_id is None:
        return _error(ErrorCode.DUPLICATE_LINE, f"{line.part_id} is already on the draft")
    if any(ln.warehouse_id == line.warehouse_id for ln in same):
        return _error(ErrorCode.DUPLICATE_LINE, f"{line.part_id} is already on the draft")
    if line.warehouse_id is not None and line.warehouse_id not in catalog.warehouses:
        return _error(ErrorCode.UNKNOWN_WAREHOUSE, f"Unknown source {line.warehouse_id}")
    return None


def _portions(catalog: Catalog, line: DraftLine) -> list[DraftLine]:
    """The lines one needed quantity becomes. A named source is kept as one line."""
    if line.line_kind == "labour":
        return [line.model_copy(update={"warehouse_id": None})]
    if line.warehouse_id is not None or catalog.plan is None:
        return [line.model_copy()]
    planned = catalog.plan(line.part_id, line.qty)
    if not planned:
        return [line.model_copy()]
    return [line.model_copy(update={"warehouse_id": w, "qty": q}) for w, q in planned]


def apply_patch(
    lines: Sequence[DraftLine], patch: ApplyDraftPatch, catalog: Catalog
) -> list[DraftLine] | ToolError:
    """Remove, then change quantities, then add. Returns new lines; the input is not touched."""
    current = [ln.model_copy() for ln in lines]
    touched: list[str] = []
    for part_id in patch.remove_part_ids:
        kept = [ln for ln in current if ln.part_id != part_id]
        if len(kept) == len(current):
            return _error(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
        current = kept
    for part_id, qty in patch.set_qty.items():
        portions = [ln for ln in current if ln.part_id == part_id]
        if not portions:
            return _error(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
        if len(portions) == 1:
            portions[0].qty = qty
        else:
            # More than one source: the new quantity is the whole need, split again by the server.
            replanned = _portions(catalog, portions[0].model_copy(
                update={"qty": qty, "warehouse_id": None}))
            current = [ln for ln in current if ln.part_id != part_id] + replanned
        touched.append(part_id)
    for line in patch.add:
        if (err := _add_error(catalog, current, line)) is not None:
            return err
        current.extend(_portions(catalog, line))
        touched.append(line.part_id)
    for part_id in dict.fromkeys(touched):
        if (err := _total_error(
                catalog, part_id, [ln for ln in current if ln.part_id == part_id])) is not None:
            return err
    return current
