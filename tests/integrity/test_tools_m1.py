"""M1 tools on a real Postgres: get_job_context, resolve_part, apply_draft_patch."""
import json

import psycopg
import pytest
from sqlalchemy import text

from services.core.db import seed
from services.core.domain import tools
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftBody,
    DraftLine,
    ErrorCode,
    ResolvePart,
    ToolContext,
    ToolError,
    canonical_hash,
)
from services.core.domain.fences import InMemoryFences

pytestmark = pytest.mark.integrity
WO = "WO-4412"


@pytest.fixture()
def fences():
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    return f


def ctx(draft_id=None, version=None, session="s1", turn=0):
    return ToolContext(session_id=session, turn_id=turn, draft_id=draft_id, expected_version=version)


def patch(conn, fences, actor="T-17", wo=WO, **kw):
    c = ctx(kw.pop("draft_id", None), kw.pop("version", None), kw.pop("session", "s1"),
            kw.pop("turn", 0))
    return tools.apply_draft_patch(conn, actor, wo, ApplyDraftPatch(ctx=c, **kw), fences)


def first_draft(conn, fences):
    r = patch(conn, fences, add=[DraftLine(part_id="RF-410A", qty=3000),
                                 DraftLine(part_id="EV-01", qty=1),
                                 DraftLine(part_id="PT-01", qty=1)])
    assert r.ok
    return r


def one(conn, sql, **p):
    return conn.execute(text(sql), p).one()


# ---- get_job_context --------------------------------------------------------

def test_job_context_for_assigned_technician(conn):
    r = tools.get_job_context(conn, "T-17", WO)
    assert r.ok and r.serial_no == "VRF-02" and r.contract_id == "C7"
    assert r.tech_cap_paise == 300000 and r.client_preapproval_cap_paise == 800000
    cov = {c.part_id: c.covered for c in r.coverage}
    assert cov["RF-410A"] is False and cov["PT-01"] is True
    stock = {(s.warehouse_id, s.part_id): s.available for s in r.stock}
    assert stock[("V-17", "RF-410A")] == 5000 and stock[("DEPOT-MADHAPUR", "PT-01")] == 1
    assert r.phase == "IDLE" and r.draft_id is None
    assert "apply_draft_patch" in r.allowed_tools and "prepare_confirmation" not in r.allowed_tools


def test_job_context_hides_other_technicians_jobs(conn):
    r = tools.get_job_context(conn, "T-22", WO)
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED


def test_job_context_unknown_job_looks_the_same_as_not_assigned(conn):
    r = tools.get_job_context(conn, "T-17", "WO-0000")
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED


def test_manager_can_read_any_job(conn):
    assert tools.get_job_context(conn, "M-03", WO).ok


def test_job_context_reports_open_draft_and_phase(conn, fences):
    d = first_draft(conn, fences)
    r = tools.get_job_context(conn, "T-17", WO)
    assert r.draft_id == d.draft_id and r.draft_version == 1 and r.phase == "DRAFTING"


# ---- resolve_part -----------------------------------------------------------

@pytest.mark.parametrize("spoken,part", [
    ("gas", "RF-410A"), ("  GAS!  ", "RF-410A"), ("410 gas", "RF-410A"), ("R410A", "RF-410A"),
    ("pressure sensor", "PT-01"), ("Pressure   Wala Sensor", "PT-01"),
    ("valve", "EV-01"), ("EEV", "EV-01"), ("PT-01", "PT-01"), ("expansion valve", "EV-01"),
])
def test_resolve_exact_names(conn, spoken, part):
    r = tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name=spoken), serial_no="VRF-02")
    assert r.status == "resolved" and [c.part_id for c in r.candidates] == [part]


def test_resolve_loose_name_is_a_question_not_a_guess(conn):
    r = tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name="sensor"))
    assert r.status == "ambiguous"
    assert {c.part_id for c in r.candidates} == {"PT-01", "PT-S", "PT-D"}


def test_resolve_unknown_and_empty(conn):
    assert tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name="compressor")).status == "unknown"
    assert tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name=" ?! ")).status == "unknown"


# ---- apply_draft_patch: create and correct ----------------------------------

def test_first_patch_creates_version_1_with_the_canonical_hash(conn, fences):
    r = first_draft(conn, fences)
    row = one(conn, "SELECT canonical_hash, body FROM drafts WHERE id = CAST(:d AS uuid)",
              d=r.draft_id)
    assert r.version == 1 and r.changed
    assert r.canonical_hash == row[0] == canonical_hash(DraftBody.model_validate(row[1]))
    assert one(conn, "SELECT count(*) FROM draft_versions WHERE draft_id = CAST(:d AS uuid)",
               d=r.draft_id)[0] == 1
    assert one(conn, "SELECT count(*) FROM audit_log WHERE action = 'draft.patched'")[0] == 1


