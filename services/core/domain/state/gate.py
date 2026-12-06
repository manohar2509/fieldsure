"""Which tool is legal in which phase. The single table the tool callback consults.

There is no commit tool. A tool missing from this table is rejected, so adding a tool to
contracts.TOOL_NAMES without a gate entry fails the completeness test.
"""

from __future__ import annotations

from services.core.domain.contracts import TOOL_NAMES, ErrorCode, ToolError
from services.core.domain.state.phase import Phase
from services.core.domain.vocab import DraftKind

ALL = frozenset(Phase)
_EDITING = frozenset(
    {
        Phase.IDLE,
        Phase.DRAFTING,
        Phase.AWAITING_APPROVAL,
        Phase.APPROVED,
        Phase.READING_BACK,
        Phase.AWAITING_CONFIRMATION,
    }
)
_CANCEL_EDITING = frozenset(
    {
        Phase.IDLE,
        Phase.DRAFTING,
        Phase.READING_BACK,
        Phase.AWAITING_CONFIRMATION,
        Phase.COMMITTED,
    }
)

GATE: dict[str, frozenset[Phase]] = {
    "get_job_context": ALL,
    "get_operation_status": ALL,
    "resolve_part": _EDITING,
    # A material patch in any editing phase supersedes approvals and open windows.
    "apply_draft_patch": _EDITING,
    "validate_draft": frozenset({Phase.DRAFTING}),
    "choose_option": frozenset({Phase.DRAFTING}),
    "request_approval": frozenset({Phase.DRAFTING, Phase.AWAITING_APPROVAL}),
    # Approval is optional when no rule needs a manager, so DRAFTING is allowed.
    "prepare_confirmation": frozenset(
        {Phase.DRAFTING, Phase.APPROVED, Phase.READING_BACK, Phase.AWAITING_CONFIRMATION}
    ),
    # Each of these starts a new draft of its own kind, on a finished or empty work order.
    "propose_cancellation": frozenset({Phase.IDLE, Phase.COMMITTED}),
    "propose_completion": frozenset({Phase.IDLE, Phase.COMMITTED}),
    "propose_credit_note": frozenset({Phase.IDLE, Phase.COMMITTED}),
    # Collecting depot parts needs no draft: only a finished authorisation or an empty job.
    "confirm_pickup": frozenset({Phase.IDLE, Phase.COMMITTED}),
}

_CANCEL_GATE: dict[str, frozenset[Phase]] = {
    "get_job_context": ALL,
    "get_operation_status": ALL,
    "resolve_part": _CANCEL_EDITING,
    "propose_cancellation": _CANCEL_EDITING,
    "confirm_pickup": frozenset({Phase.COMMITTED}),
    "validate_draft": frozenset({Phase.DRAFTING}),
    "prepare_confirmation": frozenset(
        {Phase.DRAFTING, Phase.READING_BACK, Phase.AWAITING_CONFIRMATION}
    ),
}

_COMPLETE_GATE: dict[str, frozenset[Phase]] = {
    "get_job_context": ALL,
    "get_operation_status": ALL,
    "resolve_part": _EDITING | {Phase.COMMITTED},
    "propose_completion": _EDITING | {Phase.COMMITTED},
    "propose_credit_note": frozenset({Phase.COMMITTED}),
    "validate_draft": frozenset({Phase.DRAFTING}),
    "request_approval": frozenset({Phase.DRAFTING, Phase.AWAITING_APPROVAL}),
    "prepare_confirmation": frozenset(
        {Phase.DRAFTING, Phase.APPROVED, Phase.READING_BACK, Phase.AWAITING_CONFIRMATION}
    ),
}

_CREDIT_NOTE_GATE: dict[str, frozenset[Phase]] = {
    "get_job_context": ALL,
    "get_operation_status": ALL,
    "propose_credit_note": _EDITING | {Phase.COMMITTED},
    "validate_draft": frozenset({Phase.DRAFTING}),
    "request_approval": frozenset({Phase.DRAFTING, Phase.AWAITING_APPROVAL}),
    "prepare_confirmation": frozenset(
        {Phase.APPROVED, Phase.READING_BACK, Phase.AWAITING_CONFIRMATION}
    ),
}


def _phases_for(tool: str, draft_kind: str | None = None) -> frozenset[Phase]:
    if draft_kind == DraftKind.CANCEL:
        return _CANCEL_GATE.get(tool, frozenset())
    if draft_kind == DraftKind.COMPLETE:
        return _COMPLETE_GATE.get(tool, frozenset())
    if draft_kind == DraftKind.CREDIT_NOTE:
        return _CREDIT_NOTE_GATE.get(tool, frozenset())
    return GATE.get(tool, frozenset())


def allowed_tools(phase: Phase, draft_kind: str | None = None) -> list[str]:
    return [t for t in TOOL_NAMES if phase in _phases_for(t, draft_kind)]


def check_gate(
    tool: str,
    phase: Phase,
    current_version: int | None = None,
    draft_kind: str | None = None,
) -> ToolError | None:
    """Return None when the tool may run now, else a rejection the model can read."""
    if phase in _phases_for(tool, draft_kind):
        return None
    return ToolError(
        code=ErrorCode.ILLEGAL_STATE,
        message=f"{tool} is not allowed while the draft is {phase.value}",
        phase=phase.value,
        allowed_tools=allowed_tools(phase, draft_kind),
        current_version=current_version,
    )
