"""Live sessions, epochs, turn fences and what a reconnect closes."""
import json
import threading
import time

import psycopg
import pytest
from sqlalchemy import text

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    ToolError,
)
from services.core.domain.state.fences import check_fences
from services.core.workflows import tools
from tests.integrity.helpers import new_draft, one, session_ctx

pytestmark = pytest.mark.integrity


def test_open_session_increments_epoch_and_replaces_the_old_session(conn):
    assert sessions.open_session(conn, "T-17", "s1") == 1
    assert sessions.open_session(conn, "T-17", "s2") == 2
    f = PgFences(conn)
    assert f.active_session("T-17") == "s2"
    err = check_fences(f, "T-17", session_ctx("s1"))
    assert err is not None and err.code is ErrorCode.STALE_SESSION
    assert one(conn, "SELECT closed_at IS NOT NULL FROM live_sessions WHERE id = 's1'")[0] is True


def test_epochs_are_per_user(conn):
    assert sessions.open_session(conn, "T-17", "a") == 1
    assert sessions.open_session(conn, "T-22", "b") == 1


def test_advance_turn_makes_the_old_turn_stale(conn):
    sessions.open_session(conn, "T-17", "s1")
    f = PgFences(conn)
    assert check_fences(f, "T-17", session_ctx("s1", 0)) is None
    assert sessions.advance_turn(conn, "s1") == 1
    err = check_fences(f, "T-17", session_ctx("s1", 0))
    assert err is not None and err.code is ErrorCode.STALE_TURN
    assert check_fences(f, "T-17", session_ctx("s1", 1)) is None


def test_advance_turn_on_a_closed_or_unknown_session_fails(conn):
    sessions.open_session(conn, "T-17", "s1")
    sessions.close_session(conn, "s1")
    with pytest.raises(LookupError):
        sessions.advance_turn(conn, "s1")
    with pytest.raises(LookupError):
        sessions.advance_turn(conn, "nope")


def test_patch_is_rejected_after_the_session_is_replaced(conn):
    d = new_draft(conn, session="s1")
    sessions.open_session(conn, "T-17", "s2")  # the technician reconnected
    r = tools.apply_draft_patch(conn, "T-17", "WO-4412", ApplyDraftPatch(
        ctx=session_ctx("s1", 0, d.draft_id, 1), set_qty={"PT-01": 2}), PgFences(conn))
    assert isinstance(r, ToolError) and r.code is ErrorCode.STALE_SESSION
    assert one(conn, "SELECT version FROM drafts WHERE id = CAST(:d AS uuid)", d=d.draft_id)[0] == 1


def test_reconnect_closes_the_open_confirmation_window(conn):
    d = new_draft(conn)
    conn.execute(text(
        "INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text, nonce,"
        " actor_id, session_id, session_epoch, turn) VALUES (CAST(:d AS uuid), 1, :h, 'x', 'n1',"
        " 'T-17', 's1', 1, 0)"), {"d": d.draft_id, "h": d.canonical_hash})
    sessions.open_session(conn, "T-17", "s2")
    assert one(conn, "SELECT closed FROM confirmations WHERE nonce = 'n1'")[0] is True


def test_closing_a_session_closes_its_windows_but_not_other_users(conn):
    d = new_draft(conn)
    conn.execute(text(
        "INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text, nonce,"
        " actor_id, session_id, session_epoch, turn) VALUES (CAST(:d AS uuid), 1, :h, 'x', 'n1',"
        " 'T-17', 's1', 1, 0)"), {"d": d.draft_id, "h": d.canonical_hash})
    sessions.open_session(conn, "T-22", "other")  # another technician connecting changes nothing
    assert one(conn, "SELECT closed FROM confirmations WHERE nonce = 'n1'")[0] is False
    sessions.close_session(conn, "s1")
    assert one(conn, "SELECT closed FROM confirmations WHERE nonce = 'n1'")[0] is True


def test_closed_window_event_is_published_after_commit(engine, db_url):
    listen_url = db_url.replace("+psycopg", "")
    with engine.begin() as c:
        seed.reset(c)
        d = new_draft(c)
        c.execute(text(
            "INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text, nonce,"
            " actor_id, session_id, session_epoch, turn) VALUES (CAST(:d AS uuid), 1, :h, 'x', 'n9',"
            " 'T-17', 's1', 1, 0)"), {"d": d.draft_id, "h": d.canonical_hash})
    with psycopg.connect(listen_url, autocommit=True) as listener:
        listener.execute("LISTEN fieldsure_events")
        with engine.begin() as c:
            sessions.open_session(c, "T-17", "s2")
        got = [json.loads(n.payload) for n in listener.notifies(timeout=3, stop_after=1)]
    assert got and got[0]["event"] == "confirmation.window"
    assert got[0]["state"] == "closed" and got[0]["reason"] == "session_replaced"


def test_a_new_turn_waits_for_a_call_already_past_its_check(engine):
    """Whoever wins the lock wins: advance_turn blocks until the in-flight patch commits."""
    with engine.begin() as c:
        seed.reset(c)
        sessions.open_session(c, "T-17", "s1")
    patcher = engine.connect()
    tx = patcher.begin()
    r = tools.apply_draft_patch(patcher, "T-17", "WO-4412", ApplyDraftPatch(
        ctx=session_ctx("s1", 0), add=[DraftLine(part_id="PT-01", qty=1)]), PgFences(patcher))
    assert r.ok
    done = threading.Event()

    def barge_in():
        with engine.begin() as c:
            sessions.advance_turn(c, "s1")
        done.set()

    t = threading.Thread(target=barge_in)
    t.start()
    time.sleep(0.5)
    assert not done.is_set()  # blocked by the patch's shared lock on the session row
    tx.commit()
    patcher.close()
    t.join(5)
    assert done.is_set()
