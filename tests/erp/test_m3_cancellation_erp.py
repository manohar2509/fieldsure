"""Worker M3 tests: schema-2 cancellation outbox, FakeErpAdapter, and ErpNextAdapter CR16."""

import json

import httpx
import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import confirmations, outbox
from services.core.domain.contracts import (
    DraftLine,
    PrepareConfirmation,
    ProposeCancellation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest, ConfirmRequest
from services.core.domain.vocab import OutboxStatus
from services.core.workflows import approvals, commit, confirmation, status, tools
from services.worker.erp.base import ErpRef, ErpRejected, ErpUnavailable
from services.worker.erp.erpnext import ErpNextAdapter
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.helpers import ctx, patch


def _authorise_and_commit(engine, gas_qty=2000):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        draft = patch(
            conn,
            PgFences(conn),
            add=[
                DraftLine(part_id="RF-410A", qty=gas_qty, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
            ],
        )
        assert draft.ok
        ev = tools.validate_draft(
            conn, "T-17", "WO-4412", ValidateDraft(ctx=ctx(draft.draft_id, draft.version)),
            PgFences(conn),
        )
        assert ev.needs_manager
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
            conn, "T-17", "WO-4412",
            PrepareConfirmation(ctx=ctx(draft.draft_id, draft.version)),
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


def _cancel_and_commit(engine, op_id, wo_version, draft_id, draft_version, qty=None,
                       part_ids=None):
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
                part_ids=part_ids or ["RF-410A"],
                quantities={"RF-410A": qty} if qty is not None else None,
            ),
            PgFences(conn),
        )
        assert not isinstance(prop, ToolError), prop
        tools.prepare_confirmation(
            conn,
            "T-17",
            "WO-4412",
            PrepareConfirmation(ctx=ctx(prop.draft_id, prop.version, turn=turn)),
            PgFences(conn),
        )
        win = (
            conn.execute(
                select(confirmations).where(
                    confirmations.c.draft_id == prop.draft_id, confirmations.c.closed.is_(False)
                )
            )
            .mappings()
            .one()
        )
        confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))
        confirm_turn = sessions.advance_turn(conn, "s1")

    reply = commit.confirm_and_commit(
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
    assert not isinstance(reply, ToolError), reply
    return reply.receipt.operation_id, prop.draft_id, prop.version


def test_core_to_worker_cancellation_syncs_and_blocks_until_authorise_synced(engine):
    auth_op, auth_draft, auth_ver = _authorise_and_commit(engine, gas_qty=2000)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, auth_draft, auth_ver)

    erp = FakeErpAdapter()
    # Pending authorise blocks cancel.
    blocked = dispatcher.deliver(engine, erp, f"{cancel_op}:cancel")
    assert blocked.state == "blocked"

    # Deliver authorise, then cancel.
    assert dispatcher.deliver(engine, erp, f"{auth_op}:authorise").state == OutboxStatus.SYNCED
    res = dispatcher.deliver(engine, erp, f"{cancel_op}:cancel")
    assert res.state == OutboxStatus.SYNCED

    # Duplicate delivery is a no-op.
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == OutboxStatus.SYNCED

    with engine.begin() as conn:
        auth_ob = conn.execute(
            select(outbox.c.erp_ref).where(outbox.c.event_id == f"{auth_op}:authorise")
        ).scalar_one()
        auth_refs = json.loads(auth_ob)
        gas_res_name = auth_refs["reservations"][0]["name"]
        sensor_res_name = auth_refs["reservations"][1]["name"]
        quote_name = auth_refs["quotation"]["name"]
        assert erp.reservations[gas_res_name]["docstatus"] == 2
        assert erp.reservations[gas_res_name]["qty"] == 0
        assert erp.reservations[sensor_res_name]["docstatus"] == 1
        assert erp.reservations[sensor_res_name]["qty"] == 1
        assert len(erp.quotations[quote_name]["lines"]) == 1
        assert erp.quotations[quote_name]["lines"][0]["part_id"] == "PT-01"

        view = status.receipt_view(conn, "T-17", cancel_op)
        assert view.outcome == "LINES_CANCELLED"
        assert view.erp.status == OutboxStatus.SYNCED


