"""The server prices every line; a rate or contract change breaks an approval."""

import pytest
from sqlalchemy import text

from services.core.domain.contracts import (
    DraftLine,
)
from tests.integrity.helpers import approve, first_draft, lines_by_part, one, patch

pytestmark = pytest.mark.integrity


def test_server_sets_coverage_rate_and_amount(conn, fences):
    ln = lines_by_part(first_draft(conn, fences))
    gas, sensor, valve = ln["RF-410A"], ln["PT-01"], ln["EV-01"]
    assert (gas.coverage, gas.billable, gas.rate_paise, gas.amount_paise) == \
        ("excluded", True, 320, 3000 * 320)
    assert (sensor.coverage, sensor.billable, sensor.rate_paise, sensor.amount_paise) == \
        ("covered", False, 420000, 0)
    assert (valve.coverage, valve.billable, valve.amount_paise) == ("covered", False, 0)


def test_money_fields_sent_by_the_model_are_overwritten(conn, fences):
    r = patch(conn, fences, add=[
        DraftLine(part_id="RF-410A", qty=3000, billable=False, coverage="covered",
                  rate_paise=1, amount_paise=1),
        DraftLine(part_id="PT-01", qty=1, billable=True, coverage="excluded",
                  rate_paise=999999, amount_paise=999999),
    ])
    gas, sensor = lines_by_part(r)["RF-410A"], lines_by_part(r)["PT-01"]
    assert (gas.billable, gas.coverage, gas.rate_paise, gas.amount_paise) == \
        (True, "excluded", 320, 960000)
    assert (sensor.billable, sensor.coverage, sensor.amount_paise) == (False, "covered", 0)


def test_body_records_the_contract_that_priced_it(conn, fences):
    r = first_draft(conn, fences)
    body = one(conn, "SELECT body FROM drafts WHERE id = CAST(:d AS uuid)", d=r.draft_id)[0]
    assert body["contract_id"] == "C7" and body["rules_version"] == "v1"


def test_rate_change_after_approval_breaks_the_approval(conn, fences):
    v1 = first_draft(conn, fences)
    approve(conn, v1)
    conn.execute(text("UPDATE parts SET unit_price_paise = 400 WHERE id = 'RF-410A'"))
    r = patch(conn, fences, draft_id=v1.draft_id, version=1, notes="same lines, new rate")
    assert r.changed and r.version == 2 and r.superseded_approvals == 1
    assert lines_by_part(r)["RF-410A"].amount_paise == 3000 * 400
    assert r.canonical_hash != v1.canonical_hash


def test_contract_change_after_approval_breaks_the_approval(conn, fences):
    v1 = first_draft(conn, fences)
    approve(conn, v1)
    conn.execute(text("UPDATE contract_coverage SET covered = true WHERE part_id = 'RF-410A'"))
    r = patch(conn, fences, draft_id=v1.draft_id, version=1)
    assert r.changed and r.superseded_approvals == 1
    gas = lines_by_part(r)["RF-410A"]
    assert (gas.coverage, gas.billable, gas.amount_paise) == ("covered", False, 0)


def test_unchanged_prices_keep_the_approval(conn, fences):
    v1 = first_draft(conn, fences)
    approve(conn, v1)
    r = patch(conn, fences, draft_id=v1.draft_id, version=1)
    assert not r.changed and r.phase == "APPROVED"


def test_part_missing_from_the_contract_is_unknown_not_covered(conn, fences):
    conn.execute(text("DELETE FROM contract_coverage WHERE part_id = 'EV-01'"))
    valve = lines_by_part(first_draft(conn, fences))["EV-01"]
    assert (valve.coverage, valve.billable) == ("unknown", True)
    assert valve.amount_paise == valve.rate_paise  # charged until a rule escalates it


def test_expired_contract_covers_nothing(conn, fences):
    conn.execute(text("UPDATE contracts SET valid_to = '2026-01-02' WHERE id = 'C7'"))
    r = first_draft(conn, fences)
    assert {ln.coverage for ln in r.lines} == {"unknown"}
    body = one(conn, "SELECT body FROM drafts WHERE id = CAST(:d AS uuid)", d=r.draft_id)[0]
    assert body["contract_id"] is None
