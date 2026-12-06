"""The model-facing tool entry points. There is deliberately no commit tool."""

from services.core.workflows.approvals import request_approval
from services.core.workflows.cancellation import propose_cancellation
from services.core.workflows.completion import propose_completion, propose_credit_note
from services.core.workflows.confirmation import prepare_confirmation
from services.core.workflows.drafts import apply_draft_patch
from services.core.workflows.jobs import get_job_context
from services.core.workflows.options import choose_option
from services.core.workflows.parts import resolve_part
from services.core.workflows.pickup import collect_depot_parts as confirm_pickup
from services.core.workflows.status import get_operation_status
from services.core.workflows.validation import validate_draft

__all__ = [
    "apply_draft_patch",
    "get_job_context",
    "resolve_part",
    "validate_draft",
    "choose_option",
    "request_approval",
    "prepare_confirmation",
    "propose_cancellation",
    "propose_completion",
    "propose_credit_note",
    "get_operation_status",
    "confirm_pickup",
]


def _with_phase(handler):
    """Every model-facing refusal includes the current legal recovery actions."""
    from functools import wraps

    from services.core.db.repo import store
    from services.core.domain.contracts import ToolError
    from services.core.domain.state.gate import allowed_tools

    @wraps(handler)
    def fenced_tool(conn, actor_id, work_order_id, request, fences):
        result = handler(conn, actor_id, work_order_id, request, fences)
        if isinstance(result, ToolError) and result.phase is None:
            wo = store.get_work_order(conn, work_order_id)
            if store.can_access(store.get_user(conn, actor_id), wo):
                draft = store.load_draft(conn, request.ctx.draft_id or "")
                # Status may not inject a draft id; derive it only from this authorised job.
                if draft is None and wo is not None:
                    draft = store.current_draft(conn, wo.id)
                if draft is None or (wo is not None and draft.work_order_id == wo.id):
                    phase = store.phase_of(conn, draft)
                    draft_kind = draft.kind if draft else None
                    return result.model_copy(
                        update={
                            "phase": phase.value,
                            "allowed_tools": allowed_tools(phase, draft_kind),
                        }
                    )
        return result

    return fenced_tool


validate_draft = _with_phase(validate_draft)
choose_option = _with_phase(choose_option)
request_approval = _with_phase(request_approval)
prepare_confirmation = _with_phase(prepare_confirmation)
propose_cancellation = _with_phase(propose_cancellation)
propose_completion = _with_phase(propose_completion)
propose_credit_note = _with_phase(propose_credit_note)
get_operation_status = _with_phase(get_operation_status)
confirm_pickup = _with_phase(confirm_pickup)
