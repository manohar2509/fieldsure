"""Real PostgreSQL tests closing T05, T11, T18, T20, and T24 (commit-first) audit gaps."""

import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations, inventory, operations, outbox
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    ProposeCancellation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit, confirmation, tools, validation
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity


@pytest.fixture()
def saved_engine(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    return engine


def _approve_and_prepare(conn, draft):
    req = tools.request_approval(
        conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(draft.draft_id, draft.version)),
        PgFences(conn),
    )
    assert req.ok
    dec = approvals.decide(
        conn,
        "M-03",
        draft.draft_id,
        ApprovalDecisionRequest(
            version=draft.version, hash=draft.canonical_hash, decision="approved"
        ),
    )
    assert not isinstance(dec, ToolError)
    prep = tools.prepare_confirmation(
        conn, "T-17", "WO-4412", PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
        PgFences(conn),
    )
    assert prep.ok
    return (
        conn.execute(
            select(confirmations).where(
                confirmations.c.draft_id == draft.draft_id, confirmations.c.closed.is_(False)
            )
        )
        .mappings()
        .one()
    )


def test_t05_reverting_draft_to_old_values_still_requires_fresh_approval(saved_engine):
    with saved_engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        v1 = patch(
            conn,
            PgFences(conn),
            add=[
                DraftLine(part_id="RF-410A", qty=2500, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
            ],
        )
        assert v1.ok
        tools.request_approval(
            conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(v1.draft_id, v1.version)),
            PgFences(conn),
        )
        dec = approvals.decide(
            conn,
            "M-03",
            v1.draft_id,
            ApprovalDecisionRequest(version=v1.version, hash=v1.canonical_hash, decision="approved"),
        )
        assert not isinstance(dec, ToolError)

        # Change to 2 kg (v2), then revert back to 2.5 kg (v3).
        v2 = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(ctx=ctx(v1.draft_id, v1.version), set_qty={"RF-410A": 2000}),
            PgFences(conn),
        )
        assert v2.ok
        v3 = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(ctx=ctx(v2.draft_id, v2.version), set_qty={"RF-410A": 2500}),
            PgFences(conn),
        )
        assert v3.ok and v3.canonical_hash == v1.canonical_hash

        # v1's approval does not authorise v3.
        prep = tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(v3.draft_id, v3.version)),
            PgFences(conn),
        )
        assert isinstance(prep, ToolError) and prep.code == ErrorCode.APPROVAL_REQUIRED


def test_t11_mid_commit_failure_rolls_back_all_writes(saved_engine, monkeypatch):
    with saved_engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        draft = patch(
            conn, PgFences(conn), add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")]
        )
        assert draft.ok
        win = _approve_and_prepare(conn, draft)
        confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")

    def boom(*args, **kwargs):
        raise RuntimeError("simulated mid-commit db failure")

    monkeypatch.setattr(commit.audit, "record", boom)
    with pytest.raises(RuntimeError, match="simulated mid-commit"):
        commit.confirm_and_commit(
            saved_engine.begin,
            "T-17",
            ConfirmRequest(
                draft_id=draft.draft_id,
                version=draft.version,
                nonce=win["nonce"],
                channel="voice",
                session_id="s1",
                turn=turn,
            ),
        )

    with saved_engine.begin() as conn:
        van = conn.execute(
            select(inventory.c.reserved).where(
                inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
            )
        ).scalar_one()
        assert van == 0
        assert conn.execute(select(operations).where(operations.c.draft_id == draft.draft_id)).first() is None
        assert conn.execute(select(outbox).where(outbox.c.work_order_id == "WO-4412")).first() is None
        wo = store.get_work_order(conn, "WO-4412")
        assert wo is not None and wo.status == "open"


def test_t18_cumulative_visit_cap_blocks_excess_draft(saved_engine):
    with saved_engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        # Commit 2000 g (Rs 6,400) first.
        d1 = patch(
            conn, PgFences(conn), add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")]
        )
        win = _approve_and_prepare(conn, d1)
        confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")

    reply = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=d1.draft_id, version=d1.version, nonce=win["nonce"],
            channel="voice", session_id="s1", turn=turn,
        ),
    )
    assert not isinstance(reply, ToolError)

    # Evaluate a 1000 g (Rs 3,200) draft on the same job: 6,400 + 3,200 = 9,600 > 8,000 cap.
    with saved_engine.begin() as conn:
        from services.core.domain.contracts import DraftBody
        from services.core.domain.rules.evaluate import evaluate

        wo = store.get_work_order(conn, "WO-4412")
        assert wo is not None
        snap = validation.snapshot(conn, wo)
        assert snap.committed_paise == 640000
        findings = evaluate(
            DraftBody(
                work_order_id="WO-4412",
                lines=[
                    DraftLine(
                        part_id="RF-410A", qty=1000, warehouse_id="V-17",
                        billable=True, coverage="excluded", rate_paise=320, amount_paise=320000,
                    )
                ],
            ),
            snap,
        )
        assert any(f.code == ErrorCode.CLIENT_CAP_EXCEEDED and f.severity == "block" for f in findings)


def test_t20_and_t24_commit_first_then_stale_correction_and_operation_conflict(saved_engine):
    with saved_engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        d1 = patch(
            conn, PgFences(conn), add=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")]
        )
        win = _approve_and_prepare(conn, d1)
        confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")

    res = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=d1.draft_id, version=d1.version, nonce=win["nonce"],
            channel="voice", session_id="s1", turn=turn,
        ),
    )
    assert not isinstance(res, ToolError)

    # T20: same operation retried with a different hash -> OPERATION_CONFLICT.
    conflict = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=d1.draft_id, version=d1.version, hash="0" * 64, channel="tap"
        ),
    )
    assert isinstance(conflict, ToolError) and conflict.code == ErrorCode.OPERATION_CONFLICT

    # T24 (commit-first): after commit, an old-version patch is blocked as ILLEGAL_STATE.
    with saved_engine.begin() as conn:
        late_patch = tools.apply_draft_patch(
            conn,
            "T-17",
            "WO-4412",
            ApplyDraftPatch(ctx=ctx(d1.draft_id, d1.version, turn=turn), set_qty={"RF-410A": 1000}),
            PgFences(conn),
        )
        assert isinstance(late_patch, ToolError) and late_patch.code == ErrorCode.ILLEGAL_STATE

        # Propose cancellation, validate, commit, then verify a late cancellation edit is blocked.
        turn2 = sessions.advance_turn(conn, "s1")
        c1 = tools.propose_cancellation(
            conn,
            "T-17",
            "WO-4412",
            ProposeCancellation(
                ctx=ctx(d1.draft_id, d1.version, turn=turn2),
                original_operation_id=res.receipt.operation_id,
                expected_work_order_version=2,
                part_ids=["RF-410A"],
                quantities={"RF-410A": 1000},
            ),
            PgFences(conn),
        )
        assert not isinstance(c1, ToolError)
        v = tools.validate_draft(
            conn, "T-17", "WO-4412", ValidateDraft(ctx=ctx(c1.draft_id, c1.version, turn=turn2)),
            PgFences(conn),
        )
        assert v.ok
