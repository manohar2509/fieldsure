"""get_job_context: what the technician's agent may know about a job."""
from __future__ import annotations

from sqlalchemy import Connection

from services.core.db.repo import dispatch as dispatch_repo
from services.core.db.repo import store
from services.core.domain import job_detail
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.results import JobContext
from services.core.domain.state.gate import allowed_tools
from services.core.domain.vocab import Fulfilment, WorkOrderStatus


def not_assigned() -> ToolError:
    """Same answer for "no such job" and "not your job", so ids cannot be probed."""
    return ToolError(code=ErrorCode.NOT_ASSIGNED, message="This work order is not assigned to you")


def get_job_context(conn: Connection, actor_id: str, work_order_id: str) -> JobContext | ToolError:
    user, wo = store.get_user(conn, actor_id), store.get_work_order(conn, work_order_id)
    if wo is None or not store.can_access(user, wo):
        return not_assigned()
    client_name, preapproval_cap = store.client_summary(conn, wo.client_id)
    contract_id = store.contract_of(conn, wo.serial_no)
    draft = store.current_draft(conn, wo.id)
    phase = store.phase_of(conn, draft)
    source_op, reservations, estimate = store.reservation_summary(conn, wo.id)
    d = dispatch_repo.job_details(conn, [wo.id]).get(wo.id, {})
    return JobContext(
        work_order_id=wo.id, status=wo.status, client_id=wo.client_id, client_name=client_name,
        serial_no=wo.serial_no, contract_id=contract_id,
        coverage=store.coverage_lines(conn, contract_id),
        tech_cap_paise=wo.tech_cap_paise, client_preapproval_cap_paise=preapproval_cap,
        stock=store.stock_lines(conn),
        draft_id=draft.id if draft else None,
        draft_version=draft.state.version if draft else None,
        phase=phase.value, allowed_tools=allowed_tools(phase, draft.kind if draft else None),
        work_order_version=wo.version,
        source_operation_id=source_op,
        reservation_lines=reservations,
        estimate_paise=estimate,
        waiting_for_part=any(
            v.fulfilment is not None and v.fulfilment != Fulfilment.RECEIVED
            and v.remaining_qty > 0 for v in reservations
        ) and wo.status == WorkOrderStatus.AUTHORISED,
        symptom=d.get("symptom"),
        site_name=d.get("site_name"),
        site_address=d.get("site_address"),
        scheduled_from=job_detail.iso(d.get("scheduled_from")),
        scheduled_to=job_detail.iso(d.get("scheduled_to")),
        sla_due_at=job_detail.iso(d.get("sla_due_at")),
        rate_cards=store.load_rate_cards(conn, serial_no=wo.serial_no),
    )
