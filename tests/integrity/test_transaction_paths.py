"""The two paths through authorisation, end to end on real Postgres (docs/transaction-flow.md)."""
import pytest
from sqlalchemy import text

from services.core.db.repo import sessions
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit
from services.core.workflows import tools as wf
from tests.integrity.helpers import ctx, patch


def _turn(conn):
    return sessions.advance_turn(conn, "s1")


def _validate(conn, d):
    return wf.validate_draft(conn, "T-17", "WO-4412", ValidateDraft(
        ctx=ctx(d.draft_id, d.version, turn=_turn(conn))), sessions.PgFences(conn))


def _prepare(conn, d):
    return wf.prepare_confirmation(conn, "T-17", "WO-4412", PrepareConfirmation(
        ctx=ctx(d.draft_id, d.version, turn=_turn(conn))), sessions.PgFences(conn))


def _request(conn, d):
    return wf.request_approval(conn, "T-17", "WO-4412", RequestApproval(
        ctx=ctx(d.draft_id, d.version, turn=_turn(conn))), sessions.PgFences(conn))


def _tap(engine, d, reply):
    with engine.begin() as conn:
        nonce = conn.execute(text("SELECT nonce FROM confirmations WHERE closed = false")).scalar()
        turn = _turn(conn)
    return commit.confirm_and_commit(engine.begin, "T-17", ConfirmRequest(
        draft_id=d.draft_id, version=d.version, hash=reply.canonical_hash, nonce=nonce,
        channel="tap", session_id="s1", turn=turn))


@pytest.fixture()
def start(engine):
    from services.core.db import seed
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return engine


def test_covered_under_cap_request_commits_with_no_manager_at_all(start):
    with start.begin() as conn:
        d = patch(conn, sessions.PgFences(conn), turn=_turn(conn),
                  add=[DraftLine(part_id="RF-410A", qty=500, warehouse_id="V-17")])
        assert d.ok and not _validate(conn, d).needs_manager
        refused = _request(conn, d)
        assert isinstance(refused, ToolError) and refused.code == ErrorCode.ILLEGAL_STATE
        reply = _prepare(conn, d)
    done = _tap(start, d, reply)
    assert not isinstance(done, ToolError), done
    with start.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM approvals")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM outbox")).scalar() >= 1


def test_a_draft_that_needs_a_manager_cannot_be_read_back_until_it_is_approved(start):
    with start.begin() as conn:
        d = patch(conn, sessions.PgFences(conn), turn=_turn(conn), add=[
            DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
        assert _validate(conn, d).needs_manager
        blocked = _prepare(conn, d)
        assert isinstance(blocked, ToolError) and blocked.code == ErrorCode.APPROVAL_REQUIRED
        assert _request(conn, d).ok


def test_rejection_then_a_corrected_version_asks_again_and_the_old_decision_stays_dead(start):
    with start.begin() as conn:
        d = patch(conn, sessions.PgFences(conn), turn=_turn(conn), add=[
            DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
        _validate(conn, d)
        assert _request(conn, d).ok
        no = approvals.decide(conn, "M-03", d.draft_id, ApprovalDecisionRequest(
            version=d.version, hash=d.canonical_hash, decision="rejected"))
        assert not isinstance(no, ToolError), no
        assert isinstance(_prepare(conn, d), ToolError)  # a rejected version is never read back
        again = patch(conn, sessions.PgFences(conn), draft_id=d.draft_id, version=d.version,
                      turn=_turn(conn), set_qty={"RF-410A": 1500})
        assert again.ok and again.version == d.version + 1
        _validate(conn, again)
        assert _request(conn, again).ok  # a fresh request for the new version
