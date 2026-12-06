"""Frozen event names (M0). Sent over SSE at GET /v1/events."""

from enum import Enum


class Event(str, Enum):
    DRAFT_PATCHED = "draft.patched"
    VOICE_INTERRUPTED = "voice.interrupted"
    RULES_EVALUATED = "rules.evaluated"
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_DECIDED = "approval.decided"
    APPROVAL_SUPERSEDED = "approval.superseded"
    CONFIRMATION_WINDOW = "confirmation.window"
    CONFIRMATION_ACCEPTED = "confirmation.accepted"
    COMMIT_DONE = "commit.done"
    COMMIT_REJECTED = "commit.rejected"
    CANCELLATION_FYI = "cancellation.fyi"
    ERP_SYNC = "erp.sync"
    REPORT_READY = "report.ready"
    LATENCY_SAMPLE = "latency.sample"
    COST_SAMPLE = "cost.sample"
    WORK_ORDER_ASSIGNED = "work_order.assigned"
    AGENT_ACTION = "agent.action"
    PROCUREMENT_UPDATED = "procurement.updated"
