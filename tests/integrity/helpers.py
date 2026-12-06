"""Shared test helpers for the integrity tests."""
from sqlalchemy import text

from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ResolvePart,
    ToolContext,
)
from services.core.workflows import tools

WO = "WO-4412"


def ctx(draft_id=None, version=None, session="s1", turn=0):
    return ToolContext(session_id=session, turn_id=turn, draft_id=draft_id, expected_version=version)


def collect(engine, actor="T-17", wo=WO, version=None):
    """The technician taps Collected. Returns the pick-up result or its ToolError."""
    from services.core.domain.contracts import ConfirmPickup
    from services.core.workflows import tools as workflow_tools

    with engine.begin() as conn:
        if version is None:
            version = conn.execute(
                text("SELECT version FROM work_orders WHERE id = :wo"), {"wo": wo}).scalar_one()
        return workflow_tools.confirm_pickup(
            conn, actor, wo,
            ConfirmPickup(ctx=ToolContext(session_id="tap", turn_id=0),
                          expected_work_order_version=version), None)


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


def versions(conn):
    return one(conn, "SELECT count(*) FROM draft_versions")[0]


def lines_by_part(result):
    return {ln.part_id: ln for ln in result.lines}


def approve(conn, draft):
    conn.execute(text("INSERT INTO approvals (draft_id, version, canonical_hash, manager_id,"
                      " decision) VALUES (CAST(:d AS uuid), :v, :h, 'M-03', 'approved')"),
                 {"d": draft.draft_id, "v": draft.version, "h": draft.canonical_hash})


def session_ctx(session, turn=0, draft_id=None, version=None):
    return ToolContext(session_id=session, turn_id=turn, draft_id=draft_id, expected_version=version)


def new_draft(conn, user="T-17", session="s1"):
    sessions.open_session(conn, user, session)
    r = tools.apply_draft_patch(conn, user, "WO-4412", ApplyDraftPatch(
        ctx=session_ctx(session), add=[DraftLine(part_id="PT-01", qty=1)]), PgFences(conn))
    assert r.ok
    return r


def spoken(conn, name, serial):
    return tools.resolve_part(conn, ResolvePart(ctx=session_ctx("x"), spoken_name=name), serial_no=serial)
