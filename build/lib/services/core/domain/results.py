"""Result models for tools whose output is not defined in contracts.py.

Rejections are `ToolError` from contracts.py. Everything here is plain data: no database, no ADK.
"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from services.core.domain.contracts import DraftLine, Finding, Model, Paise, Qty


class PartInfo(Model):
    part_id: str
    name: str
    unit: Literal["g", "pc"]
    min_qty: Qty
    max_qty: Qty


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


class CoverageLine(Model):
    part_id: str
    covered: bool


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


class JobSummary(Model):
    work_order_id: str
    status: str
    client_id: str
    client_name: str
    serial_no: str
    assigned_to: str
    draft_id: str | None
    draft_version: int | None
    phase: str


class ApprovalView(Model):
    version: int
    canonical_hash: str
    decision: str
    superseded: bool
    manager_id: str
    decided_at: str


class DraftView(Model):
    ok: Literal[True] = True
    draft_id: str
    work_order_id: str
    kind: str
    status: str
    phase: str
    version: int
    canonical_hash: str
    lines: list[DraftLine]
    notes: str
    total_paise: Paise  # customer charge, the sum of the line amounts
    findings: list[Finding] = Field(default_factory=list)  # rule results arrive with M2
    approvals: list[ApprovalView]
    allowed_tools: list[str]
