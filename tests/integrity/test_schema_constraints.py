"""Migration 0002 constraints: sessions, confirmation windows, aliases."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.integrity.helpers import new_draft

pytestmark = pytest.mark.integrity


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
