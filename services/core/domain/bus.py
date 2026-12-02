"""Event bus: Postgres NOTIFY. Delivery happens when the publishing transaction commits.

A rolled-back change therefore never reaches the screens. The SSE endpoint (app/) listens on
CHANNEL with one connection per instance and fans events out to browsers.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import Connection, text

from services.core.domain.events import Event

CHANNEL = "fieldsure_events"
MAX_PAYLOAD_BYTES = 7500  # Postgres limit is 8000


def publish(
    conn: Connection,
    event: Event,
    *,
    work_order_id: str,
    correlation_id: str,
    draft_id: str | None = None,
    version: int | None = None,
    **data: object,
) -> dict:
    payload = {
        "event": event.value,
        "work_order_id": work_order_id,
        "draft_id": draft_id,
        "version": version,
        "correlation_id": correlation_id,
        "ts": datetime.now(UTC).isoformat(),
        **data,
    }
    body = json.dumps(payload, separators=(",", ":"))
    if len(body.encode()) > MAX_PAYLOAD_BYTES:
        raise ValueError("event payload too large for NOTIFY; send ids, not bodies")
    conn.execute(text("SELECT pg_notify(:c, :p)"), {"c": CHANNEL, "p": body})
    return payload


def audit(conn: Connection, correlation_id: str, actor: str, action: str, detail: dict) -> None:
    conn.execute(
        text("INSERT INTO audit_log (correlation_id, actor, action, detail)"
             " VALUES (:c, :a, :x, CAST(:d AS jsonb))"),
        {"c": correlation_id, "a": actor, "x": action, "d": json.dumps(detail)},
    )
