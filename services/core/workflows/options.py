"""Only an offered source can be selected; selection is a normal versioned patch."""

from services.core.domain.contracts import ApplyDraftPatch, ErrorCode, ToolError
from services.core.workflows import validation
from services.core.workflows.drafts import apply_draft_patch


def choose_option(conn, actor_id, work_order_id, request, fences):
    loaded = validation.target(conn, actor_id, work_order_id, request.ctx, fences, "choose_option")
    if isinstance(loaded, ToolError):
        return loaded
    wo, draft, _ = loaded
    portions = [line for line in draft.body.lines if line.part_id == request.part_id]
    if not portions:
        return ToolError(code=ErrorCode.UNKNOWN_LINE, message="That part is not on this draft")
    # One source for the whole need: a split part is put back together on the chosen source.
    line = portions[0].model_copy(update={"qty": sum(p.qty for p in portions)})
    snap = validation.snapshot(conn, wo)
    if request.warehouse_id not in snap.sources:
        return ToolError(code=ErrorCode.UNKNOWN_WAREHOUSE, message="Unknown stock source")
    if (
        snap.sources[request.warehouse_id] != "procurement"
        and snap.stock.get((request.warehouse_id, request.part_id), 0) < line.qty
    ):
        return ToolError(
            code=ErrorCode.INSUFFICIENT_STOCK, message="That source cannot supply this quantity"
        )
    replacement = line.model_copy(update={"warehouse_id": request.warehouse_id})
    return apply_draft_patch(
        conn,
        actor_id,
        work_order_id,
        ApplyDraftPatch(ctx=request.ctx, remove_part_ids=[line.part_id], add=[replacement]),
        fences,
    )
