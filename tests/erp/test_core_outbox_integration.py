"""Core's actual committed snapshot is consumed by Worker and reflected in its receipt view."""
import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo.sessions import PgFences, open_session
from services.core.db.tables import operations, outbox
from services.core.domain.contracts import (
    ApplyDraftPatch,
    DraftLine,
    PrepareConfirmation,
    RequestApproval,
    ToolContext,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.workflows import approvals, confirmation, tools
from services.core.workflows.commit import confirm_and_commit
from services.core.workflows.status import receipt_view
from services.worker.erp.base import ErpUnavailable
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox.dispatcher import deliver

pytestmark = pytest.mark.integrity


def authorise(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        open_session(conn, "T-17", "integration")
        fences = PgFences(conn)
        draft = tools.apply_draft_patch(conn, "T-17", "WO-4412", ApplyDraftPatch(
            ctx=ToolContext(session_id="integration", turn_id=0),
            add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                 DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")]), fences)
        assert draft.ok, draft
        context = ToolContext(session_id="integration", turn_id=0,
                              draft_id=draft.draft_id, expected_version=draft.version)
        requested = tools.request_approval(conn, "T-17", "WO-4412", RequestApproval(ctx=context), fences)
        assert requested.ok, requested
        approved = approvals.decide(conn, "M-03", draft.draft_id, ApprovalDecisionRequest(
            version=draft.version, hash=draft.canonical_hash, decision="approved"))
        assert approved["ok"], approved
        readback = confirmation.prepare_confirmation(conn, "T-17", "WO-4412",
                                                      PrepareConfirmation(ctx=context), fences)
        assert readback.ok, readback
    request = ConfirmRequest(draft_id=draft.draft_id, version=draft.version,
                             hash=draft.canonical_hash, channel="tap")
    result = confirm_and_commit(engine.begin, "T-17", request)
    assert result.ok, result
    with engine.connect() as conn:
        row = conn.execute(select(outbox)).mappings().one()
        pending = receipt_view(conn, "T-17", result.receipt.operation_id)
        assert pending.erp.status == pending.receipt.erp_status == "PENDING"
        assert row["payload"]["total_paise"] == 640000
    return result.receipt.operation_id, row["event_id"], request


def test_core_commit_payload_delivers_once_and_live_receipt_becomes_synced(engine):
    operation_id, event_id, request = authorise(engine)
    erp = FakeErpAdapter()
    assert deliver(engine, erp, event_id).state == "SYNCED"
    assert deliver(engine, erp, event_id).state == "SYNCED"
    replay = confirm_and_commit(engine.begin, "T-17", request)
    assert replay.ok and replay.replayed
    assert len(erp.records) == 4
    with engine.connect() as conn:
        view = receipt_view(conn, "T-17", operation_id)
        assert view.erp.status == view.receipt.erp_status == "SYNCED"
        assert view.erp.attempts == 1
        assert view.erp.synced_at
        stored = conn.execute(select(operations.c.receipt).where(operations.c.id == operation_id)).scalar_one()
        assert stored["erp_status"] == "PENDING"


def test_transient_erp_failure_keeps_committed_receipt_pending_until_recovery(engine):
    class OfflineOnce(FakeErpAdapter):
        fail = True

        def reserve(self, *args):
            if self.fail:
                self.fail = False
                raise ErpUnavailable("temporary ERP failure")
            return super().reserve(*args)

    operation_id, event_id, _ = authorise(engine)
    erp = OfflineOnce()
    assert deliver(engine, erp, event_id).state == "PENDING"
    with engine.connect() as conn:
        assert receipt_view(conn, "T-17", operation_id).erp.last_error == "temporary ERP failure"
    assert deliver(engine, erp, event_id).state == "SYNCED"
    with engine.connect() as conn:
        view = receipt_view(conn, "T-17", operation_id)
        assert view.erp.status == "SYNCED" and view.erp.attempts == 2
    assert len(erp.records) == 4


def test_real_erp_without_sales_order_binding_exposes_failed_receipt(engine):
    import httpx

    from services.worker.erp.erpnext import ErpNextAdapter

    def no_network(request):
        raise AssertionError("missing ERP binding must fail before any request")

    operation_id, event_id, _ = authorise(engine)
    erp = ErpNextAdapter("https://erp.test", "synthetic", "synthetic",
                          transport=httpx.MockTransport(no_network))
    try:
        assert deliver(engine, erp, event_id).state == "FAILED"
    finally:
        erp.close()
    with engine.connect() as conn:
        view = receipt_view(conn, "T-17", operation_id)
        assert view.erp.status == view.receipt.erp_status == "FAILED"
        assert "binding missing or invalid" in view.erp.last_error
