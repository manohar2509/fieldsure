"""Migration 0002: live sessions and fences, confirmation binding, parts per asset."""
import json
import threading
import time

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from services.core.db import seed
from services.core.domain import sessions, tools
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    ResolvePart,
    ToolContext,
    ToolError,
)
from services.core.domain.fences import check_fences
from services.core.domain.sessions import PgFences

pytestmark = pytest.mark.integrity


def one(conn, sql, **p):
    return conn.execute(text(sql), p).one()


def ctx(session, turn=0, draft_id=None, version=None):
    return ToolContext(session_id=session, turn_id=turn, draft_id=draft_id, expected_version=version)


def new_draft(conn, user="T-17", session="s1"):
    sessions.open_session(conn, user, session)
    r = tools.apply_draft_patch(conn, user, "WO-4412", ApplyDraftPatch(
        ctx=ctx(session), add=[DraftLine(part_id="PT-01", qty=1)]), PgFences(conn))
    assert r.ok
    return r


# ---- schema -----------------------------------------------------------------

def test_only_one_active_session_per_user(conn):
    conn.execute(text("INSERT INTO live_sessions (id, user_id, epoch) VALUES ('a', 'T-17', 1)"))
    with pytest.raises(IntegrityError):
        conn.execute(text("INSERT INTO live_sessions (id, user_id, epoch) VALUES ('b', 'T-17', 2)"))


def test_a_closed_session_does_not_block_a_new_one_and_epochs_are_unique(conn):
    conn.execute(text("INSERT INTO live_sessions (id, user_id, epoch, closed_at)"
                      " VALUES ('a', 'T-17', 1, now())"))
    conn.execute(text("INSERT INTO live_sessions (id, user_id, epoch) VALUES ('b', 'T-17', 2)"))
    conn.execute(text("UPDATE live_sessions SET closed_at = now() WHERE id = 'b'"))
    with pytest.raises(IntegrityError):
        conn.execute(text("INSERT INTO live_sessions (id, user_id, epoch) VALUES ('c', 'T-17', 2)"))


def test_one_open_confirmation_window_per_draft(conn):
    d = new_draft(conn)
    ins = ("INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text, nonce)"
           " VALUES (CAST(:d AS uuid), 1, :h, 'x', :n)")
    conn.execute(text(ins), {"d": d.draft_id, "h": d.canonical_hash, "n": "n1"})
    with pytest.raises(IntegrityError):
        conn.execute(text(ins), {"d": d.draft_id, "h": d.canonical_hash, "n": "n2"})


def test_confirmation_nonce_is_unique(conn):
    d = new_draft(conn)
    ins = ("INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text, nonce, closed)"
           " VALUES (CAST(:d AS uuid), 1, :h, 'x', 'same', true)")
    conn.execute(text(ins), {"d": d.draft_id, "h": d.canonical_hash})
    with pytest.raises(IntegrityError):
        conn.execute(text(ins), {"d": d.draft_id, "h": d.canonical_hash})


def test_alias_can_name_several_parts_but_not_the_same_pair_twice(conn):
    names = [r[0] for r in conn.execute(text(
        "SELECT part_id FROM part_aliases WHERE alias = 'pressure sensor' ORDER BY 1"))]
    assert names == ["PT-01", "PT-D", "PT-S"]
    with pytest.raises(IntegrityError):
        conn.execute(text("INSERT INTO part_aliases VALUES ('pressure sensor', 'PT-S')"))


def test_seed_registers_parts_per_asset(conn):
    fitted = {}
    for serial, part in conn.execute(text("SELECT serial_no, part_id FROM equipment_parts")):
        fitted.setdefault(serial, set()).add(part)
    assert fitted["VRF-02"] == {"PT-01", "EV-01", "RF-410A"}
    assert fitted["VRF-05"] == {"PT-S", "PT-D", "RF-410A"}


# ---- sessions and fences ----------------------------------------------------

def test_open_session_increments_epoch_and_replaces_the_old_session(conn):
    assert sessions.open_session(conn, "T-17", "s1") == 1
    assert sessions.open_session(conn, "T-17", "s2") == 2
    f = PgFences(conn)
    assert f.active_session("T-17") == "s2"
    err = check_fences(f, "T-17", ctx("s1"))
    assert err is not None and err.code is ErrorCode.STALE_SESSION
    assert one(conn, "SELECT closed_at IS NOT NULL FROM live_sessions WHERE id = 's1'")[0] is True


def test_epochs_are_per_user(conn):
    assert sessions.open_session(conn, "T-17", "a") == 1
    assert sessions.open_session(conn, "T-22", "b") == 1


def test_advance_turn_makes_the_old_turn_stale(conn):
    sessions.open_session(conn, "T-17", "s1")
    f = PgFences(conn)
    assert check_fences(f, "T-17", ctx("s1", 0)) is None
    assert sessions.advance_turn(conn, "s1") == 1
    err = check_fences(f, "T-17", ctx("s1", 0))
    assert err is not None and err.code is ErrorCode.STALE_TURN
    assert check_fences(f, "T-17", ctx("s1", 1)) is None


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
        ctx=ctx("s1", 0, d.draft_id, 1), set_qty={"PT-01": 2}), PgFences(conn))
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
        ctx=ctx("s1", 0), add=[DraftLine(part_id="PT-01", qty=1)]), PgFences(patcher))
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


# ---- parts per asset --------------------------------------------------------

def spoken(conn, name, serial):
    return tools.resolve_part(conn, ResolvePart(ctx=ctx("x"), spoken_name=name), serial_no=serial)


def test_pressure_sensor_is_one_part_on_vrf_02_and_a_question_on_vrf_05(conn):
    one_part = spoken(conn, "pressure sensor", "VRF-02")
    assert one_part.status == "resolved" and [c.part_id for c in one_part.candidates] == ["PT-01"]
    two = spoken(conn, "pressure sensor", "VRF-05")
    assert two.status == "ambiguous" and {c.part_id for c in two.candidates} == {"PT-S", "PT-D"}


def test_a_part_not_fitted_to_the_asset_does_not_resolve(conn):
    r = spoken(conn, "expansion valve", "VRF-05")
    assert r.status == "unknown" and "not fitted" in r.message
    assert spoken(conn, "suction sensor", "VRF-02").status == "unknown"


def test_loose_name_is_limited_to_fitted_parts(conn):
    r = spoken(conn, "sensor", "VRF-02")
    assert r.status == "ambiguous" and [c.part_id for c in r.candidates] == ["PT-01"]


def test_patch_rejects_a_part_not_fitted_to_the_job_equipment(conn):
    sessions.open_session(conn, "T-17", "s1")
    f = PgFences(conn)
    r = tools.apply_draft_patch(conn, "T-17", "WO-4412", ApplyDraftPatch(
        ctx=ctx("s1"), add=[DraftLine(part_id="PT-D", qty=1)]), f)
    assert isinstance(r, ToolError) and r.code is ErrorCode.UNKNOWN_PART
    assert "not fitted" in r.message
    # The same part is accepted on the job whose equipment has it (VRF-05).
    ok = tools.apply_draft_patch(conn, "T-17", "WO-4420", ApplyDraftPatch(
        ctx=ctx("s1"), add=[DraftLine(part_id="PT-D", qty=1)]), f)
    assert ok.ok
