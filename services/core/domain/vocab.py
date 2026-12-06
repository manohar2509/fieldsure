"""Fixed vocabularies shared by the code, so a status or role is never a loose string.

The values match the CHECK constraints in schema.sql. These are `StrEnum`, so they compare equal
to the plain strings that come out of the database.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    TECHNICIAN = "technician"
    MANAGER = "manager"
    OPS = "ops"


# Roles that may read any job. A technician reads only the jobs assigned to them.
READ_ALL_ROLES = frozenset({Role.MANAGER, Role.OPS})


class DraftStatus(StrEnum):
    OPEN = "open"
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMMITTED = "committed"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"


# Drafts in these statuses are finished. The newest other draft is the "current" one.
CLOSED_STATUSES = (DraftStatus.CANCELLED, DraftStatus.SUPERSEDED)


class DraftKind(StrEnum):
    AUTHORISE = "authorise"
    COMPLETE = "complete"
    CANCEL = "cancel"
    CREDIT_NOTE = "credit_note"


class WarehouseKind(StrEnum):
    VAN = "van"
    DEPOT = "depot"
    PROCUREMENT = "procurement"


class OutboxKind(StrEnum):
    """Outbox kinds that are not a draft kind. The others reuse DraftKind values."""

    PICKUP = "pickup"
    PROCUREMENT = "procurement"
    INVOICE_SUBMIT = "invoice_submit"


class InvoiceMode(StrEnum):
    """What completion does with the Sales Invoice (CR41). `finance_review` is the default."""

    AUTO = "auto"
    FINANCE_REVIEW = "finance_review"


class InvoiceState(StrEnum):
    """Read-only invoice state shown on the job. `not_invoiced` is the absence of a row."""

    NOT_INVOICED = "not_invoiced"
    DRAFT_PENDING_REVIEW = "draft_pending_review"
    INVOICED = "invoiced"
    PAID = "paid"
    OVERDUE = "overdue"


class Fulfilment(StrEnum):
    """Where a procurement line is. The server owns it; states only move forward (CR37)."""

    REQUESTED = "requested"
    ORDERED = "ordered"
    RECEIVED = "received"


class ReceivedVia(StrEnum):
    ERP = "erp"
    OPS = "ops"


class OutboxStatus(StrEnum):
    PENDING = "PENDING"
    SYNCED = "SYNCED"
    FAILED = "FAILED"
    SUPERSEDED = "SUPERSEDED"


class WorkOrderStatus(StrEnum):
    OPEN = "open"
    AUTHORISED = "authorised"
    COMPLETION_REVIEW = "completion_review"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class UserStatus(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    DISABLED = "disabled"


class AuthProvider(StrEnum):
    GOOGLE = "google"
    DEMO = "demo"


class OrgStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class InviteEmailStatus(StrEnum):
    DISABLED = "disabled"
    ACCEPTED = "accepted"
    FAILED = "failed"
    UNKNOWN = "unknown"