def test_hero_corrections_bump_the_version_each_time(conn, fences):
    v1 = first_draft(conn, fences)
    v2 = patch(conn, fences, draft_id=v1.draft_id, version=1, remove_part_ids=["EV-01"])
    v3 = patch(conn, fences, draft_id=v1.draft_id, version=2, set_qty={"RF-410A": 2500})
    assert (v2.version, v3.version) == (2, 3)
    assert len({v1.canonical_hash, v2.canonical_hash, v3.canonical_hash}) == 3
    assert {p.part_id: p.qty for p in v3.lines} == {"RF-410A": 2500, "PT-01": 1}
    assert one(conn, "SELECT count(*) FROM draft_versions WHERE draft_id = CAST(:d AS uuid)",
               d=v1.draft_id)[0] == 3


def test_changing_the_stock_source_is_a_new_version(conn, fences):
    v1 = first_draft(conn, fences)
    v2 = patch(conn, fences, draft_id=v1.draft_id, version=1, remove_part_ids=["PT-01"])
    v3 = patch(conn, fences, draft_id=v1.draft_id, version=2,
               add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    assert v3.version == 3 and v3.canonical_hash != v1.canonical_hash != v2.canonical_hash


def test_notes_only_patch_keeps_the_version_and_approval(conn, fences):
    v1 = first_draft(conn, fences)
    conn.execute(text("INSERT INTO approvals (draft_id, version, canonical_hash, manager_id, decision)"
                      " VALUES (CAST(:d AS uuid), 1, :h, 'M-03', 'approved')"),
                 {"d": v1.draft_id, "h": v1.canonical_hash})
    r = patch(conn, fences, draft_id=v1.draft_id, version=1, notes="recurring fault")
    assert not r.changed and r.version == 1 and r.phase == "APPROVED"
    assert one(conn, "SELECT superseded FROM approvals")[0] is False
    assert one(conn, "SELECT body->>'notes' FROM drafts WHERE id = CAST(:d AS uuid)",
               d=v1.draft_id)[0] == "recurring fault"


def test_material_patch_supersedes_approval_and_closes_window(conn, fences):
    v1 = first_draft(conn, fences)
    conn.execute(text("INSERT INTO approvals (draft_id, version, canonical_hash, manager_id, decision)"
                      " VALUES (CAST(:d AS uuid), 1, :h, 'M-03', 'approved')"),
                 {"d": v1.draft_id, "h": v1.canonical_hash})
    conn.execute(text("INSERT INTO confirmations (draft_id, version, canonical_hash, readback_text)"
                      " VALUES (CAST(:d AS uuid), 1, :h, 'read back')"),
                 {"d": v1.draft_id, "h": v1.canonical_hash})
    r = patch(conn, fences, draft_id=v1.draft_id, version=1, set_qty={"RF-410A": 2000})
    assert r.changed and r.superseded_approvals == 1 and r.phase == "DRAFTING"
    assert one(conn, "SELECT superseded FROM approvals")[0] is True
    assert one(conn, "SELECT closed FROM confirmations")[0] is True


# ---- apply_draft_patch: rejections (state must not change) ------------------

def versions(conn):
    return one(conn, "SELECT count(*) FROM draft_versions")[0]


def test_stale_version_is_rejected_not_fixed_up(conn, fences):
    v1 = first_draft(conn, fences)
    r = patch(conn, fences, draft_id=v1.draft_id, version=7, set_qty={"RF-410A": 2000})
    assert isinstance(r, ToolError) and r.code is ErrorCode.STALE_VERSION and r.current_version == 1
    assert versions(conn) == 1


def test_creating_a_second_draft_without_its_id_is_stale(conn, fences):
    first_draft(conn, fences)
    r = patch(conn, fences, add=[DraftLine(part_id="RF-410A", qty=1000)])
    assert isinstance(r, ToolError) and r.code is ErrorCode.STALE_VERSION and r.current_version == 1


def test_stale_session_and_stale_turn(conn, fences):
    assert patch(conn, fences, session="old", add=[DraftLine(part_id="PT-01", qty=1)]).code \
        is ErrorCode.STALE_SESSION
    fences.advance_turn("s1")
    assert patch(conn, fences, turn=0, add=[DraftLine(part_id="PT-01", qty=1)]).code \
        is ErrorCode.STALE_TURN
    assert one(conn, "SELECT count(*) FROM drafts WHERE work_order_id = 'WO-4412'")[0] == 0


@pytest.mark.parametrize("line,code", [
    (DraftLine(part_id="RF-410A", qty=7000), ErrorCode.QTY_OUT_OF_RANGE),   # above the 6,000 g bound
    (DraftLine(part_id="PT-01", qty=5), ErrorCode.QTY_OUT_OF_RANGE),
    (DraftLine(part_id="NOPE", qty=1), ErrorCode.UNKNOWN_PART),
])
def test_bad_lines_are_rejected(conn, fences, line, code):
    r = patch(conn, fences, add=[line])
    assert isinstance(r, ToolError) and r.code is code
    assert one(conn, "SELECT count(*) FROM drafts")[0] == 1  # only the seeded history draft


def test_set_qty_out_of_range_is_rejected(conn, fences):
    v1 = first_draft(conn, fences)
    r = patch(conn, fences, draft_id=v1.draft_id, version=1, set_qty={"RF-410A": 0})
    assert isinstance(r, ToolError) and r.code is ErrorCode.QTY_OUT_OF_RANGE


def test_duplicate_unknown_line_and_unknown_source(conn, fences):
    v1 = first_draft(conn, fences)
    kw = {"draft_id": v1.draft_id, "version": 1}
    assert patch(conn, fences, add=[DraftLine(part_id="PT-01", qty=1)], **kw).code is ErrorCode.DUPLICATE_LINE
    assert patch(conn, fences, remove_part_ids=["PT-D"], **kw).code is ErrorCode.UNKNOWN_LINE
    assert patch(conn, fences, set_qty={"PT-D": 1}, **kw).code is ErrorCode.UNKNOWN_LINE
    r = patch(conn, fences, remove_part_ids=["PT-01"], **kw)
    assert r.ok
    bad = patch(conn, fences, draft_id=v1.draft_id, version=2,
                add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="NOWHERE")])
    assert isinstance(bad, ToolError) and bad.code is ErrorCode.UNKNOWN_WAREHOUSE


