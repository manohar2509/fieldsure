"""All reads and row locks used by the workflows, written with SQLAlchemy Core.

Writers lock in this order: live session, work order, draft, inventory, confirmation (spec 9.3).
`lock_work_order` and `load_draft(lock=True)` take two of those locks; call them in that order.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, Select, case, func, select

from services.core.db.tables import (
    approvals,
    clients,
    confirmations,
    contract_coverage,
    contracts,
    drafts,
    equipment,
    equipment_parts,
    inventory,
    part_aliases,
    parts,
    rate_card_rates,
    rate_cards,
    reservation_lines,
    stock_mirror,
    users,
    warehouses,
    work_orders,
)
from services.core.domain.cancellation import ReservationLine
from services.core.domain.contracts import DraftBody
from services.core.domain.results import (
    CoverageLine,
    PartInfo,
    RateCardItem,
    ReservationView,
    StockLine,
)
from services.core.domain.rules.patching import Catalog
from services.core.domain.rules.pricing import PricingInputs, resolve_rate_paise
from services.core.domain.state.phase import (
    ApprovalState,
    ConfirmationState,
    DraftState,
    Phase,
    derive_phase,
)
from services.core.domain.stock import STOCK_MIRROR_FRESH_FOR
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
    assigned_to: str | None
    tech_cap_paise: int
    version: int = 1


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
    row = conn.execute(select(users.c.id, users.c.role).where(users.c.id == user_id)).first()
    return User(*row) if row else None


def _work_order_query(work_order_id: str) -> Select:
    w = work_orders.c
    return select(
        w.id, w.status, w.client_id, w.serial_no, w.assigned_to, w.tech_cap_paise, w.version
    ).where(w.id == work_order_id)


def get_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(_work_order_query(work_order_id)).first()
    return WorkOrder(*row) if row else None


def lock_work_order(conn: Connection, work_order_id: str) -> WorkOrder | None:
    row = conn.execute(_work_order_query(work_order_id).with_for_update()).first()
    return WorkOrder(*row) if row else None


# ---- drafts and their phase --------------------------------------------------


def _draft_query() -> Select:
    d = drafts.c
    return select(d.id, d.work_order_id, d.kind, d.version, d.status, d.canonical_hash, d.body)


def _draft_from(row) -> DraftRow:
    return DraftRow(
        id=str(row.id),
        work_order_id=row.work_order_id,
        kind=row.kind,
        state=DraftState(row.status, row.version, row.canonical_hash),
        body=DraftBody.model_validate(row.body),
    )


def current_draft(conn: Connection, work_order_id: str, lock: bool = False) -> DraftRow | None:
    """The newest draft that is not cancelled or superseded."""
    query = (
        _draft_query()
        .where(drafts.c.work_order_id == work_order_id, drafts.c.status.not_in(_CLOSED))
        .order_by(drafts.c.created_at.desc(), drafts.c.id.desc())
        .limit(1)
    )
    row = conn.execute(query.with_for_update() if lock else query).first()
    return _draft_from(row) if row else None


def load_draft(conn: Connection, draft_id: str, lock: bool = False) -> DraftRow | None:
    """None for an id that is not a UUID, so a bad id from the model is a miss, not an error."""
    try:
        uuid.UUID(draft_id)
    except ValueError:
        return None
    query = _draft_query().where(drafts.c.id == draft_id)
    row = conn.execute(query.with_for_update() if lock else query).first()
    return _draft_from(row) if row else None


def phase_of(conn: Connection, draft: DraftRow | None) -> Phase:
    if draft is None:
        return Phase.IDLE
    a, c = approvals.c, confirmations.c
    approval_rows = conn.execute(
        select(a.version, a.canonical_hash, a.decision, a.superseded).where(a.draft_id == draft.id)
    )
    confirmation_rows = conn.execute(
        select(c.version, c.canonical_hash, c.armed_at, c.accepted_at, c.closed).where(
            c.draft_id == draft.id, c.expires_at > func.now()
        )
    )
    return derive_phase(
        draft.state,
        [ApprovalState(*r) for r in approval_rows],
        [ConfirmationState(*r) for r in confirmation_rows],
    )


# ---- catalogue, contract and stock -------------------------------------------


def load_parts(conn: Connection) -> dict[str, PartInfo]:
    p = parts.c
    return {
        r.id: PartInfo(part_id=r.id, name=r.name, unit=r.unit, min_qty=r.min_qty, max_qty=r.max_qty)
        for r in conn.execute(select(p.id, p.name, p.unit, p.min_qty, p.max_qty))
    }


def load_labour_items(conn: Connection) -> dict[str, PartInfo]:
    rc = rate_cards.c
    return {
        r.id: PartInfo(part_id=r.id, name=r.name, unit=r.unit, min_qty=r.min_qty, max_qty=r.max_qty)
        for r in conn.execute(select(rc.id, rc.name, rc.unit, rc.min_qty, rc.max_qty))
    }


def load_line_catalogue(conn: Connection) -> dict[str, PartInfo]:
    """Parts plus labour/service items, keyed by id for read-back and draft views."""
    items = load_parts(conn)
    items.update(load_labour_items(conn))
    return items


def load_rate_cards(
    conn: Connection, *, serial_no: str | None = None, active_only: bool = True
) -> list[RateCardItem]:
    rc = rate_cards.c
    query = select(
        rc.id, rc.name, rc.unit, rc.service_type, rc.default_rate_paise,
        rc.cost_paise, rc.min_qty, rc.max_qty, rc.active,
    ).order_by(rc.id)
    if active_only:
        query = query.where(rc.active.is_(True))
    rows = conn.execute(query).all()
    if not rows:
        return []
    tier: str | None = None
    client_id: str | None = None
    if serial_no is not None:
        tier, client_id = _active_contract_scope(conn, serial_no)
    overrides_by_service = _rate_overrides(conn)
    return [
        RateCardItem(
            service_id=r.id,
            name=r.name,
            unit=r.unit,
            service_type=r.service_type,
            rate_paise=resolve_rate_paise(
                r.default_rate_paise,
                tier=tier,
                client_id=client_id,
                overrides=overrides_by_service.get(r.id, ()),
            ),
            cost_paise=r.cost_paise,
            min_qty=r.min_qty,
            max_qty=r.max_qty,
            active=r.active,
        )
        for r in rows
    ]


def _rate_overrides(conn: Connection) -> dict[str, list[tuple[str | None, str | None, int]]]:
    rcr = rate_card_rates.c
    grouped: dict[str, list[tuple[str | None, str | None, int]]] = {}
    for r in conn.execute(select(rcr.service_id, rcr.client_id, rcr.tier, rcr.rate_paise)):
        grouped.setdefault(r.service_id, []).append((r.client_id, r.tier, r.rate_paise))
    return grouped


def _active_contract_scope(conn: Connection, serial_no: str) -> tuple[str | None, str | None]:
    today = func.current_date()
    eq = equipment.c
    c = contracts.c
    eq_row = conn.execute(
        select(eq.client_id, eq.contract_id).where(eq.serial_no == serial_no)
    ).first()
    if eq_row is None:
        return None, None
    tier = conn.execute(
        select(c.tier).where(
            c.id == eq_row.contract_id,
            c.valid_from <= today,
            today <= c.valid_to,
        )
    ).scalar() if eq_row.contract_id else None
    return tier, eq_row.client_id


def load_aliases(conn: Connection) -> list[tuple[str, str]]:
    rows = conn.execute(select(part_aliases.c.alias, part_aliases.c.part_id))
    return [(r.alias, r.part_id) for r in rows]


def fitted_parts(conn: Connection, serial_no: str) -> set[str]:
    rows = conn.execute(
        select(equipment_parts.c.part_id).where(equipment_parts.c.serial_no == serial_no)
    )
    return {r[0] for r in rows}


def load_catalog(conn: Connection, serial_no: str) -> Catalog:
    rc = rate_cards.c
    labour_limits = {
        r.id: (r.min_qty, r.max_qty)
        for r in conn.execute(select(rc.id, rc.min_qty, rc.max_qty).where(rc.active.is_(True)))
    }
    return Catalog(
        limits={p.part_id: (p.min_qty, p.max_qty) for p in load_parts(conn).values()},
        warehouses=frozenset(r[0] for r in conn.execute(select(warehouses.c.id))),
        fitted=frozenset(fitted_parts(conn, serial_no)),
        labour_limits=labour_limits,
    )


def contract_of(conn: Connection, serial_no: str) -> str | None:
    return conn.execute(
        select(equipment.c.contract_id).where(equipment.c.serial_no == serial_no)
    ).scalar_one()


def load_pricing_inputs(conn: Connection, serial_no: str) -> PricingInputs:
    """The contract counts only while it is valid today. An expired one covers nothing."""
    today = func.current_date()
    contract_row = conn.execute(
        select(equipment.c.contract_id, contracts.c.tier, equipment.c.client_id)
        .select_from(equipment.join(contracts, contracts.c.id == equipment.c.contract_id))
        .where(
            equipment.c.serial_no == serial_no,
            contracts.c.valid_from <= today,
            today <= contracts.c.valid_to,
        )
    ).first()
    contract_id = contract_row.contract_id if contract_row else None
    tier = contract_row.tier if contract_row else None
    client_id = (
        contract_row.client_id
        if contract_row
        else conn.execute(
            select(equipment.c.client_id).where(equipment.c.serial_no == serial_no)
        ).scalar()
    )
    covered = (
        {}
        if contract_id is None
        else {
            r.part_id: r.covered
            for r in conn.execute(
                select(contract_coverage.c.part_id, contract_coverage.c.covered).where(
                    contract_coverage.c.contract_id == contract_id
                )
            )
        }
    )
    rates = {
        r.id: r.unit_price_paise for r in conn.execute(select(parts.c.id, parts.c.unit_price_paise))
    }
    overrides = _rate_overrides(conn)
    labour_rates = {
        r.id: resolve_rate_paise(
            r.default_rate_paise,
            tier=tier,
            client_id=client_id,
            overrides=overrides.get(r.id, ()),
        )
        for r in conn.execute(select(rate_cards.c.id, rate_cards.c.default_rate_paise))
    }
    return PricingInputs(
        contract_id=contract_id,
        covered=covered,
        rates=rates,
        labour_rates=labour_rates,
    )


def client_summary(conn: Connection, client_id: str) -> tuple[str, int]:
    """Client name and pre-approval cap in paise."""
    row = conn.execute(
        select(clients.c.name, clients.c.preapproval_cap_paise).where(clients.c.id == client_id)
    ).one()
    return row.name, row.preapproval_cap_paise


def coverage_lines(conn: Connection, contract_id: str | None) -> list[CoverageLine]:
    if contract_id is None:
        return []
    rows = conn.execute(
        select(contract_coverage.c.part_id, contract_coverage.c.covered)
        .where(contract_coverage.c.contract_id == contract_id)
        .order_by(contract_coverage.c.part_id)
    )
    return [CoverageLine(part_id=r.part_id, covered=r.covered) for r in rows]


def stock_lines(conn: Connection) -> list[StockLine]:
    i = inventory.c
    mirror = stock_mirror.c
    rows = conn.execute(
        select(
            i.warehouse_id,
            warehouses.c.kind,
            i.part_id,
            case(
                (mirror.part_id.is_not(None),
                 func.greatest(0, func.least(i.on_hand - i.reserved,
                                            mirror.actual_qty - mirror.reserved_qty))),
                else_=i.on_hand - i.reserved,
            ).label("available"),
            parts.c.name,
            parts.c.unit,
        )
        .select_from(
            inventory.join(warehouses, warehouses.c.id == i.warehouse_id).join(
                parts, parts.c.id == i.part_id
            ).outerjoin(
                stock_mirror,
                (mirror.warehouse_id == i.warehouse_id)
                & (mirror.part_id == i.part_id)
                & (mirror.fetched_at > func.clock_timestamp() - STOCK_MIRROR_FRESH_FOR),
            )
        )
        .order_by(i.warehouse_id, i.part_id)
    )
    return [
        StockLine(
            warehouse_id=r.warehouse_id,
            warehouse_kind=r.kind,
            part_id=r.part_id,
            available=r.available,
            name=r.name,
            unit=r.unit,
        )
        for r in rows
    ]


def load_reservations(
    conn: Connection,
    work_order_id: str,
    original_operation_id: str | None = None,
    lock: bool = False,
) -> list[ReservationLine]:
    r = reservation_lines.c
    query = select(
        r.original_operation_id,
        r.original_line_no,
        r.reservation_id,
        r.part_id,
        r.warehouse_id,
        r.original_qty,
        r.remaining_qty,
        r.issued_qty,
        r.dispatched_qty,
        r.reserve,
        r.rate_paise,
        r.billable,
        r.fulfilment,
    ).where(r.work_order_id == work_order_id)
    if original_operation_id is not None:
        query = query.where(r.original_operation_id == original_operation_id)
    query = query.order_by(r.original_line_no)
    rows = conn.execute(query.with_for_update() if lock else query).all()
    return [
        ReservationLine(
            original_operation_id=row.original_operation_id,
            original_line_no=row.original_line_no,
            reservation_id=row.reservation_id,
            part_id=row.part_id,
            warehouse_id=row.warehouse_id,
            original_qty=row.original_qty,
            remaining_qty=row.remaining_qty,
            issued_qty=row.issued_qty,
            dispatched_qty=row.dispatched_qty,
            reserve=row.reserve,
            rate_paise=row.rate_paise,
            billable=row.billable,
            fulfilment=row.fulfilment,
        )
        for row in rows
    ]


def reservation_summary(
    conn: Connection, work_order_id: str
) -> tuple[str | None, list[ReservationView], int]:
    r = reservation_lines.c
    rows = conn.execute(
        select(
            r.reservation_id,
            r.original_operation_id,
            r.original_line_no,
            r.part_id,
            parts.c.name,
            parts.c.unit,
            r.warehouse_id,
            r.original_qty,
            r.remaining_qty,
            r.issued_qty,
            r.dispatched_qty,
            r.reserve,
            r.rate_paise,
            r.billable,
            r.fulfilment,
            r.eta_days_min,
            r.eta_days_max,
            r.received_via,
        )
        .select_from(reservation_lines.join(parts, parts.c.id == r.part_id))
        .where(r.work_order_id == work_order_id)
        .order_by(r.original_line_no)
    ).all()
    views = [
        ReservationView(
            reservation_id=row.reservation_id,
            original_operation_id=row.original_operation_id,
            original_line_no=row.original_line_no,
            part_id=row.part_id,
            name=row.name,
            unit=row.unit,
            warehouse_id=row.warehouse_id,
            qty=row.original_qty,
            remaining_qty=row.remaining_qty,
            issued_qty=row.issued_qty,
            dispatched_qty=row.dispatched_qty,
            reserve=row.reserve,
            rate_paise=row.rate_paise,
            billable=row.billable,
            fulfilment=row.fulfilment,
            eta_days_min=row.eta_days_min,
            eta_days_max=row.eta_days_max,
            received_via=row.received_via,
        )
        for row in rows
    ]
    source_op = views[0].original_operation_id if views else None
    estimate = sum(
        (v.remaining_qty + v.issued_qty) * v.rate_paise for v in views if v.billable
    )
    return source_op, views, estimate
