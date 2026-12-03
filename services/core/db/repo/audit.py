"""Audit trail: one row per decision, written in the same transaction as the change."""
from __future__ import annotations

from sqlalchemy import Connection, insert

from services.core.db.tables import audit_log


def record(conn: Connection, correlation_id: str, actor: str, action: str, detail: dict) -> None:
    conn.execute(insert(audit_log).values(
        correlation_id=correlation_id, actor=actor, action=action, detail=detail))