def test_only_the_assigned_technician_can_patch(conn, fences):
    fences.open_session("T-22", "s2")
    r = tools.apply_draft_patch(conn, "T-22", WO, ApplyDraftPatch(
        ctx=ctx(session="s2"), add=[DraftLine(part_id="PT-01", qty=1)]), fences)
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED
    fences.open_session("M-03", "s3")
    r = tools.apply_draft_patch(conn, "M-03", WO, ApplyDraftPatch(
        ctx=ctx(session="s3"), add=[DraftLine(part_id="PT-01", qty=1)]), fences)
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED


def test_committed_draft_cannot_be_patched(conn, fences):
    v1 = first_draft(conn, fences)
    conn.execute(text("UPDATE drafts SET status = 'committed' WHERE id = CAST(:d AS uuid)"),
                 {"d": v1.draft_id})
    r = patch(conn, fences, draft_id=v1.draft_id, version=1, set_qty={"RF-410A": 2000})
    assert isinstance(r, ToolError) and r.code is ErrorCode.ILLEGAL_STATE
    assert r.phase == "COMMITTED" and "apply_draft_patch" not in r.allowed_tools


def test_draft_of_another_job_is_refused(conn, fences):
    v1 = first_draft(conn, fences)
    r = patch(conn, fences, wo="WO-4420", draft_id=v1.draft_id, version=1,
              set_qty={"RF-410A": 2000})
    assert isinstance(r, ToolError) and r.code is ErrorCode.ILLEGAL_STATE


# ---- events -----------------------------------------------------------------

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


# ---- concurrency ------------------------------------------------------------

def test_two_sessions_creating_a_draft_at_once_make_exactly_one(engine):
    """Both calls lock the work order first, so the second one sees the first one's draft."""
    import threading

    with engine.begin() as c:
        seed.reset(c)
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    results, start = [], threading.Barrier(2)

    def worker():
        start.wait()
        with engine.begin() as c:
            results.append(patch(c, f, add=[DraftLine(part_id="PT-01", qty=1)]))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    ok = [r for r in results if getattr(r, "ok", False) and not isinstance(r, ToolError)]
    stale = [r for r in results if isinstance(r, ToolError)]
    assert len(ok) == 1 and len(stale) == 1 and stale[0].code is ErrorCode.STALE_VERSION
    with engine.connect() as c:
        assert one(c, "SELECT count(*) FROM drafts WHERE work_order_id = 'WO-4412'")[0] == 1


# ---- server pricing: the model never decides money ---------------------------

def lines_by_part(result):
    return {ln.part_id: ln for ln in result.lines}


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


def approve(conn, draft):
    conn.execute(text("INSERT INTO approvals (draft_id, version, canonical_hash, manager_id,"
                      " decision) VALUES (CAST(:d AS uuid), :v, :h, 'M-03', 'approved')"),
                 {"d": draft.draft_id, "v": draft.version, "h": draft.canonical_hash})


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
