"""The shared listener survives idle periods, delivers events and releases its backend."""
import asyncio
import contextlib
import json

import pytest
from sqlalchemy import func, select, text

from services.core.db.repo import bus

pytestmark = pytest.mark.integrity


@pytest.mark.asyncio
async def test_heartbeat_retains_listener_past_idle_expiry_and_cancellation_closes_it(
    db_url, engine, monkeypatch,
):
    monkeypatch.setenv("K_SERVICE", "listener-lifecycle")
    monkeypatch.setattr(bus, "LISTEN_HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(bus, "LISTEN_IDLE_TIMEOUT_MS", 300)
    ready, received = asyncio.Event(), asyncio.Event()
    messages = []

    async def consume():
        stream = bus.listen(db_url, on_ready=ready.set)
        try:
            async for payload in stream:
                messages.append(payload)
                received.set()
        finally:
            await stream.aclose()

    def listener_pid():
        with engine.connect() as conn:
            return conn.execute(text(
                "SELECT pid FROM pg_stat_activity "
                "WHERE application_name='listener-lifecycle-events' AND datname=current_database()"
            )).scalar()

    task = asyncio.create_task(consume())
    try:
        await asyncio.wait_for(ready.wait(), timeout=5)
        pid = await asyncio.to_thread(listener_pid)
        assert pid is not None
        await asyncio.sleep(0.5)  # longer than the 300ms server deadline
        assert await asyncio.to_thread(listener_pid) == pid
        with engine.begin() as conn:
            conn.execute(select(func.pg_notify(bus.CHANNEL, json.dumps({"event": "probe"}))))
        await asyncio.wait_for(received.wait(), timeout=5)
        assert messages == [{"event": "probe"}]
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    assert await asyncio.to_thread(listener_pid) is None
