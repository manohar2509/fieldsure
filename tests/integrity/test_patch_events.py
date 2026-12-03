"""A patch publishes its event only after the transaction commits."""
import json

import psycopg
import pytest

from services.core.db import seed
from services.core.domain.contracts import (
    DraftLine,
)
from services.core.domain.state.fences import InMemoryFences
from tests.integrity.helpers import patch

pytestmark = pytest.mark.integrity


def test_events_are_delivered_only_after_commit(engine, db_url):
    listen_url = db_url.replace("+psycopg", "")
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    with engine.begin() as c:
        seed.reset(c)
    with psycopg.connect(listen_url, autocommit=True) as listener:
        listener.execute("LISTEN fieldsure_events")
        with engine.connect() as c:  # rolled back: nothing may arrive
            c.begin()
            assert patch(c, f, add=[DraftLine(part_id="PT-01", qty=1)]).ok
            c.rollback()
        assert list(listener.notifies(timeout=0.5, stop_after=1)) == []
        with engine.begin() as c:  # committed: the event arrives
            r = patch(c, f, add=[DraftLine(part_id="PT-01", qty=1)])
        got = [json.loads(n.payload) for n in listener.notifies(timeout=3, stop_after=1)]
    assert got and got[0]["event"] == "draft.patched"
    assert got[0]["draft_id"] == r.draft_id and got[0]["version"] == 1
    assert got[0]["correlation_id"] == "s1:0"
