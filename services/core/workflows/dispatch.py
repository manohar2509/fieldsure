"""Enterprise work order dispatch, open-pool claiming, and version-fenced reassignment."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection

from services.core.db.repo import audit, bus, store
from services.core.db.repo import auth as auth_repo
from services.core.db.repo import dispatch as dispatch_repo
from services.core.domain import job_detail
from services.core.domain.events import Event
from services.core.domain.vocab import Role, UserStatus, WorkOrderStatus

ALLOWED_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})
COMMITTED_WO_STATUSES = frozenset(
    {WorkOrderStatus.AUTHORISED.value, WorkOrderStatus.COMPLETION_REVIEW.value}
)
CLOSED_WO_STATUSES = frozenset(
    {WorkOrderStatus.COMPLETED.value, WorkOrderStatus.CANCELLED.value}
)


class DispatchError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        current_version: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.current_version = current_version


def _validate_technician(conn: Connection, technician_id: str) -> dict[str, Any]:
    tech = auth_repo.get_user_account(conn, technician_id)
    if tech is None or tech["role"] != Role.TECHNICIAN.value:
        raise DispatchError(422, "INVALID_TECHNICIAN", f"User {technician_id} is not a technician")
    if tech["status"] == UserStatus.DISABLED.value:
        raise DispatchError(422, "INVALID_TECHNICIAN", f"Technician {technician_id} is disabled")
    return tech


def create_work_order(
    conn: Connection,
    *,
    created_by: str,
    client_id: str,
    serial_no: str,
    assigned_to: str | None = None,
    tech_cap_paise: int | None = None,
    priority: str = "normal",
    notes: str | None = None,
    idempotency_key: str | None = None,
    symptom: str | None = None,
    site_name: str | None = None,
    site_address: str | None = None,
    contact_name: str | None = None,
    contact_phone: str | None = None,
    scheduled_from: datetime | None = None,
    scheduled_to: datetime | None = None,
) -> dict[str, Any]:
    clean_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    if clean_key is not None:
        existing = dispatch_repo.get_work_order_by_idempotency_key(conn, clean_key)
        if existing is not None:
            found = dispatch_repo.get_dispatch_work_order(conn, str(existing["id"]))
            assert found is not None
            return found

    if priority not in ALLOWED_PRIORITIES:
        raise DispatchError(422, "INVALID_PRIORITY", f"Unsupported priority '{priority}'")

    details = _clean_details(
        {"symptom": symptom, "site_name": site_name, "site_address": site_address,
         "contact_name": contact_name, "contact_phone": contact_phone,
         "scheduled_from": scheduled_from, "scheduled_to": scheduled_to}
    )
    if details["symptom"] is None:
        raise DispatchError(422, "INVALID_DETAIL", "symptom is required (5 to 500 characters)")

    equip = dispatch_repo.get_equipment(conn, serial_no)
    if equip is None or equip["client_id"] != client_id:
        raise DispatchError(
            422,
            "INVALID_EQUIPMENT",
            f"Equipment {serial_no} is not registered for client {client_id}",
        )

    tech_account: dict[str, Any] | None = None
    if assigned_to is not None:
        tech_account = _validate_technician(conn, assigned_to)

    if tech_cap_paise is not None:
        if tech_cap_paise < 0:
            raise DispatchError(422, "INVALID_CAP", "tech_cap_paise must be non-negative")
        resolved_cap = tech_cap_paise
    elif tech_account and tech_account.get("default_tech_cap_paise") is not None:
        resolved_cap = int(tech_account["default_tech_cap_paise"])
    else:
        resolved_cap = 300000

    wo_id = dispatch_repo.next_work_order_id(conn)
    created = dispatch_repo.create_work_order(
        conn,
        work_order_id=wo_id,
        client_id=client_id,
        serial_no=serial_no,
        assigned_to=assigned_to,
        tech_cap_paise=resolved_cap,
        priority=priority,
        notes=notes.strip() if notes and notes.strip() else None,
        created_by=created_by,
        idempotency_key=clean_key,
        details=details,
    )
    bus.publish(
        conn,
        Event.WORK_ORDER_ASSIGNED,
        work_order_id=wo_id,
        correlation_id=wo_id,
        version=1,
        data={
            "assigned_to": assigned_to,
            "mode": "direct" if assigned_to else "pool",
        },
    )
    return created


def _clean_details(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        cleaned = job_detail.clean_details(raw)
        start = cleaned.get("scheduled_from")
        end = cleaned.get("scheduled_to")
        job_detail.check_schedule(start, end)
    except job_detail.InvalidDetail as exc:
        raise DispatchError(422, "INVALID_DETAIL", str(exc)) from None
    return cleaned


def edit_details(
    conn: Connection,
    *,
    actor_id: str,
    work_order_id: str,
    expected_version: int,
    fields: dict[str, Any],
) -> dict[str, Any]:
    """Ops edits the detail fields of an open or authorised job (CR36).

    Fenced on `details_version`. `work_orders.version`, drafts and approvals are not touched,
    because no rule, price or draft hash reads these fields.
    """
    wo = store.lock_work_order(conn, work_order_id)
    if wo is None:
        raise DispatchError(404, "NOT_ASSIGNED", f"Work order {work_order_id} not found")
    if wo.status not in (WorkOrderStatus.OPEN.value, WorkOrderStatus.AUTHORISED.value):
        raise DispatchError(409, "ILLEGAL_STATE", f"Work order is {wo.status}")
    current = dispatch_repo.get_dispatch_work_order(conn, work_order_id)
    assert current is not None
    if int(current["details_version"]) != expected_version:
        raise DispatchError(409, "STALE_VERSION", "Job details changed; refresh and retry",
                            current_version=int(current["details_version"]))
    values = _clean_details(fields)
    if "symptom" in values and values["symptom"] is None:
        raise DispatchError(422, "INVALID_DETAIL", "symptom cannot be cleared")
    merged_start = values.get("scheduled_from", current["scheduled_from"])
    merged_end = values.get("scheduled_to", current["scheduled_to"])
    try:
        job_detail.check_schedule(merged_start, merged_end)
    except job_detail.InvalidDetail as exc:
        raise DispatchError(422, "INVALID_DETAIL", str(exc)) from None
    if not values:
        return current
    dispatch_repo.update_work_order_details(
        conn, work_order_id=work_order_id, values=values, expected_version=expected_version
    )
    updated = dispatch_repo.get_dispatch_work_order(conn, work_order_id)
    assert updated is not None
    # Field names only: the contact phone and the other values never reach the audit log.
    audit.record(conn, work_order_id, actor_id, "work_order.details_edit",
                 {"work_order_id": work_order_id, "fields": sorted(values),
                  "details_version": int(updated["details_version"])})
    bus.publish(
        conn,
        Event.WORK_ORDER_ASSIGNED,
        work_order_id=work_order_id,
        correlation_id=work_order_id,
        version=int(updated["version"]),
        data={"assigned_to": updated["assigned_to"], "mode": "details"},
    )
    return updated


def claim_work_order(
    conn: Connection, *, work_order_id: str, technician_id: str
) -> dict[str, Any]:
    _validate_technician(conn, technician_id)
    wo = dispatch_repo.get_dispatch_work_order(conn, work_order_id)
    if wo is None:
        raise DispatchError(404, "NOT_ASSIGNED", f"Work order {work_order_id} not found")
    if wo["assigned_to"] == technician_id:
        return wo
    if wo["assigned_to"] is not None:
        raise DispatchError(409, "ALREADY_CLAIMED", "Work order has already been claimed")
    if wo["status"] != WorkOrderStatus.OPEN.value:
        raise DispatchError(409, "ILLEGAL_STATE", "Only open work orders can be claimed")

    updated = dispatch_repo.atomic_claim_work_order(
        conn, work_order_id=work_order_id, technician_id=technician_id
    )
    if updated == 0:
        raise DispatchError(409, "ALREADY_CLAIMED", "Work order has already been claimed")

    result = dispatch_repo.get_dispatch_work_order(conn, work_order_id)
    assert result is not None
    bus.publish(
        conn,
        Event.WORK_ORDER_ASSIGNED,
        work_order_id=work_order_id,
        correlation_id=work_order_id,
        version=int(result["version"]),
        data={
            "assigned_to": technician_id,
            "mode": "claim",
        },
    )
    return result


def assign_work_order(
    conn: Connection,
    *,
    work_order_id: str,
    technician_id: str | None,
    expected_version: int | None = None,
    supersede_draft: bool = False,
) -> dict[str, Any]:
    wo = store.lock_work_order(conn, work_order_id)
    if wo is None:
        raise DispatchError(404, "NOT_ASSIGNED", f"Work order {work_order_id} not found")
    if expected_version is not None and wo.version != expected_version:
        raise DispatchError(
            409,
            "STALE_VERSION",
            "Work order changed; refresh and retry",
            current_version=wo.version,
        )
    if wo.status in CLOSED_WO_STATUSES:
        raise DispatchError(409, "ILLEGAL_STATE", f"Work order is {wo.status}")
    if wo.status in COMMITTED_WO_STATUSES:
        raise DispatchError(
            409,
            "COMMITTED_WORK_ORDER",
            "Committed work orders cannot be reassigned; cancel or complete first",
        )
    if technician_id is not None:
        _validate_technician(conn, technician_id)

    active = dispatch_repo.active_drafts_for_work_order(conn, work_order_id)
    if active and not supersede_draft:
        raise DispatchError(
            409,
            "DRAFT_IN_PROGRESS",
            "Work order has an active draft; pass supersede_draft=true to reassign",
        )
    if active and supersede_draft:
        dispatch_repo.supersede_active_drafts(conn, work_order_id)

    dispatch_repo.update_work_order_assignment(
        conn,
        work_order_id=work_order_id,
        technician_id=technician_id,
        expected_version=wo.version,
    )
    updated = dispatch_repo.get_dispatch_work_order(conn, work_order_id)
    assert updated is not None
    bus.publish(
        conn,
        Event.WORK_ORDER_ASSIGNED,
        work_order_id=work_order_id,
        correlation_id=work_order_id,
        version=int(updated["version"]),
        data={
            "assigned_to": technician_id,
            "mode": "assign" if technician_id else "unassign",
        },
    )
    return updated
