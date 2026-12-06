"""Real PostgreSQL tests for M4 lifecycle: completion, discrepancy, credit note, reports, reconciler."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import completions, confirmations, credit_notes, inventory, outbox
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    ProposeCompletion,
    ProposeCreditNote,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.domain.vocab import OutboxStatus
from services.core.workflows import approvals, commit, confirmation, tools
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.helpers import collect, ctx, patch

pytestmark = pytest.mark.integrity


@pytest.fixture()
def saved_engine(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    return engine


def _authorise(engine, gas_qty=2000, second_source="DEPOT-MADHAPUR", lines=None):
    """Authorise a job through the whole voice flow. `lines` replaces the default two lines."""
    with engine.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        draft = patch(
            conn,
            PgFences(conn),
            add=lines or [
                DraftLine(part_id="RF-410A", qty=gas_qty, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id=second_source),
            ],
        )
        tools.request_approval(
            conn, "T-17", "WO-4412", RequestApproval(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        approvals.decide(
            conn,
            "M-03",
            draft.draft_id,
            ApprovalDecisionRequest(
                version=draft.version, hash=draft.canonical_hash, decision="approved"
            ),
        )
        tools.prepare_confirmation(
            conn, "T-17", "WO-4412", PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == draft.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win["nonce"], 0, PgFences(conn))
        turn = sessions.advance_turn(conn, "s1")

    res = commit.confirm_and_commit(
        engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=draft.draft_id, version=draft.version, nonce=win["nonce"],
            channel="voice", session_id="s1", turn=turn,
        ),
    )
    assert not isinstance(res, ToolError)
    return res.receipt.operation_id, draft.draft_id, draft.version


def test_t25_exact_completion_issues_stock_and_invoices_without_approval(saved_engine):
    auth_op, auth_draft, auth_ver = _authorise(saved_engine, gas_qty=2000)
    assert not isinstance(collect(saved_engine), ToolError)

    with saved_engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        comp = tools.propose_completion(
            conn,
            "T-17",
            "WO-4412",
            ProposeCompletion(
                ctx=ctx(auth_draft, auth_ver, turn=turn),
                actual_lines=[
                    DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                    DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                ],
            ),
            PgFences(conn),
        )
        assert not isinstance(comp, ToolError), comp
        val = tools.validate_draft(
            conn, "T-17", "WO-4412",
            ValidateDraft(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        assert val.ok and not val.needs_manager
        tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == comp.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))
        confirm_turn = sessions.advance_turn(conn, "s1")

    reply = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=comp.draft_id, version=comp.version, nonce=win["nonce"],
            channel="voice", session_id="s1", turn=confirm_turn,
        ),
    )
    assert not isinstance(reply, ToolError), reply
    assert reply.outcome == "REPAIR_COMPLETED"

    erp = FakeErpAdapter()
    assert dispatcher.deliver(saved_engine, erp, f"{auth_op}:authorise").state == OutboxStatus.SYNCED
    assert dispatcher.deliver(saved_engine, erp, f"{auth_op}:pickup").state == OutboxStatus.SYNCED
    assert (
        dispatcher.deliver(saved_engine, erp, f"{reply.receipt.operation_id}:complete").state
        == OutboxStatus.SYNCED
    )

    with saved_engine.begin() as conn:
        van = conn.execute(
            select(inventory.c.on_hand, inventory.c.reserved).where(
                inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
            )
        ).one()
        assert van.on_hand == 3000 and van.reserved == 0
        depot = conn.execute(
            select(inventory.c.on_hand, inventory.c.reserved).where(
                inventory.c.warehouse_id == "DEPOT-MADHAPUR", inventory.c.part_id == "PT-01"
            )
        ).one()
        assert depot.on_hand == 0 and depot.reserved == 0
        comp_row = conn.execute(select(completions)).mappings().one()
        assert comp_row["discrepancy"] is None
        ob = conn.execute(
            select(outbox.c.erp_ref).where(
                outbox.c.event_id == f"{reply.receipt.operation_id}:complete"
            )
        ).scalar_one()
        refs = json.loads(ob)
        assert "stock_entry" in refs and "invoice" in refs and "visit" in refs


def test_t26_t27_t28_discrepancy_credit_note_and_service_report(saved_engine, db_url, monkeypatch):
    auth_op, auth_draft, auth_ver = _authorise(saved_engine, gas_qty=2000)
    assert not isinstance(collect(saved_engine), ToolError)

    # T26: discrepancy (used 1500 g instead of 2000 g) requires manager approval.
    with saved_engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        comp = tools.propose_completion(
            conn,
            "T-17",
            "WO-4412",
            ProposeCompletion(
                ctx=ctx(auth_draft, auth_ver, turn=turn),
                actual_lines=[
                    DraftLine(part_id="RF-410A", qty=1500, warehouse_id="V-17"),
                    DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                ],
            ),
            PgFences(conn),
        )
        assert not isinstance(comp, ToolError)
        val = tools.validate_draft(
            conn, "T-17", "WO-4412",
            ValidateDraft(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        assert val.ok and val.needs_manager
        blocked = tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        assert isinstance(blocked, ToolError) and blocked.code == ErrorCode.APPROVAL_REQUIRED

        tools.request_approval(
            conn, "T-17", "WO-4412",
            RequestApproval(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        approvals.decide(
            conn,
            "M-03",
            comp.draft_id,
            ApprovalDecisionRequest(
                version=comp.version, hash=comp.canonical_hash, decision="approved"
            ),
        )
        tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn),
        )
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == comp.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))
        confirm_turn = sessions.advance_turn(conn, "s1")

    comp_reply = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=comp.draft_id, version=comp.version, nonce=win["nonce"],
            channel="voice", session_id="s1", turn=confirm_turn,
        ),
    )
    assert not isinstance(comp_reply, ToolError), comp_reply

    # T28: credit note exceeding invoiced Rs 4,800 is rejected.
    with saved_engine.begin() as conn:
        t_cn = sessions.advance_turn(conn, "s1")
        too_big = tools.propose_credit_note(
            conn,
            "T-17",
            "WO-4412",
            ProposeCreditNote(
                ctx=ctx(comp.draft_id, comp.version, turn=t_cn),
                reason="Billing dispute",
                amount_paise=500000,
            ),
            PgFences(conn),
        )
        assert not isinstance(too_big, ToolError)
        val_big = tools.validate_draft(
            conn, "T-17", "WO-4412",
            ValidateDraft(ctx=ctx(too_big.draft_id, too_big.version, turn=t_cn)),
            PgFences(conn),
        )
        assert not val_big.ok

        # T27: valid credit note of Rs 800 (80000 paise) approved and committed.
        cn = tools.propose_credit_note(
            conn,
            "T-17",
            "WO-4412",
            ProposeCreditNote(
                ctx=ctx(too_big.draft_id, too_big.version, turn=t_cn),
                reason="Goodwill discount",
                amount_paise=80000,
            ),
            PgFences(conn),
        )
        assert not isinstance(cn, ToolError)
        tools.request_approval(
            conn, "T-17", "WO-4412",
            RequestApproval(ctx=ctx(cn.draft_id, cn.version, turn=t_cn)),
            PgFences(conn),
        )
        approvals.decide(
            conn,
            "M-03",
            cn.draft_id,
            ApprovalDecisionRequest(
                version=cn.version, hash=cn.canonical_hash, decision="approved"
            ),
        )
        tools.prepare_confirmation(
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(cn.draft_id, cn.version, turn=t_cn)),
            PgFences(conn),
        )
        win_cn = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == cn.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win_cn["nonce"], t_cn, PgFences(conn))
        cn_turn = sessions.advance_turn(conn, "s1")

    cn_reply = commit.confirm_and_commit(
        saved_engine.begin,
        "T-17",
        ConfirmRequest(
            draft_id=cn.draft_id, version=cn.version, nonce=win_cn["nonce"],
            channel="voice", session_id="s1", turn=cn_turn,
        ),
    )
    assert not isinstance(cn_reply, ToolError), cn_reply
    assert cn_reply.outcome == "CREDIT_NOTE_ISSUED"

    erp = FakeErpAdapter()
    assert dispatcher.deliver(saved_engine, erp, f"{auth_op}:authorise").state == OutboxStatus.SYNCED
    assert dispatcher.deliver(saved_engine, erp, f"{auth_op}:pickup").state == OutboxStatus.SYNCED
    assert (
        dispatcher.deliver(saved_engine, erp, f"{comp_reply.receipt.operation_id}:complete").state
        == OutboxStatus.SYNCED
    )
    assert (
        dispatcher.deliver(saved_engine, erp, f"{cn_reply.receipt.operation_id}:credit_note").state
        == OutboxStatus.SYNCED
    )

    with saved_engine.begin() as conn:
        van = conn.execute(
            select(inventory.c.on_hand, inventory.c.reserved).where(
                inventory.c.warehouse_id == "V-17", inventory.c.part_id == "RF-410A"
            )
        ).one()
        assert van.on_hand == 3500 and van.reserved == 0
        assert conn.execute(select(credit_notes)).mappings().one()["amount_paise"] == 80000
        wo = store.get_work_order(conn, "WO-4412")
        assert wo is not None and wo.status == "completed"

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", "dev-only-change-me-dev-only-change-me")
    with TestClient(create_app()) as client:
        headers = {"Authorization": f"Bearer {issue_token('T-17', 'technician')}"}
        rep_json = client.get("/v1/reports/WO-4412", headers=headers)
        assert rep_json.status_code == 200
        body = rep_json.json()
        assert body["gross_paise"] == 480000
        assert body["credit_paise"] == 80000
        assert body["net_paise"] == 400000
        assert body["discrepancy"] is not None

        rep_pdf = client.get("/v1/reports/WO-4412?format=pdf", headers=headers)
        assert rep_pdf.status_code == 200
        assert rep_pdf.headers["content-type"] == "application/pdf"
        assert rep_pdf.content.startswith(b"%PDF-1.4")
