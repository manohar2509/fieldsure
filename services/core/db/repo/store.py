"""All reads and row locks used by the tools: plain SQL over a SQLAlchemy connection.

Writers lock in this order: live session, work order, draft, inventory, confirmation (spec 9.3).
`lock_work_order` and `load_draft(lock=True)` take two of those locks; call them in that order.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from services.core.domain.contracts import DraftBody
from services.core.domain.results import CoverageLine, PartInfo, StockLine
from services.core.domain.rules.patching import Catalog
from services.core.domain.rules.pricing import PricingInputs
from services.core.domain.state.phase import (
    ApprovalState,
    ConfirmationState,
    DraftState,
    Phase,
    derive_phase,
)
from services.core.domain.vocab import CLOSED_STATUSES, READ_ALL_ROLES

_CLOSED = [s.value for s in CLOSED_STATUSES]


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
    return user.role in READ_ALL_ROLES or wo.assigned_to == user.id


# ---- users and work orders ---------------------------------------------------

def get_user(conn: Connection, user_id: str) -> User | None:
    row = conn.execute(text("SELECT id, role FROM users WHERE id = :i"), {"i": user_id}).first()
    return User(*row) if row else None


_WO_COLS = "id, status, client_id, serial_no, assigned_to, tech_cap_paise"


def get_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(text(f"SELECT {_WO_COLS} FROM work_orders WHERE id = :w"),
                       {"w": work_order_id}).first()
    return WorkOrder(*row) if row else None


def lock_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(text(f"SELECT {_WO_COLS} FROM work_orders WHERE id = :w FOR UPDATE"),
                       {"w": work_order_id}).first()
    return WorkOrder(*row) if row else None


# ---- drafts and their phase --------------------------------------------------

_DRAFT_COLS = "id, work_order_id, kind, version, status, canonical_hash, body"


def _draft_from(row) -> DraftRow:
    return DraftRow(
        id=str(row.id), work_order_id=row.work_order_id, kind=row.kind,
        state=DraftState(row.status, row.version, row.canonical_hash),
        body=DraftBody.model_validate(row.body),
    )


def current_draft(conn: Connection, work_order_id: str, lock: bool = False) -> DraftRow | None:
    """The newest draft that is not cancelled or superseded."""
    row = conn.execute(
        text(f"SELECT {_DRAFT_COLS} FROM drafts WHERE work_order_id = :w"
             " AND NOT (status = ANY(:closed)) ORDER BY created_at DESC, id DESC LIMIT 1"
             + (" FOR UPDATE" if lock else "")),
        {"w": work_order_id, "closed": _CLOSED},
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


# ---- catalogue, contract and stock -------------------------------------------

def load_parts(conn: Connection) -> dict[str, PartInfo]:
    return {
        r.id: PartInfo(part_id=r.id, name=r.name, unit=r.unit, min_qty=r.min_qty, max_qty=r.max_qty)
        for r in conn.execute(text("SELECT id, name, unit, min_qty, max_qty FROM parts"))
    }


def load_aliases(conn: Connection) -> list[tuple[str, str]]:
    rows = conn.execute(text("SELECT alias, part_id FROM part_aliases"))
    return [(r.alias, r.part_id) for r in rows]


def fitted_parts(conn: Connection, serial_no: str) -> set[str]:
    return {r[0] for r in conn.execute(
        text("SELECT part_id FROM equipment_parts WHERE serial_no = :s"), {"s": serial_no})}


def load_catalog(conn: Connection, serial_no: str) -> Catalog:
    return Catalog(
        limits={p.part_id: (p.min_qty, p.max_qty) for p in load_parts(conn).values()},
        warehouses=frozenset(r[0] for r in conn.execute(text("SELECT id FROM warehouses"))),
        fitted=frozenset(fitted_parts(conn, serial_no)),
    )


def contract_of(conn: Connection, serial_no: str) -> str | None:
    return conn.execute(text("SELECT contract_id FROM equipment WHERE serial_no = :s"),
                        {"s": serial_no}).scalar_one()


def load_pricing_inputs(conn: Connection, serial_no: str) -> PricingInputs:
    """The contract counts only while it is valid today. An expired one covers nothing."""
    contract_id = conn.execute(
        text("SELECT e.contract_id FROM equipment e JOIN contracts c ON c.id = e.contract_id"
             " WHERE e.serial_no = :s AND c.valid_from <= current_date"
             " AND current_date <= c.valid_to"), {"s": serial_no}).scalar()
    covered = {} if contract_id is None else {r.part_id: r.covered for r in conn.execute(
        text("SELECT part_id, covered FROM contract_coverage WHERE contract_id = :c"),
        {"c": contract_id})}
    rates = {r.id: r.unit_price_paise for r in conn.execute(
        text("SELECT id, unit_price_paise FROM parts"))}
    return PricingInputs(contract_id=contract_id, covered=covered, rates=rates)


def client_summary(conn: Connection, client_id: str) -> tuple[str, int]:
    """Client name and pre-approval cap in paise."""
    row = conn.execute(text("SELECT name, preapproval_cap_paise FROM clients WHERE id = :c"),
                       {"c": client_id}).one()
    return row.name, row.preapproval_cap_paise


def coverage_lines(conn: Connection, contract_id: str | None) -> list[CoverageLine]:
    if contract_id is None:
        return []
    return [CoverageLine(part_id=r.part_id, covered=r.covered) for r in conn.execute(
        text("SELECT part_id, covered FROM contract_coverage WHERE contract_id = :c"
             " ORDER BY part_id"), {"c": contract_id})]


def stock_lines(conn: Connection) -> list[StockLine]:
    return [
        StockLine(warehouse_id=r.warehouse_id, warehouse_kind=r.kind, part_id=r.part_id,
                  available=r.on_hand - r.reserved)
        for r in conn.execute(
            text("SELECT i.warehouse_id, w.kind, i.part_id, i.on_hand, i.reserved"
                 " FROM inventory i JOIN warehouses w ON w.id = i.warehouse_id"
                 " ORDER BY i.warehouse_id, i.part_id"))
    ]
