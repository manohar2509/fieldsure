"""Frozen contracts (M0): money, hashing, draft and tool models.

Money is integer paise. Quantities are integer base units (grams or pieces).
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Paise = int
Qty = int


class ErrorCode(str, Enum):
    FORBIDDEN = "FORBIDDEN"
    STALE_VERSION = "STALE_VERSION"
    STALE_TURN = "STALE_TURN"
    STALE_SESSION = "STALE_SESSION"
    NOT_ASSIGNED = "NOT_ASSIGNED"
    UNKNOWN_PART = "UNKNOWN_PART"
    QTY_OUT_OF_RANGE = "QTY_OUT_OF_RANGE"
    NOT_COVERED = "NOT_COVERED"
    REPEAT_REPAIR = "REPEAT_REPAIR"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    STOCK_UNAVAILABLE = "STOCK_UNAVAILABLE"  # fresh ERP stock and the mirror are unavailable
    TECH_CAP_EXCEEDED = "TECH_CAP_EXCEEDED"
    CLIENT_CAP_EXCEEDED = "CLIENT_CAP_EXCEEDED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_MISMATCH = "APPROVAL_MISMATCH"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    DUPLICATE_OPERATION = "DUPLICATE_OPERATION"
    # Added 3 Dec 2026 (change request 3). Each comes from the spec or the gate.
    ILLEGAL_STATE = "ILLEGAL_STATE"  # tool not allowed in the current phase
    DUPLICATE_LINE = "DUPLICATE_LINE"  # add for a part and source already on the draft (CR39)
    UNKNOWN_LINE = "UNKNOWN_LINE"  # remove or change a part not on the draft
    UNKNOWN_WAREHOUSE = "UNKNOWN_WAREHOUSE"  # stock source does not exist
    CLARIFY = "CLARIFY"  # raw phrase and quantity disagree (spec 7)
    STOCK_CONFLICT = "STOCK_CONFLICT"  # lost the last-unit race (spec 9.4, T09)
    OPERATION_CONFLICT = "OPERATION_CONFLICT"  # same operation id, different payload (T20)
    OVER_RELEASE = "OVER_RELEASE"  # cancellation would release more than reserved (T21)


class RuleId(str, Enum):
    R01 = "R01"  # assignment
    R02 = "R02"  # part resolution
    R03 = "R03"  # quantity bounds
    R04 = "R04"  # contract coverage
    R05 = "R05"  # coverage missing or conflicting: escalate, never assume
    R06 = "R06"  # repeat repair: same asset and part inside the review window
    R07 = "R07"  # stock availability (on hand minus reserved) and source options
    R08 = "R08"  # technician cap, cumulative per visit
    R09 = "R09"  # client pre-approval cap, cumulative per visit
    R10 = "R10"  # approval and confirmation match
    R11 = "R11"  # idempotency
    R12 = "R12"  # procurement cost above the owner-set limit: manager approval (CR37)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


RULES_VERSION = "v1"  # bump when rule logic changes, so old approvals stop matching


class DraftLine(Model):
    part_id: str
    qty: Qty = Field(gt=0)
    warehouse_id: str | None = None  # source chosen by the technician (None for labour lines)
    line_kind: Literal["part", "labour"] = "part"
    # The fields below are set by the server when the draft is priced (change request 5).
    # Whatever the model sends for them is overwritten, so the model never decides money.
    billable: bool = True
    coverage: Literal["covered", "excluded", "unknown"] = "unknown"
    rate_paise: Paise = Field(default=0, ge=0)
    amount_paise: Paise = Field(default=0, ge=0)  # customer charge for this line


class CancellationSelection(Model):
    original_line_no: int = Field(gt=0, strict=True)
    reservation_id: str = Field(min_length=1)
    qty: int = Field(gt=0, strict=True)


class CancellationMetadata(Model):
    original_operation_id: str = Field(min_length=1)
    expected_work_order_version: int = Field(gt=0, strict=True)
    reason: Literal["CUSTOMER_DECLINED"] = "CUSTOMER_DECLINED"
    selections: list[CancellationSelection] = Field(min_length=1)
    remaining_total_paise: int = Field(ge=0, strict=True)


class DraftBody(Model):
    work_order_id: str
    kind: Literal["authorise", "complete", "cancel", "credit_note"] = "authorise"
    lines: list[DraftLine] = Field(default_factory=list)
    contract_id: str | None = None  # the contract that priced the lines, if one applied
    rules_version: str = RULES_VERSION
    notes: str = ""  # non-material: excluded from the canonical hash
    cancellation: CancellationMetadata | None = None

    @model_validator(mode="after")
    def cancellation_scope(self):
        if (self.kind == "cancel") != (self.cancellation is not None):
            raise ValueError("Cancellation metadata is required only for cancel drafts")
        return self


def canonical_hash(body: DraftBody) -> str:
    """SHA-256 of the canonical JSON of the material fields.

    Material means anything an approval or a confirmation must be bound to: the parts, the
    quantities, the stock source, who pays, the rate and amount of every line, the contract
    and the rules version. A changed rate or contract therefore changes the hash.
    """
    material: dict[str, object] = {
        "work_order_id": body.work_order_id,
        "kind": body.kind,
        "contract_id": body.contract_id,
        "rules_version": body.rules_version,
        "lines": sorted(
            (
                {
                    "part_id": ln.part_id,
                    "qty": ln.qty,
                    "warehouse_id": ln.warehouse_id,
                    "billable": ln.billable,
                    "coverage": ln.coverage,
                    "rate_paise": ln.rate_paise,
                    "amount_paise": ln.amount_paise,
                    **({"line_kind": ln.line_kind} if ln.line_kind != "part" else {}),
                }
                for ln in body.lines
            ),
            key=lambda d: (d["part_id"], d["warehouse_id"] or "", d["qty"], d["billable"]),
        ),
    }
    if body.cancellation is not None:
        metadata = body.cancellation.model_dump()
        metadata["selections"] = sorted(
            metadata["selections"], key=lambda line: line["original_line_no"]
        )
        material["cancellation"] = metadata
    text = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# ---- tool inputs and outputs (every call carries expected_version) ----------


class ToolContext(Model):
    session_id: str
    turn_id: int
    draft_id: str | None = None
    expected_version: int | None = None


class Finding(Model):
    rule: RuleId
    severity: Literal["info", "warn", "block"]
    code: ErrorCode | None = None
    message: str
    options: list[str] = Field(default_factory=list)


class ToolError(Model):
    ok: Literal[False] = False
    code: ErrorCode
    message: str
    current_version: int | None = None
    phase: str | None = None  # set by the gate: the draft phase that refused the call
    allowed_tools: list[str] = Field(default_factory=list)  # what is legal in that phase


class GetJobContext(Model):
    ctx: ToolContext
    work_order_id: str


class ResolvePart(Model):
    ctx: ToolContext
    spoken_name: str


class ApplyDraftPatch(Model):
    ctx: ToolContext
    add: list[DraftLine] = Field(default_factory=list)
    remove_part_ids: list[str] = Field(default_factory=list)
    set_qty: dict[str, Qty] = Field(default_factory=dict)
    notes: str | None = None


class ValidateDraft(Model):
    ctx: ToolContext


class ValidateResult(Model):
    ok: bool
    version: int
    canonical_hash: str
    findings: list[Finding]
    total_paise: Paise
    needs_manager: bool


class ChooseOption(Model):
    ctx: ToolContext
    part_id: str
    warehouse_id: str


class RequestApproval(Model):
    ctx: ToolContext


class PrepareConfirmation(Model):
    ctx: ToolContext


class ConfirmationPrompt(Model):
    ok: Literal[True] = True
    version: int
    canonical_hash: str
    readback_text: str  # written by the server, spoken verbatim


class GetOperationStatus(Model):
    ctx: ToolContext
    operation_id: str


class ProposeCancellation(Model):
    ctx: ToolContext
    part_ids: list[str] = Field(min_length=1)
    original_operation_id: str = Field(min_length=1)
    expected_work_order_version: int = Field(gt=0, strict=True)
    quantities: dict[str, Annotated[int, Field(gt=0, strict=True)]] | None = None
    reason: Literal["CUSTOMER_DECLINED"] = "CUSTOMER_DECLINED"


class ConfirmPickup(Model):
    """The technician says the depot parts are in the van. No quantity: the server owns it."""

    ctx: ToolContext
    expected_work_order_version: int = Field(gt=0, strict=True)


class ProposeCompletion(Model):
    ctx: ToolContext
    actual_lines: list[DraftLine]


class ProposeCreditNote(Model):
    ctx: ToolContext
    reason: str
    amount_paise: Paise | None = None


class Receipt(Model):
    operation_id: str
    kind: str
    version: int
    total_paise: Paise
    lines: list[DraftLine]
    erp_status: Literal["PENDING", "SYNCED", "FAILED"] = "PENDING"
    original_operation_id: str | None = None
    released_paise: Paise | None = None
    remaining_total_paise: Paise | None = None


TOOL_NAMES = (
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
)
