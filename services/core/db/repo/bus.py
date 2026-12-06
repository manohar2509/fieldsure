"""Event bus: Postgres NOTIFY. Delivery happens when the publishing transaction commits.

A rolled-back change therefore never reaches the screens. The SSE endpoint (app/) listens on
CHANNEL with one connection per instance and fans events out to browsers.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable, Mapping
from datetime import UTC, datetime

import psycopg
from sqlalchemy import Connection, func, select

from services.core.domain.events import Event

log = logging.getLogger("fieldsure.events")
CHANNEL = "fieldsure_events"
MAX_PAYLOAD_BYTES = 7500  # Postgres limit is 8000
LISTEN_HEARTBEAT_SECONDS = 20.0
LISTEN_IDLE_TIMEOUT_MS = 60_000


def publish(
    conn: Connection,
    event: Event,
    *,
    work_order_id: str,
    correlation_id: str,
    draft_id: str | None = None,
    version: int | None = None,
    data: Mapping[str, object] | None = None,
) -> dict:
    payload = {
        "event": event.value,
        "work_order_id": work_order_id,
        "draft_id": draft_id,
        "version": version,
        "correlation_id": correlation_id,
        "ts": datetime.now(UTC).isoformat(),
        **(data or {}),
    }
    body = json.dumps(payload, separators=(",", ":"))
    if len(body.encode()) > MAX_PAYLOAD_BYTES:
        raise ValueError("event payload too large for NOTIFY; send ids, not bodies")
    conn.execute(select(func.pg_notify(CHANNEL, body)))
    return payload


async def listen(
    database_url: str, on_ready: Callable[[], None] | None = None
) -> AsyncIterator[dict]:
    """Yield every event published on CHANNEL. Reconnects if the connection drops."""
    dsn = database_url.replace("+psycopg", "")
    while True:
        try:
            connection = await psycopg.AsyncConnection.connect(
                dsn, autocommit=True, connect_timeout=5,
                application_name=(os.environ.get("K_SERVICE", "fieldsure") + "-events")[:63],
                options=f"-c idle_session_timeout={LISTEN_IDLE_TIMEOUT_MS} "
                        "-c tcp_keepalives_idle=60 "
                        "-c tcp_keepalives_interval=15 -c tcp_keepalives_count=4")
            async with connection as conn:
                await conn.execute(f"LISTEN {CHANNEL}")
                if on_ready:
                    on_ready()
                while True:
                    async for note in conn.notifies(timeout=LISTEN_HEARTBEAT_SECONDS):
                        yield json.loads(note.payload)
                    # A healthy listener refreshes its server-side idle deadline. Abandoned
                    # backends expire even when Cloud SQL's internal transport has no TCP probes.
                    async with conn.cursor() as cursor:
                        await cursor.execute(str(select(1)))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("event listener lost its connection, retrying")
            await asyncio.sleep(1)
