"""Durable job mapping, takeover and stale cleanup on real Postgres."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select, update

from services.core.db import seed
from services.core.db.repo import conversations, sessions
from services.core.db.tables import users, voice_connections, voice_conversations
from services.core.domain.contracts import ErrorCode, ToolError

pytestmark = pytest.mark.integrity


def bind(conn, session="s1", job="WO-4412", namespace="local"):
    return conversations.bind(conn, actor_id="T-17", work_order_id=job,
                              session_id=session, namespace=namespace)


def test_reconnect_retains_job_identity_and_stale_cleanup_cannot_clear_owner(conn):
    sessions.open_session(conn, "T-17", "s1")
    first = bind(conn)
    assert isinstance(first, str)
    assert bind(conn) == first
    sessions.open_session(conn, "T-17", "s2")
    assert bind(conn, "s2") == first
    refused = bind(conn)
    assert isinstance(refused, ToolError) and refused.code == ErrorCode.STALE_SESSION
    conversations.release(conn, "s1")
    assert conn.execute(select(voice_conversations.c.owner_session_id)).scalar_one() == "s2"
    conversations.release(conn, "s2")
    conversations.release(conn, "s2")
    refused = bind(conn, "s2")
    assert isinstance(refused, ToolError) and refused.code == ErrorCode.STALE_SESSION
    assert conn.execute(select(voice_conversations.c.owner_session_id)).scalar_one() is None
    assert conn.execute(select(voice_connections.c.released_at).where(
        voice_connections.c.session_id == "s2")).scalar_one() is not None


def test_job_and_namespace_are_isolated_and_session_cannot_be_rebound(conn):
    sessions.open_session(conn, "T-17", "s1")
    first = bind(conn)
    refused = bind(conn, job="WO-4420")
    assert isinstance(refused, ToolError)
    assert conn.execute(select(func.count()).select_from(voice_conversations)).scalar_one() == 1
    sessions.open_session(conn, "T-17", "s2")
    other_job = bind(conn, "s2", job="WO-4420")
    sessions.open_session(conn, "T-17", "s3")
    other_namespace = bind(conn, "s3", namespace="staging")
    assert len({first, other_job, other_namespace}) == 3


def test_disabled_actor_and_foreign_job_cannot_allocate(conn):
    sessions.open_session(conn, "T-22", "foreign")
    refused = conversations.bind(conn, actor_id="T-22", work_order_id="WO-4412",
                                 session_id="foreign", namespace="local")
    assert isinstance(refused, ToolError)
    sessions.open_session(conn, "T-17", "s1")
    conn.execute(update(users).where(users.c.id == "T-17").values(status="disabled"))
    assert isinstance(bind(conn), ToolError)
    assert conn.execute(select(func.count()).select_from(voice_conversations)).scalar_one() == 0


def test_concurrent_connections_allocate_one_job_identity_and_one_current_owner(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    barrier = Barrier(2)

    def open_and_bind(session):
        barrier.wait(timeout=5)
        with engine.begin() as conn:
            sessions.open_session(conn, "T-17", session)
            return bind(conn, session)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(open_and_bind, sid) for sid in ("s1", "s2")]
        ids = [future.result(timeout=10) for future in futures]
    assert isinstance(ids[0], str) and ids[0] == ids[1]
    with engine.begin() as conn:
        owner = sessions.PgFences(conn).active_session("T-17")
        assert conn.execute(select(voice_conversations.c.owner_session_id)).scalar_one() == owner
        assert conn.execute(select(func.count()).select_from(voice_conversations)).scalar_one() == 1
        conversations.release(conn, "s1" if owner == "s2" else "s2")
        assert conn.execute(select(voice_conversations.c.owner_session_id)).scalar_one() == owner
