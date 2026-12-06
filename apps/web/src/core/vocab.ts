// The Core vocabulary, spelled as in services/core. vocab.test.ts reads the Python files and
// fails if any list here drifts from them.

export const EVENT_NAMES = [
  "draft.patched",
  "voice.interrupted",
  "rules.evaluated",
  "approval.requested",
  "approval.decided",
  "approval.superseded",
  "confirmation.window",
  "confirmation.accepted",
  "commit.done",
  "commit.rejected",
  "cancellation.fyi",
  "erp.sync",
  "report.ready",
  "latency.sample",
  "cost.sample",
  "work_order.assigned",
  "agent.action",
  "procurement.updated",
] as const;
export type EventName = (typeof EVENT_NAMES)[number];

// `resync` is sent by the stream itself when this client fell behind. It is not a domain event.
export const RESYNC = "resync";

export const PHASES = [
  "IDLE",
  "DRAFTING",
  "AWAITING_APPROVAL",
  "APPROVED",
  "READING_BACK",
  "AWAITING_CONFIRMATION",
  "COMMITTED",
  "CLOSED",
] as const;
export type Phase = (typeof PHASES)[number];

export const TOOL_NAMES = [
  "get_job_context",
  "resolve_part",
  "apply_draft_patch",
  "validate_draft",
  "choose_option",
  "request_approval",
  "prepare_confirmation",
  "get_operation_status",
  "propose_cancellation",
  "propose_completion",
  "propose_credit_note",
  "confirm_pickup",
] as const;
export type ToolName = (typeof TOOL_NAMES)[number];

export const ERROR_CODES = [
  "FORBIDDEN",
  "STALE_VERSION",
  "STALE_TURN",
  "STALE_SESSION",
  "NOT_ASSIGNED",
  "UNKNOWN_PART",
  "QTY_OUT_OF_RANGE",
  "NOT_COVERED",
  "REPEAT_REPAIR",
  "INSUFFICIENT_STOCK",
  "STOCK_UNAVAILABLE",
  "TECH_CAP_EXCEEDED",
  "CLIENT_CAP_EXCEEDED",
  "APPROVAL_REQUIRED",
  "APPROVAL_MISMATCH",
  "CONFIRMATION_REQUIRED",
  "CONFIRMATION_EXPIRED",
  "DUPLICATE_OPERATION",
  "ILLEGAL_STATE",
  "DUPLICATE_LINE",
  "UNKNOWN_LINE",
  "UNKNOWN_WAREHOUSE",
  "CLARIFY",
  "STOCK_CONFLICT",
  "OPERATION_CONFLICT",
  "OVER_RELEASE",
] as const;
export type ErrorCode = (typeof ERROR_CODES)[number];

export function isPhase(value: string | null | undefined): value is Phase {
  return (PHASES as readonly string[]).includes(value ?? "");
}
