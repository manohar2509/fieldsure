"""Frozen contracts (M0): money, hashing, draft and tool models.

Money is integer paise. Quantities are integer base units (grams or pieces).
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Paise = int
Qty = int


class ErrorCode(str, Enum):
    STALE_VERSION = "STALE_VERSION"
    STALE_TURN = "STALE_TURN"
    STALE_SESSION = "STALE_SESSION"
    NOT_ASSIGNED = "NOT_ASSIGNED"
    UNKNOWN_PART = "UNKNOWN_PART"
    QTY_OUT_OF_RANGE = "QTY_OUT_OF_RANGE"
    NOT_COVERED = "NOT_COVERED"
    REPEAT_REPAIR = "REPEAT_REPAIR"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    TECH_CAP_EXCEEDED = "TECH_CAP_EXCEEDED"
    CLIENT_CAP_EXCEEDED = "CLIENT_CAP_EXCEEDED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_MISMATCH = "APPROVAL_MISMATCH"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    DUPLICATE_OPERATION = "DUPLICATE_OPERATION"


class RuleId(str, Enum):
    R01 = "R01"  # assignment
    R02 = "R02"  # part resolution
    R03 = "R03"  # quantity bounds
    R04 = "R04"  # contract coverage
    R05 = "R05"  # repeat repair within 90 days
    R06 = "R06"  # stock availability
    R07 = "R07"  # stock sources
    R08 = "R08"  # technician cap, cumulative per visit
    R09 = "R09"  # client pre-approval cap
    R10 = "R10"  # approval and confirmation match
    R11 = "R11"  # idempotency


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


class DraftLine(Model):
    part_id: str
    qty: Qty = Field(gt=0)
    warehouse_id: str | None = None  # source chosen by the technician
    billable: bool = True


class DraftBody(Model):
    work_order_id: str
    kind: Literal["authorise", "complete", "cancel", "credit_note"] = "authorise"
    lines: list[DraftLine] = Field(default_factory=list)
    notes: str = ""  # non-material: excluded from the canonical hash


def canonical_hash(body: DraftBody) -> str:
    """SHA-256 of the canonical JSON of the material fields."""
    material = {
        "work_order_id": body.work_order_id,
        "kind": body.kind,
        "lines": sorted(
            (
                {
                    "part_id": ln.part_id,
                    "qty": ln.qty,
                    "warehouse_id": ln.warehouse_id,
                    "billable": ln.billable,
                }
                for ln in body.lines
            ),
            key=lambda d: (d["part_id"], d["warehouse_id"] or "", d["qty"], d["billable"]),
        ),
    }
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
    part_ids: list[str]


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
)