def test_partial_cancellation_and_erpnext_timeout_recovery():
    calls = []
    state = {
        "res": {
            "name": "SRE-001",
            "docstatus": 1,
            "reservation_based_on": "Qty",
            "item_code": "RF-410A",
            "warehouse": "V-17",
            "reserved_qty": 2500.0,
            "delivered_qty": 0.0,
            "picked_qty": 0.0,
            "fieldsure_event_id": "OP-1:authorise:reservation:1",
            "fieldsure_last_event_id": None,
            "modified": "2026-12-03 10:00:00",
        },
        "quote": {
            "name": "QTN-001",
            "docstatus": 0,
            "party_name": "CL-01",
            "currency": "INR",
            "fieldsure_event_id": "OP-1:authorise:quotation",
            "fieldsure_last_event_id": None,
            "modified": "2026-12-03 10:00:00",
            "items": [
                {"item_code": "RF-410A", "qty": 2500.0, "rate": 3.2, "amount": 8000.0},
            ],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET" and "Stock Reservation Entry/SRE-001" in request.url.path:
            return httpx.Response(200, json={"data": state["res"]})
        if request.method == "PUT" and "Stock Reservation Entry/SRE-001" in request.url.path:
            body = json.loads(request.content)
            state["res"]["reserved_qty"] = float(body["reserved_qty"])
            state["res"]["fieldsure_last_event_id"] = body["fieldsure_last_event_id"]
            # Simulate lost HTTP reply after ERPNext saved!
            raise httpx.ReadTimeout("timeout after save", request=request)
        if request.method == "GET" and "Quotation/QTN-001" in request.url.path:
            return httpx.Response(200, json={"data": state["quote"]})
        if request.method == "PUT" and "Quotation/QTN-001" in request.url.path:
            body = json.loads(request.content)
            if body.get("modified") != state["quote"]["modified"]:
                return httpx.Response(409, json={"exc": "TimestampMismatchError"})
            state["quote"]["items"] = body["items"]
            state["quote"]["fieldsure_last_event_id"] = body["fieldsure_last_event_id"]
            return httpx.Response(200, json={"data": state["quote"]})
        return httpx.Response(404, json={})

    erp = ErpNextAdapter(
        "https://erp.example", "k", "s", transport=httpx.MockTransport(handler)
    )

    with pytest.raises(ErpUnavailable):
        erp.release_quantity(
            "OP-2:cancel:release:1",
            ErpRef("Stock Reservation Entry", "SRE-001"),
            2500,
            1000,
            part_id="RF-410A",
            warehouse_id="V-17",
            original_event_id="OP-1:authorise:reservation:1",
        )
    # Retry sees fieldsure_last_event_id + remaining_qty == 1000 and succeeds without another PUT.
    ref = erp.release_quantity(
        "OP-2:cancel:release:1",
        ErpRef("Stock Reservation Entry", "SRE-001"),
        2500,
        1000,
        part_id="RF-410A",
        warehouse_id="V-17",
        original_event_id="OP-1:authorise:reservation:1",
    )
    assert ref == ErpRef("Stock Reservation Entry", "SRE-001")

    # Quotation amendment succeeds; direct external edit afterwards is rejected.
    qref = erp.amend_quotation(
        "OP-2:cancel:quotation",
        ErpRef("Quotation", "QTN-001"),
        "WO-4412",
        [{"part_id": "RF-410A", "qty": 1000, "rate_paise": 320, "amount_paise": 320000}],
        client_id="CL-01",
        original_event_id="OP-1:authorise:quotation",
        expected_lines=[
            {"part_id": "RF-410A", "qty": 2500, "rate_paise": 320, "amount_paise": 800000}
        ],
    )
    assert qref == ErpRef("Quotation", "QTN-001")

    state["quote"]["items"] = [
        {"item_code": "RF-410A", "qty": 900.0, "rate": 3.2, "amount": 2880.0}
    ]
    with pytest.raises(ErpRejected):
        erp.amend_quotation(
            "OP-3:cancel:quotation",
            ErpRef("Quotation", "QTN-001"),
            "WO-4412",
            [{"part_id": "RF-410A", "qty": 500, "rate_paise": 320, "amount_paise": 160000}],
            client_id="CL-01",
            original_event_id="OP-1:authorise:quotation",
            expected_lines=[
                {"part_id": "RF-410A", "qty": 1000, "rate_paise": 320, "amount_paise": 320000}
            ],
        )


def test_full_cancellation_withdraws_quotation_idempotently():
    fake = FakeErpAdapter()
    qref = fake.create_quotation(
        "OP-1:authorise:quotation",
        "WO-1",
        [
            {
                "part_id": "RF-410A",
                "qty": 1000,
                "rate_paise": 320,
                "amount_paise": 320000,
                "client_id": "CL-01",
            }
        ],
    )
    out = fake.amend_quotation(
        "OP-2:cancel:quotation",
        qref,
        "WO-1",
        [],
        client_id="CL-01",
        original_event_id="OP-1:authorise:quotation",
        expected_lines=[
            {"part_id": "RF-410A", "qty": 1000, "rate_paise": 320, "amount_paise": 320000}
        ],
    )
    assert out == qref
    assert fake.quotations[qref.name]["docstatus"] == 2
    assert fake.quotations[qref.name]["lines"] == []
    # Idempotent retry succeeds.
    assert (
        fake.amend_quotation(
            "OP-2:cancel:quotation",
            qref,
            "WO-1",
            [],
            client_id="CL-01",
            original_event_id="OP-1:authorise:quotation",
            expected_lines=[
                {"part_id": "RF-410A", "qty": 1000, "rate_paise": 320, "amount_paise": 320000}
            ],
        )
        == qref
    )
