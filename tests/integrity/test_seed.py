"""The demo fixture matches the hero scenario in the spec."""
import pytest
from sqlalchemy import text

from tests.integrity.helpers import one

pytestmark = pytest.mark.integrity


def test_seed_hero_fixture(conn):
    assert one(conn, "SELECT assigned_to, status, tech_cap_paise FROM work_orders"
                     " WHERE id = 'WO-4412'") == ("T-17", "open", 300000)
    assert one(conn, "SELECT preapproval_cap_paise FROM clients WHERE id = 'CL-01'")[0] == 800000
    assert one(conn, "SELECT unit_price_paise, max_qty FROM parts WHERE id = 'RF-410A'") == (320, 6000)
    assert one(conn, "SELECT on_hand, reserved FROM inventory"
                     " WHERE warehouse_id = 'V-17' AND part_id = 'RF-410A'") == (5000, 0)
    assert one(conn, "SELECT on_hand FROM inventory WHERE warehouse_id = 'DEPOT-MADHAPUR'"
                     " AND part_id = 'PT-01'")[0] == 1


def test_seed_coverage_refrigerant_excluded(conn):
    covered = dict(conn.execute(text(
        "SELECT part_id, covered FROM contract_coverage WHERE contract_id = 'C7'")).all())
    assert covered["PT-01"] is True and covered["EV-01"] is True
    assert covered["RF-410A"] is False


def test_seed_repair_history_19_days_ago(conn):
    days = one(conn, "SELECT extract(day FROM now() - committed_at)::int FROM operations"
                     " WHERE id = 'OP-WO-4301'")[0]
    assert days == 19
    assert one(conn, "SELECT part_id FROM operation_lines WHERE operation_id = 'OP-WO-4301'")[0] == "PT-01"


def test_reset_is_repeatable(engine):
    from services.core.db import seed
    with engine.begin() as c:
        seed.reset(c)
        seed.reset(c)
        assert one(c, "SELECT count(*) FROM work_orders")[0] == 3


def test_seed_profiles_have_a_phone_and_the_manager_a_limit(conn):
    phones = dict(conn.execute(text("SELECT id, phone FROM users")).all())
    assert set(phones) == {"T-17", "T-22", "M-03", "O-01"}
    assert all(p and p.startswith("+91 00000 ") for p in phones.values())
    assert one(conn, "SELECT approval_limit_paise FROM manager_profiles"
                     " WHERE user_id = 'M-03'")[0] == 5000000
    # Suresh has no van on purpose, so a profile shows an empty field.
    assert one(conn, "SELECT van_warehouse_id FROM technician_profiles"
                     " WHERE user_id = 'T-22'")[0] is None
