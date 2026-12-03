"""Reads used by the tools. Plain SQL over a SQLAlchemy connection.

Lock order for writers is work order, then draft (spec 9.3). `lock_work_order` and
`load_draft` take those locks; call them in that order.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from services.core.domain.contracts import DraftBody
from services.core.domain.phase import (
    ApprovalState,
    ConfirmationState,
    DraftState,
    Phase,
    derive_phase,
)


@dataclass(frozen=True)
class User:
    id: str
    role: str


@dataclass(frozen=True)
class WorkOrder:
    id: str
    status: str
    client_id: str
    serial_no: str
    assigned_to: str
    tech_cap_paise: int


@dataclass(frozen=True)
class DraftRow:
    id: str
    work_order_id: str
    kind: str
    state: DraftState
    body: DraftBody


def can_access(user: User | None, wo: WorkOrder | None) -> bool:
    """R01. A technician must be assigned to the job. Managers and ops may read any job."""
    if user is None or wo is None:
        return False
    return user.role in ("manager", "ops") or wo.assigned_to == user.id


def get_user(conn: Connection, user_id: str) -> User | None:
    row = conn.execute(text("SELECT id, role FROM users WHERE id = :i"), {"i": user_id}).first()
    return User(*row) if row else None


def lock_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(
        text("SELECT id, status, client_id, serial_no, assigned_to, tech_cap_paise"
             " FROM work_orders WHERE id = :w FOR UPDATE"),
        {"w": work_order_id},
    ).first()
    return WorkOrder(*row) if row else None


def get_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(
        text("SELECT id, status, client_id, serial_no, assigned_to, tech_cap_paise"
             " FROM work_orders WHERE id = :w"),
        {"w": work_order_id},
    ).first()
    return WorkOrder(*row) if row else None


def _draft_from(row) -> DraftRow:
    return DraftRow(
        id=str(row.id), work_order_id=row.work_order_id, kind=row.kind,
        state=DraftState(row.status, row.version, row.canonical_hash),
        body=DraftBody.model_validate(row.body),
    )


_DRAFT_COLS = "id, work_order_id, kind, version, status, canonical_hash, body"


def current_draft(conn: Connection, work_order_id: str, lock: bool = False) -> DraftRow | None:
    """The newest draft that is not cancelled or superseded."""
    row = conn.execute(
        text(f"SELECT {_DRAFT_COLS} FROM drafts WHERE work_order_id = :w"
             " AND status NOT IN ('cancelled', 'superseded')"
             " ORDER BY created_at DESC, id DESC LIMIT 1" + (" FOR UPDATE" if lock else "")),
        {"w": work_order_id},
    ).first()
    return _draft_from(row) if row else None


def load_draft(conn: Connection, draft_id: str, lock: bool = False) -> DraftRow | None:
    row = conn.execute(
        text(f"SELECT {_DRAFT_COLS} FROM drafts WHERE id = CAST(:d AS uuid)"
             + (" FOR UPDATE" if lock else "")),
        {"d": draft_id},
    ).first()
    return _draft_from(row) if row else None


def phase_of(conn: Connection, draft: DraftRow | None) -> Phase:
    if draft is None:
        return Phase.IDLE
    approvals = [
        ApprovalState(r.version, r.canonical_hash, r.decision, r.superseded)
        for r in conn.execute(
            text("SELECT version, canonical_hash, decision, superseded FROM approvals"
                 " WHERE draft_id = CAST(:d AS uuid)"), {"d": draft.id})
    ]
    confirmations = [
        ConfirmationState(r.version, r.canonical_hash, r.armed_at, r.accepted_at, r.closed)
        for r in conn.execute(
            text("SELECT version, canonical_hash, armed_at, accepted_at, closed FROM confirmations"
                 " WHERE draft_id = CAST(:d AS uuid)"), {"d": draft.id})
    ]
    return derive_phase(draft.state, approvals, confirmations)
