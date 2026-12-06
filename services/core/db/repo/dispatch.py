"""SQLAlchemy Core repository for work order dispatch, open pool and claim."""
from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, and_, insert, select, update

from services.core.db import tables as t
from services.core.db.repo import procurement as procurement_repo
from services.core.domain.job_detail import DETAIL_FIELDS, sla_due_at
from services.core.domain.vocab import CLOSED_STATUSES, WorkOrderStatus


def list_clients(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(t.clients.c.id, t.clients.c.name, t.clients.c.preapproval_cap_paise).order_by(
            t.clients.c.id
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def list_equipment(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(
            t.equipment.c.serial_no,
            t.equipment.c.client_id,
            t.equipment.c.contract_id,
            t.equipment.c.model,
        ).order_by(t.equipment.c.serial_no)
    ).mappings().all()
    return [dict(r) for r in rows]


def get_equipment(conn: Connection, serial_no: str) -> dict[str, Any] | None:
    row = conn.execute(
        select(t.equipment).where(t.equipment.c.serial_no == serial_no)
    ).mappings().first()
    return dict(row) if row is not None else None


def get_work_order_by_idempotency_key(
    conn: Connection, idempotency_key: str
) -> dict[str, Any] | None:
    row = conn.execute(
        select(t.work_orders).where(t.work_orders.c.idempotency_key == idempotency_key)
    ).mappings().first()
    return dict(row) if row is not None else None


def next_work_order_id(conn: Connection) -> str:
    ids = conn.execute(
        select(t.work_orders.c.id).where(t.work_orders.c.id.like("WO-%"))
    ).scalars().all()
    nums = [int(wid.split("-", 1)[1]) for wid in ids if wid.split("-", 1)[1].isdigit()]
    nxt = (max(nums) if nums else 4420) + 1
    return f"WO-{nxt}"


def _work_order_select():
    w = t.work_orders.c
    c = t.clients.c
    e = t.equipment.c
    u = t.users.c
    return (
        select(
            w.id.label("work_order_id"),
            w.client_id,
            c.name.label("client_name"),
            w.serial_no,
            e.model.label("equipment_model"),
            w.assigned_to,
            u.name.label("assigned_to_name"),
            w.status,
            w.tech_cap_paise,
            w.version,
            w.priority,
            w.notes,
            w.created_by,
            w.created_at,
            w.symptom,
            w.site_name,
            w.site_address,
            w.contact_name,
            w.contact_phone,
            w.scheduled_from,
            w.scheduled_to,
            w.details_version,
        )
        .select_from(
            t.work_orders.join(t.clients, w.client_id == c.id)
            .join(t.equipment, w.serial_no == e.serial_no)
            .outerjoin(t.users, w.assigned_to == u.id)
        )
    )


def get_dispatch_work_order(conn: Connection, work_order_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        _work_order_select().where(t.work_orders.c.id == work_order_id)
    ).mappings().first()
    return _with_sla(row) if row is not None else None


def _with_sla(row: Any) -> dict[str, Any]:
    """The row plus `sla_due_at`, which is computed and never stored."""
    out = dict(row)
    out["sla_due_at"] = sla_due_at(out["created_at"], out["priority"])
    return out


def list_admin_work_orders(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        _work_order_select().order_by(t.work_orders.c.created_at.desc(), t.work_orders.c.id)
    ).mappings().all()
    waiting = procurement_repo.waiting_work_orders(conn, [r["work_order_id"] for r in rows])
    out = [_with_sla(r) for r in rows]
    for row in out:
        row["waiting_for_part"] = row["work_order_id"] in waiting
    return out


def list_available_work_orders(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        _work_order_select()
        .where(
            and_(
                t.work_orders.c.assigned_to.is_(None),
                t.work_orders.c.status == WorkOrderStatus.OPEN.value,
            )
        )
        .order_by(t.work_orders.c.created_at.desc(), t.work_orders.c.id)
    ).mappings().all()
    out = [_with_sla(r) for r in rows]
    for row in out:  # the pool is visible to every technician: no customer contact before a claim
        row["contact_name"] = row["contact_phone"] = None
    return out


def create_work_order(
    conn: Connection,
    *,
    work_order_id: str,
    client_id: str,
    serial_no: str,
    assigned_to: str | None,
    tech_cap_paise: int,
    priority: str,
    notes: str | None,
    created_by: str,
    idempotency_key: str | None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    conn.execute(
        insert(t.work_orders).values(
            **(details or {}),
            id=work_order_id,
            client_id=client_id,
            serial_no=serial_no,
            assigned_to=assigned_to,
            status=WorkOrderStatus.OPEN.value,
            tech_cap_paise=tech_cap_paise,
            version=1,
            idempotency_key=idempotency_key,
            priority=priority,
            notes=notes,
            created_by=created_by,
        )
    )
    created = get_dispatch_work_order(conn, work_order_id)
    assert created is not None
    return created


def update_work_order_details(
    conn: Connection,
    *,
    work_order_id: str,
    values: dict[str, Any],
    expected_version: int,
) -> int:
    """Write detail fields only. `work_orders.version` is not touched, so no approval is voided."""
    assert set(values) <= set(DETAIL_FIELDS)
    res = conn.execute(
        update(t.work_orders)
        .where(
            and_(
                t.work_orders.c.id == work_order_id,
                t.work_orders.c.details_version == expected_version,
            )
        )
        .values(**values, details_version=t.work_orders.c.details_version + 1)
    )
    return int(res.rowcount or 0)


def job_details(conn: Connection, work_order_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Detail fields (with the computed SLA due time) for the screens, keyed by work order id."""
    w = t.work_orders.c
    rows = conn.execute(
        select(w.id, w.priority, w.created_at, w.symptom, w.site_name, w.site_address,
               w.contact_name, w.contact_phone, w.scheduled_from, w.scheduled_to)
        .where(w.id.in_(work_order_ids))
    ).mappings().all()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        d["sla_due_at"] = sla_due_at(d["created_at"], d["priority"])
        out[str(d.pop("id"))] = d
    return out


def atomic_claim_work_order(
    conn: Connection, *, work_order_id: str, technician_id: str
) -> int:
    """Attempt atomic claim; returns updated rowcount (1 on win, 0 if already claimed/not open)."""
    res = conn.execute(
        update(t.work_orders)
        .where(
            and_(
                t.work_orders.c.id == work_order_id,
                t.work_orders.c.assigned_to.is_(None),
                t.work_orders.c.status == WorkOrderStatus.OPEN.value,
            )
        )
        .values(assigned_to=technician_id, version=t.work_orders.c.version + 1)
    )
    return int(res.rowcount or 0)


def update_work_order_assignment(
    conn: Connection,
    *,
    work_order_id: str,
    technician_id: str | None,
    expected_version: int,
) -> int:
    res = conn.execute(
        update(t.work_orders)
        .where(
            and_(
                t.work_orders.c.id == work_order_id,
                t.work_orders.c.version == expected_version,
            )
        )
        .values(assigned_to=technician_id, version=t.work_orders.c.version + 1)
    )
    return int(res.rowcount or 0)


def active_drafts_for_work_order(conn: Connection, work_order_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(t.drafts.c.id, t.drafts.c.status, t.drafts.c.version).where(
            and_(
                t.drafts.c.work_order_id == work_order_id,
                t.drafts.c.status.not_in([s.value for s in CLOSED_STATUSES]),
            )
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def supersede_active_drafts(conn: Connection, work_order_id: str) -> list[str]:
    rows = conn.execute(
        update(t.drafts)
        .where(
            and_(
                t.drafts.c.work_order_id == work_order_id,
                t.drafts.c.status.not_in([s.value for s in CLOSED_STATUSES]),
            )
        )
        .values(status="superseded")
        .returning(t.drafts.c.id)
    ).scalars().all()
    draft_ids = [str(d) for d in rows]
    if draft_ids:
        conn.execute(
            update(t.confirmations)
            .where(
                and_(
                    t.confirmations.c.draft_id.in_(draft_ids),
                    t.confirmations.c.closed.is_(False),
                )
            )
            .values(closed=True)
        )
    return draft_ids
