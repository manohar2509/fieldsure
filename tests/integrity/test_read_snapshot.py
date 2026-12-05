"""HTTP GET read models keep one snapshot while concurrent writers advance the draft."""
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update

from services.core.app.deps import get_conn
from services.core.db import seed
from services.core.db.tables import work_orders

pytestmark = pytest.mark.integrity


def test_get_keeps_one_snapshot_but_next_request_observes_commit(engine):
    with engine.begin() as writer:
        seed.reset(writer)
    request = SimpleNamespace(method="GET", app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    query = select(work_orders.c.version).where(work_orders.c.id == "WO-4412")
    reader = get_conn(request)
    conn = next(reader)
    try:
        original = conn.execute(query).scalar_one()
        with engine.begin() as writer:
            writer.execute(update(work_orders).where(work_orders.c.id == "WO-4412").values(
                version=original + 1))
        assert conn.execute(query).scalar_one() == original
    finally:
        reader.close()
    next_reader = get_conn(request)
    try:
        assert next(next_reader).execute(query).scalar_one() == original + 1
    finally:
        next_reader.close()


def test_mutating_request_keeps_read_committed_lock_semantics(engine):
    request = SimpleNamespace(method="POST", app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    reader = get_conn(request)
    try:
        assert next(reader).get_isolation_level() == "READ COMMITTED"
    finally:
        reader.close()
