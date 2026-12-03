"""Real PostgreSQL save-path tests for M3 cancellation (T12, T21, fences, ledger)."""

import pytest
from sqlalchemy import select, update

from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import (
    cancellation_allocations,
    cancellation_fyis,
    confirmations,
    inventory,
    outbox,
    parts,
    reservation_lines,
)
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    ProposeCancellation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, commit, confirmation, status, tools, validation
from tests.integrity.helpers import ctx, patch

pytestmark = pytest.mark.integrity


@pytest.fixture()
def saved_engine(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    return engine


def _authorise_hero(engine, *, gas_qty=2000, include_sensor=True):
    with engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        lines = [DraftLine(part_id="RF-410A", qty=gas_qty, warehouse_id="V-17")]
        if include_sensor:
            lines.append(DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"))
        draft = patch(conn, PgFences(conn), add=lines)
        assert draft.ok
        ev = tools.validate_draft(
            conn, "T-17", "WO-4412", ValidateDraft(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert ev.needs_manager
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
        assert not isinstance(dec, ToolError), dec
        prep = tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert prep.ok
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == draft.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        assert confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))["ok"]
        turn = sessions.advance_turn(conn, "s1")

    reply = commit.confirm_and_commit(
        engine.begin,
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
    assert not isinstance(reply, ToolError), reply
    return reply.receipt.operation_id, draft.draft_id, draft.version


def _commit_cancel(engine, op_id, wo_version, draft_id, draft_version, part_ids, quantities=None):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        prop = tools.propose_cancellation(
            conn,
            "T-17",
            "WO-4412",
            ProposeCancellation(
                ctx=ctx(draft_id, draft_version, turn=turn),
                original_operation_id=op_id,
                expected_work_order_version=wo_version,
                part_ids=part_ids,
                quantities=quantities,
            ),
            PgFences(conn),
        )
        assert not isinstance(prop, ToolError), prop
        val = tools.validate_draft(
            conn,
            "T-17",
            "WO-4412",
            ValidateDraft(ctx=ctx(prop.draft_id, prop.version, turn=turn)),
            PgFences(conn),
        )
        assert val.ok and not val.needs_manager
        prep = tools.prepare_confirmation(
            conn,
            "T-17",
            "WO-4412",
            PrepareConfirmation(ctx=ctx(prop.draft_id, prop.version, turn=turn)),
            PgFences(conn),
        )
        assert prep.ok
        assert "cancel" in prep.readback_text.lower()
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == prop.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        assert confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))["ok"]
        confirm_turn = sessions.advance_turn(conn, "s1")

    return prop, win, commit.confirm_and_commit(
        engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=prop.draft_id,
            version=prop.version,
            nonce=win["nonce"],
            channel="voice",
            session_id="s1",
            turn=confirm_turn,
        ),
    )


def test_t12_full_gas_cancellation_retains_sensor_and_leaves_on_hand_unchanged(saved_engine):
    op_id, auth_draft_id, auth_version = _authorise_hero(saved_engine, gas_qty=2000)

    with saved_engine.begin() as conn:
        job = tools.get_job_context(conn, "T-17", "WO-4412")
        assert job.work_order_version == 2
        assert job.source_operation_id == op_id
        assert job.estimate_paise == 640000
        assert len(job.reservation_lines) == 2

    prop, win, reply = _commit_cancel(
        saved_engine, op_id, 2, auth_draft_id, auth_version, ["RF-410A"]
    )
    assert not isinstance(reply, ToolError), reply
    assert reply.outcome == "LINES_CANCELLED"
    assert reply.receipt.original_operation_id == op_id
    assert reply.receipt.released_paise == 640000
    assert reply.receipt.remaining_total_paise == 0

    with saved_engine.begin() as conn:
        van = conn.execute(
            select(inventory.c.on_hand, inventory.c.reserved).where(
                inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
            )
        ).one()
        assert van.on_hand == 5000 and van.reserved == 0
        depot = conn.execute(
            select(inventory.c.on_hand, inventory.c.reserved).where(
                inventory.c.warehouse_id == "DEPOT-MADHAPUR", inventory.c.part_id == "PT-01"
            )
        ).one()
        assert depot.on_hand == 1 and depot.reserved == 1

        wo = store.get_work_order(conn, "WO-4412")
        assert wo is not None and wo.version == 3
        allocs = conn.execute(
            select(cancellation_allocations).where(
                cancellation_allocations.c.operation_id == reply.receipt.operation_id
            )
        ).mappings().all()
        assert len(allocs) == 1 and allocs[0]["qty"] == 2000 and allocs[0]["physical_release_qty"] == 2000

        fyi = conn.execute(
            select(cancellation_fyis).where(
                cancellation_fyis.c.operation_id == reply.receipt.operation_id
            )
        ).mappings().one()
        assert fyi["original_manager_id"] == "M-03"
        assert fyi["released_paise"] == 640000
        assert fyi["remaining_total_paise"] == 0

        pending = status.pending(conn, "M-03")
        assert len(pending.cancellations) == 1
        assert pending.cancellations[0].operation_id == reply.receipt.operation_id

        ob = conn.execute(
            select(outbox).where(outbox.c.event_id == f"{reply.receipt.operation_id}:cancel")
        ).mappings().one()
        assert ob["seq"] == 2
        assert ob["payload"]["schema"] == 2
        assert ob["payload"]["releases"][0]["expected_qty"] == 2000
        assert ob["payload"]["releases"][0]["remaining_qty"] == 0

        snap = validation.snapshot(conn, wo)
        assert snap.committed_paise == 0


