"""Draft phase, derived from stored rows.

The frozen schema keeps a coarse `drafts.status`. The finer phase the model and the gate need
(approved, reading back, waiting for confirmation) is computed from the draft, its approvals
and its confirmation. Nothing here touches the database.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from services.core.domain.vocab import CLOSED_STATUSES, DraftStatus


class Phase(str, Enum):
    IDLE = "IDLE"  # no draft for this work order
    DRAFTING = "DRAFTING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    READING_BACK = "READING_BACK"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    COMMITTED = "COMMITTED"
    CLOSED = "CLOSED"  # cancelled or superseded draft


@dataclass(frozen=True)
class DraftState:
    status: str
    version: int
    canonical_hash: str


@dataclass(frozen=True)
class ApprovalState:
    version: int
    canonical_hash: str
    decision: str
    superseded: bool


@dataclass(frozen=True)
class ConfirmationState:
    version: int
    canonical_hash: str
    armed_at: datetime | None
    accepted_at: datetime | None
    closed: bool


def has_valid_approval(draft: DraftState, approvals: Sequence[ApprovalState]) -> bool:
    """An approval counts only for the exact current version and hash, and only once."""
    return any(
        a.decision == "approved"
        and not a.superseded
        and a.version == draft.version
        and a.canonical_hash == draft.canonical_hash
        for a in approvals
    )


def has_current_rejection(draft: DraftState, approvals: Sequence[ApprovalState]) -> bool:
    """A manager said no to this exact version and hash. The request is answered, not pending."""
    return any(
        a.decision == "rejected"
        and not a.superseded
        and a.version == draft.version
        and a.canonical_hash == draft.canonical_hash
        for a in approvals
    )


def active_confirmation(
    draft: DraftState, confirmations: Sequence[ConfirmationState]
) -> ConfirmationState | None:
    for c in confirmations:
        if (
            not c.closed
            and c.accepted_at is None
            and c.version == draft.version
            and c.canonical_hash == draft.canonical_hash
        ):
            return c
    return None


def derive_phase(
    draft: DraftState | None,
    approvals: Sequence[ApprovalState] = (),
    confirmations: Sequence[ConfirmationState] = (),
) -> Phase:
    if draft is None:
        return Phase.IDLE
    if draft.status == DraftStatus.COMMITTED:
        return Phase.COMMITTED
    if draft.status in CLOSED_STATUSES:
        return Phase.CLOSED
    window = active_confirmation(draft, confirmations)
    if window is not None:
        return Phase.READING_BACK if window.armed_at is None else Phase.AWAITING_CONFIRMATION
    if has_valid_approval(draft, approvals):
        return Phase.APPROVED
    if draft.status == DraftStatus.AWAITING_APPROVAL and not has_current_rejection(
        draft, approvals
    ):
        return Phase.AWAITING_APPROVAL
    return Phase.DRAFTING
