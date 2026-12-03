"""Apply a patch to draft lines. Pure: no database, no clock.

The caller loads a `Catalog` (limits, sources, parts fitted to the asset) and gets back the new
lines or a `ToolError`. Nothing is changed unless the whole patch is valid.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from services.core.domain.contracts import ApplyDraftPatch, DraftLine, ErrorCode, ToolError


@dataclass(frozen=True)
class Catalog:
    limits: Mapping[str, tuple[int, int]]  # part id -> (min qty, max qty)
    warehouses: frozenset[str]
    fitted: frozenset[str]  # part ids fitted to this job's equipment


def _error(code: ErrorCode, message: str) -> ToolError:
    return ToolError(code=code, message=message)


def _qty_error(catalog: Catalog, part_id: str, qty: int) -> ToolError | None:
    low, high = catalog.limits[part_id]
    if low <= qty <= high:
        return None
    return _error(ErrorCode.QTY_OUT_OF_RANGE,
                  f"{part_id} quantity must be between {low} and {high}")


def _add_error(
    catalog: Catalog, current: Mapping[str, DraftLine], line: DraftLine
) -> ToolError | None:
    if line.part_id not in catalog.limits:
        return _error(ErrorCode.UNKNOWN_PART, f"Unknown part {line.part_id}")
    if line.part_id not in catalog.fitted:
        return _error(ErrorCode.UNKNOWN_PART, f"{line.part_id} is not fitted to this equipment")
    if line.part_id in current:
        return _error(ErrorCode.DUPLICATE_LINE, f"{line.part_id} is already on the draft")
    if line.warehouse_id is not None and line.warehouse_id not in catalog.warehouses:
        return _error(ErrorCode.UNKNOWN_WAREHOUSE, f"Unknown source {line.warehouse_id}")
    return _qty_error(catalog, line.part_id, line.qty)


def apply_patch(
    lines: Sequence[DraftLine], patch: ApplyDraftPatch, catalog: Catalog
) -> list[DraftLine] | ToolError:
    """Remove, then change quantities, then add. Returns new lines; the input is not touched."""
    current = {ln.part_id: ln.model_copy() for ln in lines}
    for part_id in patch.remove_part_ids:
        if current.pop(part_id, None) is None:
            return _error(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
    for part_id, qty in patch.set_qty.items():
        if part_id not in current:
            return _error(ErrorCode.UNKNOWN_LINE, f"{part_id} is not on the draft")
        if (err := _qty_error(catalog, part_id, qty)) is not None:
            return err
        current[part_id].qty = qty
    for line in patch.add:
        if (err := _add_error(catalog, current, line)) is not None:
            return err
        current[line.part_id] = line.model_copy()
    return list(current.values())
