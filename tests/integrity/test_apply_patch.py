"""apply_draft_patch: create, correct, supersede and reject, on a real Postgres."""

import pytest
from sqlalchemy import text

from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftBody,
    DraftLine,
    ErrorCode,
    ToolError,
    canonical_hash,
)
from services.core.workflows import tools
from tests.integrity.helpers import WO, ctx, first_draft, one, patch, versions

pytestmark = pytest.mark.integrity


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


@pytest.mark.parametrize("bad_id", ["not-a-uuid", "00000000-0000-0000-0000-000000000000"])
def test_a_draft_id_that_does_not_exist_is_rejected_not_replaced_by_a_new_draft(
    conn, fences, bad_id
):
    r = patch(conn, fences, draft_id=bad_id, version=1, add=[DraftLine(part_id="PT-01", qty=1)])
    assert isinstance(r, ToolError) and r.code is ErrorCode.ILLEGAL_STATE
    assert "does not exist" in r.message
    assert one(conn, "SELECT count(*) FROM drafts WHERE work_order_id = 'WO-4412'")[0] == 0
