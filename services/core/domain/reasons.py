"""Plain words for a server refusal, for the action timeline. English only; the screens carry
their own wording for the technician. The words come from the code, never from model text."""
from __future__ import annotations

from services.core.domain.contracts import ErrorCode

_REASONS: dict[ErrorCode, str] = {
    ErrorCode.FORBIDDEN: "this person is not allowed to do that",
    ErrorCode.STALE_VERSION: "the order had changed since the agent last looked",
    ErrorCode.STALE_TURN: "the technician spoke again, so the earlier request was dropped",
    ErrorCode.STALE_SESSION: "a newer voice session took over",
    ErrorCode.NOT_ASSIGNED: "the job is not assigned to this person",
    ErrorCode.UNKNOWN_PART: "no such part",
    ErrorCode.QTY_OUT_OF_RANGE: "the quantity is outside the allowed range",
    ErrorCode.NOT_COVERED: "the contract does not cover this",
    ErrorCode.REPEAT_REPAIR: "the same part was replaced recently on this machine",
    ErrorCode.INSUFFICIENT_STOCK: "there is not enough stock",
    ErrorCode.STOCK_UNAVAILABLE: "live stock could not be checked",
    ErrorCode.TECH_CAP_EXCEEDED: "the charge is above the technician's limit",
    ErrorCode.CLIENT_CAP_EXCEEDED: "the charge is above the client's pre-approved limit",
    ErrorCode.APPROVAL_REQUIRED: "a manager has to approve first",
    ErrorCode.APPROVAL_MISMATCH: "the approval was for a different version of the order",
    ErrorCode.CONFIRMATION_REQUIRED: "the technician has not confirmed yet",
    ErrorCode.CONFIRMATION_EXPIRED: "the confirmation window ran out",
    ErrorCode.DUPLICATE_OPERATION: "this was already done, nothing was repeated",
    ErrorCode.ILLEGAL_STATE: "that step is not allowed at this point",
    ErrorCode.DUPLICATE_LINE: "that part is already on the order",
    ErrorCode.UNKNOWN_LINE: "that part is not on the order",
    ErrorCode.UNKNOWN_WAREHOUSE: "no such stock source",
    ErrorCode.CLARIFY: "the agent was not sure what was said, so it asked again",
    ErrorCode.STOCK_CONFLICT: "someone else took the last unit first",
    ErrorCode.OPERATION_CONFLICT: "the same request id was used for a different request",
    ErrorCode.OVER_RELEASE: "that would release more than was reserved",
}


def plain_reason(code: ErrorCode | str) -> str:
    try:
        return _REASONS[ErrorCode(code)]
    except (KeyError, ValueError):
        return "the server refused it"