def test_t21_partial_cancellation_retry_and_over_release_blocked(saved_engine):
    op_id, auth_draft_id, auth_version = _authorise_hero(saved_engine, gas_qty=2500)

    prop1, win1, reply1 = _commit_cancel(
        saved_engine,
        op_id,
        2,
        auth_draft_id,
        auth_version,
        ["RF-410A"],
        quantities={"RF-410A": 1500},
    )
    assert not isinstance(reply1, ToolError), reply1
    assert reply1.receipt.released_paise == 480000
    assert reply1.receipt.remaining_total_paise == 320000

    # Exact retry returns the same receipt without double release.
    retry = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=prop1.draft_id,
            version=prop1.version,
            nonce=win1["nonce"],
            channel="voice",
            session_id="s1",
            turn=win1["turn"] + 1,
        ),
    )
    assert not isinstance(retry, ToolError), retry
    assert retry.replayed is True
    assert retry.receipt.operation_id == reply1.receipt.operation_id

    # Over-release against remaining 1000 g is rejected.
    with saved_engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        over = tools.propose_cancellation(
            conn,
            "T-17",
            "WO-4412",
            ProposeCancellation(
                ctx=ctx(prop1.draft_id, prop1.version, turn=turn),
                original_operation_id=op_id,
                expected_work_order_version=3,
                part_ids=["RF-410A"],
                quantities={"RF-410A": 1200},
            ),
            PgFences(conn),
        )
        assert isinstance(over, ToolError) and over.code == ErrorCode.OVER_RELEASE

    # Second partial cancellation of remaining 1000 g succeeds and chains prior_cancellation_event_id.
    prop2, _, reply2 = _commit_cancel(
        saved_engine,
        op_id,
        3,
        prop1.draft_id,
        prop1.version,
        ["RF-410A"],
        quantities={"RF-410A": 1000},
    )
    assert not isinstance(reply2, ToolError), reply2
    assert reply2.receipt.remaining_total_paise == 0
    with saved_engine.begin() as conn:
        ob2 = conn.execute(
            select(outbox).where(outbox.c.event_id == f"{reply2.receipt.operation_id}:cancel")
        ).mappings().one()
        assert ob2["payload"]["prior_cancellation_event_id"] == f"{reply1.receipt.operation_id}:cancel"


def test_immutable_original_pricing_and_dispatched_guard(saved_engine):
    op_id, auth_draft_id, auth_version = _authorise_hero(saved_engine, gas_qty=2000)

    # Change catalogue price and mark 500 g as dispatched.
    with saved_engine.begin() as conn:
        conn.execute(
            update(parts).where(parts.c.id == "RF-410A").values(unit_price_paise=999)
        )
        conn.execute(
            update(reservation_lines)
            .where(
                reservation_lines.c.original_operation_id == op_id,
                reservation_lines.c.part_id == "RF-410A",
            )
            .values(dispatched_qty=500)
        )
        turn = sessions.advance_turn(conn, "s1")
        # Requesting 1600 g when only 1500 g is undispatched must fail.
        too_much = tools.propose_cancellation(
            conn,
            "T-17",
            "WO-4412",
            ProposeCancellation(
                ctx=ctx(auth_draft_id, auth_version, turn=turn),
                original_operation_id=op_id,
                expected_work_order_version=2,
                part_ids=["RF-410A"],
                quantities={"RF-410A": 1600},
            ),
            PgFences(conn),
        )
        assert isinstance(too_much, ToolError) and too_much.code == ErrorCode.OVER_RELEASE

    # Cancelling without quantity defaults to the undispatched 1500 g at original 320 paise/g.
    _, _, reply = _commit_cancel(
        saved_engine, op_id, 2, auth_draft_id, auth_version, ["RF-410A"]
    )
    assert not isinstance(reply, ToolError), reply
    assert reply.receipt.released_paise == 1500 * 320
    assert reply.receipt.remaining_total_paise == 500 * 320
