"""Audit trail: one row per decision, written in the same transaction as the change."""
from __future__ import annotations

import json

from sqlalchemy import Connection, text


def record(conn: Connection, correlation_id: str, actor: str, action: str, detail: dict) -> None:
    conn.execute(
        text("INSERT INTO audit_log (correlation_id, actor, action, detail)"
             " VALUES (:c, :a, :x, CAST(:d AS jsonb))"),
        {"c": correlation_id, "a": actor, "x": action, "d": json.dumps(detail)},
    )
