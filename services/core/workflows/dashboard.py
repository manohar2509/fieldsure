"""The dashboard for the caller's role (change request 26). Read only.

A manager gets figures for technicians mapped to them. Ops gets organisation figures and never a
manager's note, name on a decision, or the money of a single request. A technician gets nothing.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection

from services.core.db.repo import dashboard as repo
from services.core.db.repo import erp_deliveries, store
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.dashboard import (
    Dashboard,
    ManagerDashboard,
    OpsDashboard,
)
from services.core.domain.vocab import Role


def _bands(rows: list[dict[str, Any]]) -> dict[str, int]:
    ages = [r["age_seconds"] for r in rows]
    return {"under_5_min": sum(a < 300 for a in ages),
            "from_5_to_15_min": sum(300 <= a <= 900 for a in ages),
            "over_15_min": sum(a > 900 for a in ages)}


def _waiting(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"count": len(rows),
            "oldest_seconds": max((r["age_seconds"] for r in rows), default=None),
            "bands": _bands(rows)}


def _manager(conn: Connection, manager_id: str) -> ManagerDashboard:
    rows = repo.waiting_requests(conn, manager_id)
    median, decisions = repo.median_decide_seconds(conn, manager_id, 7)
    return ManagerDashboard.model_validate({
        "waiting": {**_waiting(rows), "value_paise": sum(r["total_paise"] for r in rows)},
        "decided_24h": repo.decided_since(conn, manager_id, 24),
        "median_decide_seconds_7d": median,
        "decisions_7d": decisions,
        "authorised_7d_paise": repo.authorised_paise(conn, manager_id, 7),
        "limit_paise": repo.approval_limit(conn, manager_id),
        "team": repo.technicians(conn, manager_id),
        "repeats": repo.repeat_repairs(conn, manager_id),
        "history": repo.decision_history(conn, manager_id),
    })


def _ops(conn: Connection) -> OpsDashboard:
    return OpsDashboard.model_validate({
        "jobs_by_state": repo.jobs_by_state(conn),
        "waiting_on_manager": _waiting(repo.waiting_requests(conn, None)),
        "erp": repo.erp_sync(conn),
        "erp_failed": erp_deliveries.count_failed(conn),
        "erp_stuck": erp_deliveries.count_stuck(conn),
        "voice": repo.voice_health(conn),
        "pool": repo.open_pool(conn),
        "technicians": repo.technicians(conn, None),
        "stock_risk": repo.stock_risk(conn),
        "repeats": repo.repeat_repairs(conn, None),
        "cancellations_7d": repo.cancellations(conn, 7),
        "value_by_client_30d": repo.value_by_client(conn, 30),
        "team_health": repo.team_health(conn),
    })


def build(conn: Connection, actor_id: str) -> Dashboard | ToolError:
    user = store.get_user(conn, actor_id)
    if user is None or user.role not in (Role.MANAGER, Role.OPS):
        return ToolError(code=ErrorCode.FORBIDDEN,
                         message="Only managers and Ops can see the dashboard")
    now = datetime.now(UTC).isoformat()
    if user.role == Role.MANAGER:
        return Dashboard(generated_at=now, role=Role.MANAGER, manager=_manager(conn, actor_id))
    return Dashboard(generated_at=now, role=Role.OPS, ops=_ops(conn))
