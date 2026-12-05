"""The dashboard demo seed is deterministic and idempotent, and leaves the hero fixture alone."""
import pytest
from sqlalchemy import func, select, text

from services.core.db import seed, seed_dashboard
from services.core.db import tables as t

pytestmark = pytest.mark.integrity


def snapshot(conn):
    counts = {table.name: conn.execute(select(func.count()).select_from(table)).scalar_one()
              for table in t.metadata.sorted_tables}
    # The older fixture row (WO-4301) takes a random database id, so only the new ids are compared.
    drafts = sorted((r.work_order_id, r.canonical_hash, r.status, r.version,
                     "" if r.work_order_id == "WO-4301" else str(r.id))
                    for r in conn.execute(select(t.drafts)))
    approvals = sorted((str(r.draft_id), r.version, r.decision, r.superseded, r.manager_id)
                       for r in conn.execute(select(t.approvals)))
    orders = sorted(conn.execute(select(t.work_orders.c.id, t.work_orders.c.status,
                                        t.work_orders.c.assigned_to)).all())
    sessions = sorted(conn.execute(select(t.live_sessions.c.id, t.live_sessions.c.epoch,
                                          t.live_sessions.c.closed_at.is_(None))).all())
    return counts, drafts, approvals, orders, sessions


def test_two_runs_give_the_same_rows(engine):
    with engine.begin() as c:
        seed_dashboard.reset_demo(c)
        first = snapshot(c)
        seed_dashboard.reset_demo(c)
        second = snapshot(c)
    assert first == second
    counts = first[0]
    assert counts["work_orders"] >= 30 and counts["outbox"] >= 35 and counts["approvals"] >= 20
    assert counts["live_sessions"] == 30 and counts["usage_meter"] == 0


def test_load_twice_changes_nothing(engine):
    with engine.begin() as c:
        seed_dashboard.reset_demo(c)
        before = snapshot(c)
        assert seed_dashboard.load(c) is False
        assert snapshot(c) == before


def test_plain_reset_is_unchanged_and_hero_fixture_survives(engine):
    with engine.begin() as c:
        seed.reset(c)
        assert snapshot(c)[0]["work_orders"] == 3
        seed_dashboard.reset_demo(c)
        row = c.execute(text("SELECT assigned_to, status, tech_cap_paise FROM work_orders"
                             " WHERE id = 'WO-4412'")).one()
        assert tuple(row) == ("T-17", "open", 300000)
        stock = dict(c.execute(text(
            "SELECT warehouse_id || '/' || part_id, on_hand FROM inventory"
            " WHERE (warehouse_id, part_id) IN (('V-17','RF-410A'),('V-17','PT-01'),"
            "('DEPOT-MADHAPUR','PT-01'))")).all())
        assert stock == {"V-17/RF-410A": 5000, "V-17/PT-01": 0, "DEPOT-MADHAPUR/PT-01": 1}
        history = c.execute(text("SELECT count(*) FROM operation_lines WHERE part_id = 'PT-01'"
                                 " AND operation_id LIKE 'OP-WO-4%'")).scalar_one()
        assert history == 1  # only the hero history row, so rule R06 still finds one repair


def test_synthetic_only(engine):
    with engine.begin() as c:
        seed_dashboard.reset_demo(c)
        emails = c.execute(select(t.users.c.email)).scalars().all()
        phones = c.execute(select(t.users.c.phone)).scalars().all()
        clients = c.execute(select(t.clients.c.name)).scalars().all()
    assert all(e.endswith("@coolserv.demo") for e in emails)
    assert all(p.startswith("+91 00000 ") for p in phones)
    assert all(n.endswith("(demo)") for n in clients)
