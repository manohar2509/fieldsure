"""Result models for tools whose output is not defined in contracts.py.

Rejections are `ToolError` from contracts.py. Everything here is plain data: no database, no ADK.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from services.core.domain.contracts import (
    CancellationMetadata,
    ConfirmationPrompt,
    DraftLine,
    Finding,
    Model,
    Paise,
    Qty,
    Receipt,
    ValidateResult,
)


class PartInfo(Model):
    part_id: str
    name: str
    unit: Literal["g", "pc", "hr", "visit"]
    min_qty: Qty
    max_qty: Qty


class RateCardItem(Model):
    """Server-owned labour/service rate card entry (CR42)."""

    service_id: str
    name: str
    unit: Literal["hr", "visit"]
    service_type: str
    rate_paise: Paise
    cost_paise: Paise = 0
    min_qty: Qty = 1
    max_qty: Qty = 24
    active: bool = True


class ResolveResult(Model):
    ok: Literal[True] = True
    status: Literal["resolved", "ambiguous", "unknown"]
    candidates: list[PartInfo] = Field(default_factory=list)
    message: str = ""


class StockLine(Model):
    warehouse_id: str
    warehouse_kind: Literal["van", "depot", "procurement"]
    part_id: str
    available: Qty  # on_hand minus reserved
    name: str
    unit: Literal["g", "pc"]


class CoverageLine(Model):
    part_id: str
    covered: bool


class ReservationView(Model):
    reservation_id: str
    original_operation_id: str
    original_line_no: int
    part_id: str
    name: str
    unit: Literal["g", "pc"]
    warehouse_id: str
    qty: int
    remaining_qty: int
    issued_qty: int
    dispatched_qty: int
    reserve: bool
    rate_paise: int
    billable: bool
    # Procurement lines only (CR37): requested, ordered or received, and the spoken range in days.
    fulfilment: str | None = None
    eta_days_min: int | None = None
    eta_days_max: int | None = None
    received_via: str | None = None


class JobContext(Model):
    ok: Literal[True] = True
    work_order_id: str
    status: str
    client_id: str
    client_name: str
    serial_no: str
    contract_id: str | None
    coverage: list[CoverageLine]
    tech_cap_paise: Paise
    client_preapproval_cap_paise: Paise
    stock: list[StockLine]
    draft_id: str | None
    draft_version: int | None
    phase: str
    allowed_tools: list[str]

    work_order_version: int = 1
    source_operation_id: str | None = None
    reservation_lines: list[ReservationView] = Field(default_factory=list)
    estimate_paise: int = 0
    waiting_for_part: bool = False  # CR37: a procurement part has not arrived
    # Job detail (CR36). Server-written, never the contact name or phone: the agent reads this.
    symptom: str | None = None
    site_name: str | None = None
    site_address: str | None = None
    scheduled_from: str | None = None
    scheduled_to: str | None = None
    sla_due_at: str | None = None
    rate_cards: list[RateCardItem] = Field(default_factory=list)


class InvoiceView(Model):
    """Invoice state of a completed job, read only (CR41). `state` comes from the ERP through the
    worker; nobody here writes it. Money is integer paise. Before the worker has created the
    invoice, `state` is `not_invoiced` and the money fields are empty."""

    state: str
    mode: str | None = None
    subtotal_paise: int | None = None
    tax_rate_bp: int | None = None
    tax_paise: int | None = None
    total_paise: int | None = None
    gstin: str | None = None
    place_of_supply: str | None = None
    checked_at: str | None = None


class InvoiceReview(Model):
    """One row of the Ops review list (CR41)."""

    work_order_id: str
    client_id: str
    client_name: str
    state: str
    mode: str
    subtotal_paise: int
    tax_rate_bp: int
    tax_paise: int
    total_paise: int
    gstin: str | None = None
    place_of_supply: str | None = None
    erp_name: str
    reviewed_by: str | None = None
    created_at: str


class InvoiceSubmitted(Model):
    """Ops finished the review. `replayed` is true when the submit was already queued."""

    ok: Literal[True] = True
    replayed: bool
    work_order_id: str
    state: str


class ClientTax(Model):
    ok: Literal[True] = True
    client_id: str
    gstin: str | None = None
    place_of_supply: str | None = None


class PickupLine(Model):
    part_id: str
    name: str
    qty: int


class PickupResult(Model):
    """Depot parts moved to the van. `replayed` is true when they already were."""

    ok: Literal[True] = True
    replayed: bool
    lines: list[PickupLine]
    work_order_version: int


class ProcurementReceived(Model):
    """Ops marked a procurement line received. `replayed` is true when it already was."""

    ok: Literal[True] = True
    replayed: bool
    work_order_version: int
    part_id: str
    line_no: int


class PatchResult(Model):
    ok: Literal[True] = True
    draft_id: str
    version: int
    canonical_hash: str
    lines: list[DraftLine]
    changed: bool  # False when the patch changed nothing material (version not bumped)
    superseded_approvals: int = 0
    phase: str
    allowed_tools: list[str]
    cancellation: CancellationMetadata | None = None
    remaining_total_paise: int | None = None
    # S1d: what the server decided about sources, in plain words, when a part was split or goes
    # to procurement. Written by the server; the model repeats it, never rewrites it.
    source_note: str | None = None


class JobSummary(Model):
    work_order_id: str
    status: str
    client_id: str
    client_name: str
    serial_no: str
    assigned_to: str | None
    draft_id: str | None
    draft_version: int | None
    phase: str
    # Job detail (CR36). The contact is for the assigned technician and managers, never the agent.
    priority: str = "normal"
    symptom: str | None = None
    site_name: str | None = None
    site_address: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    scheduled_from: str | None = None
    scheduled_to: str | None = None
    sla_due_at: str | None = None
    rate_cards: list[RateCardItem] = Field(default_factory=list)
    waiting_for_part: bool = False  # CR37
    invoice: InvoiceView | None = None  # CR41: only for a completed job


class ApprovalView(Model):
    version: int
    canonical_hash: str
    decision: str
    superseded: bool
    manager_id: str
    decided_at: str
    note: str | None = None  # the manager's words; never shown to Ops (CR29)


class DraftLineView(DraftLine):
    name: str
    unit: Literal["g", "pc", "hr", "visit"]


class DraftView(Model):
    ok: Literal[True] = True
    draft_id: str
    work_order_id: str
    kind: str
    status: str
    phase: str
    version: int
    canonical_hash: str
    lines: list[DraftLineView]
    notes: str
    total_paise: Paise  # customer charge, the sum of the line amounts
    findings: list[Finding] = Field(default_factory=list)  # rule results arrive with M2
    confirmation: ConfirmationView | None = None
    approvals: list[ApprovalView]
    allowed_tools: list[str]

    work_order_version: int = 1
    source_operation_id: str | None = None
    reservation_lines: list[ReservationView] = Field(default_factory=list)
    estimate_paise: int = 0
    cancellation: CancellationMetadata | None = None
    remaining_total_paise: int | None = None


class ValidateReply(ValidateResult):
    phase: str
    allowed_tools: list[str]


class ApprovalReply(Model):
    ok: Literal[True] = True
    version: int
    canonical_hash: str
    reasons: list[Finding]
    already_requested: bool
    phase: str
    allowed_tools: list[str]


class ConfirmationReply(ConfirmationPrompt):
    phase: str
    allowed_tools: list[str]
    tap_only: bool = False  # two read-backs of this version are spent: the Confirm button only
    say_aloud: str | None = None  # set with tap_only: the one line to speak instead


class ConfirmRequest(Model):
    draft_id: str
    version: int
    hash: str | None = None
    nonce: str | None = None
    channel: Literal["voice", "tap", "push_to_talk"] = "tap"
    turn: int | None = None
    session_id: str | None = None


class CommitReply(Model):
    ok: Literal[True] = True
    replayed: bool
    outcome: str = "REPAIR_AUTHORISED"
    receipt: Receipt


class OperationStatus(Model):
    ok: Literal[True] = True
    operation_id: str | None
    draft_id: str | None
    version: int | None
    phase: str
    approval: str
    window: dict | None
    receipt: Receipt | None
    outcome: str | None
    erp_status: str | None
    allowed_tools: list[str]


class ConfirmationView(Model):
    state: str
    readback_text: str
    expires_at: str
    version: int
    canonical_hash: str


class CapsView(Model):
    tech_cap_paise: int
    client_cap_paise: int
    committed_paise: int
    # How far this request goes past each limit, counted the way the rules count it (what is
    # already committed plus this order). Zero when it is within the limit. CR30.
    over_tech_paise: int = 0
    over_client_paise: int = 0


class ApprovalLineView(DraftLineView):
    # The kind of place the line is drawn from, so the screen can say van, depot or ordering. CR30.
    warehouse_kind: Literal["van", "depot", "procurement"] | None = None


class ApprovalDecisionRequest(Model):
    version: int = Field(gt=0, strict=True)
    hash: str = Field(min_length=64, max_length=64)
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=200)


class ApprovalDecisionReply(Model):
    ok: Literal[True] = True
    draft_id: str
    version: int
    canonical_hash: str
    decision: Literal["approved", "rejected"]
    phase: str
    allowed_tools: list[str]


class TapConfirmRequest(Model):
    version: int = Field(gt=0, strict=True)
    hash: str = Field(min_length=64, max_length=64)


class ApprovalItem(Model):
    draft_id: str
    work_order_id: str
    version: int
    canonical_hash: str
    technician_id: str
    client_name: str
    serial_no: str
    requested_at: str
    reasons: list[Finding]
    lines: list[ApprovalLineView]
    total_paise: int
    caps: CapsView
    procurement_cost_paise: int = 0  # CR37: cost to the company of parts to order, information
    symptom: str | None = None  # job detail (CR36): shown on the card, never priced
    site_name: str | None = None


class CancellationFyi(Model):
    operation_id: str
    original_operation_id: str
    work_order_id: str
    client_name: str
    serial_no: str
    reason: Literal["CUSTOMER_DECLINED"]
    released_paise: int
    remaining_total_paise: int
    committed_at: str


class PendingApprovals(Model):
    ok: Literal[True] = True
    items: list[ApprovalItem]
    cancellations: list[CancellationFyi] = Field(default_factory=list)


class ERPView(Model):
    status: Literal["PENDING", "SYNCED", "FAILED"]
    event_id: str
    erp_ref: str | None
    attempts: int
    last_error: str | None
    synced_at: str | None


class ReceiptView(Model):
    ok: Literal[True] = True
    work_order_id: str
    draft_id: str
    outcome: str
    committed_at: str
    receipt: Receipt
    erp: ERPView
    invoice: InvoiceView | None = None  # CR41: completion receipts only


DraftView.model_rebuild()


class ErpDelivery(Model):
    """One outbox row for Ops (change request 33). The payload is never part of it."""
    event_id: str
    work_order_id: str
    seq: int
    kind: str
    status: str
    attempts: int
    last_error: str | None
    created_at: str
    age_seconds: int
    blocked_after: int


class ErpDeliveryRetried(Model):
    ok: Literal[True] = True
    event_id: str
    status: str
