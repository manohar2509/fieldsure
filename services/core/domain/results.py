"""Result models for tools whose output is not defined in the frozen contracts.py.

These are additive. `DomainRejection` carries codes that the frozen ErrorCode enum does not
have yet (see docs/change-requests.md). Everything here is plain data: no database, no ADK.
"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from services.core.domain.contracts import DraftLine, Model, Paise, Qty


class DomainRejection(Model):
    """A call that is not legal right now. The model reads it and recovers."""

    ok: Literal[False] = False
    code: Literal["ILLEGAL_STATE", "DUPLICATE_LINE", "UNKNOWN_LINE", "UNKNOWN_WAREHOUSE"]
    message: str
    phase: str | None = None
    allowed_tools: list[str] = Field(default_factory=list)
    current_version: int | None = None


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
