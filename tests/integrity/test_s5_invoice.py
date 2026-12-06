"""S5 on real Postgres: invoice mode, GST line, client GSTIN, finance review, status (CR41)."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import audit_log, clients, confirmations, invoices, outbox
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    ProposeCompletion,
    ProposeCreditNote,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ConfirmRequest
from services.core.workflows import commit, confirmation, tools
from services.core.workflows import invoices as invoices_wf
from services.worker.erp.base import ErpRef, ErpUnavailable
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from services.worker.outbox import invoices as reconcile_mod
from tests.integrity.helpers import collect, ctx
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity
KEY = "s5-invoice-key-0123456789-abcdefghijklmn"
GSTIN = "29ABCDE1234F1Z5"
WO = "WO-4412"
# 2000 g of RF-410A and one PT-01: the seed prices make this Rs 6,400 of billable lines.
SUBTOTAL = 640000
TAX = 115200


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH, MANAGER, OPS = auth("T-17", "technician"), auth("M-03", "manager"), auth("O-01", "ops")


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    monkeypatch.delenv("INVOICE_MODE", raising=False)
    monkeypatch.delenv("GST_RATE_BP", raising=False)


@pytest.fixture()
def job(engine, env):
    with engine.begin() as conn:
        seed.reset(conn)
    op, draft_id, version = _authorise(engine)
    assert not isinstance(collect(engine), ToolError)
    return engine, op, draft_id, version


def commit_completion(engine, draft_id, version):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        comp = tools.propose_completion(
            conn, "T-17", WO,
            ProposeCompletion(ctx=ctx(draft_id, version, turn=turn), actual_lines=[
                DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")]),
            PgFences(conn))
        tools.validate_draft(conn, "T-17", WO,
                             ValidateDraft(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
                             PgFences(conn))
        tools.prepare_confirmation(
            conn, "T-17", WO, PrepareConfirmation(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn))
        win = conn.execute(select(confirmations).where(
            confirmations.c.draft_id == comp.draft_id,
            confirmations.c.closed.is_(False))).mappings().one()
        confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))
        confirm_turn = sessions.advance_turn(conn, "s1")
    reply = commit.confirm_and_commit(
        engine.begin, "T-17",
        ConfirmRequest(draft_id=comp.draft_id, version=comp.version, nonce=win["nonce"],
                       channel="voice", session_id="s1", turn=confirm_turn))
    assert not isinstance(reply, ToolError), reply
    return reply.receipt.operation_id


def sync_all(engine, erp, auth_op, comp_op):
    for key in (f"{auth_op}:authorise", f"{auth_op}:pickup", f"{comp_op}:complete"):
        assert dispatcher.deliver(engine, erp, key).state == "SYNCED"


def invoice_row(engine):
    with engine.begin() as conn:
        return conn.execute(select(invoices)).mappings().first()


def completed(job):
    engine, auth_op, draft_id, version = job
    comp_op = commit_completion(engine, draft_id, version)
    return engine, auth_op, comp_op


@pytest.fixture()
def client(db_url, monkeypatch, env):
    monkeypatch.setenv("DATABASE_URL", db_url)
    with TestClient(create_app()) as c:
        yield c


def test_default_mode_creates_a_draft_with_an_18_percent_tax_line(job):
    engine, auth_op, comp_op = completed(job)
    with engine.begin() as conn:
        payload = conn.execute(select(outbox.c.payload).where(
            outbox.c.event_id == f"{comp_op}:complete")).scalar_one()
    assert payload["invoice"]["mode"] == "finance_review"
    assert (payload["invoice"]["subtotal_paise"], payload["invoice"]["tax_paise"]) == (SUBTOTAL, TAX)
    erp = FakeErpAdapter()
    assert invoice_row(engine) is None
    sync_all(engine, erp, auth_op, comp_op)
    row = invoice_row(engine)
    assert row["state"] == "draft_pending_review" and row["total_paise"] == SUBTOTAL + TAX
    assert (row["tax_rate_bp"], row["subtotal_paise"], row["tax_paise"]) == (1800, SUBTOTAL, TAX)
    name = f"{comp_op}:complete:invoice"
    assert erp.payloads[name]["terms"]["mode"] == "finance_review"
    assert erp.invoice_status(ErpRef("Sales Invoice", row["erp_name"])).docstatus == 0


def test_auto_mode_submits_at_once(job, monkeypatch):
    monkeypatch.setenv("INVOICE_MODE", "auto")
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    sync_all(engine, erp, auth_op, comp_op)
    row = invoice_row(engine)
    assert row["state"] == "invoiced" and row["mode"] == "auto"
    assert erp.invoice_status(ErpRef("Sales Invoice", row["erp_name"])).docstatus == 1


def test_the_mode_is_fixed_at_commit_not_at_delivery(job, monkeypatch):
    engine, auth_op, comp_op = completed(job)
    monkeypatch.setenv("INVOICE_MODE", "auto")
    sync_all(engine, FakeErpAdapter(), auth_op, comp_op)
    assert invoice_row(engine)["state"] == "draft_pending_review"


def test_the_configured_rate_is_used_and_rounded_half_up(job, monkeypatch):
    monkeypatch.setenv("GST_RATE_BP", "1250")
    engine, auth_op, comp_op = completed(job)
    sync_all(engine, FakeErpAdapter(), auth_op, comp_op)
    row = invoice_row(engine)
    assert row["tax_paise"] == (SUBTOTAL * 1250 + 5000) // 10000 == 80000


def test_client_gstin_and_place_of_supply_travel_with_the_completion(job, client):
    reply = client.post("/v1/admin/clients/CL-01/tax", headers=OPS,
                        json={"gstin": GSTIN.lower(), "place_of_supply": "Telangana"})
    assert reply.status_code == 200 and reply.json()["gstin"] == GSTIN
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    sync_all(engine, erp, auth_op, comp_op)
    row = invoice_row(engine)
    assert (row["gstin"], row["place_of_supply"]) == (GSTIN, "Telangana")
    assert erp.payloads[f"{comp_op}:complete:invoice"]["terms"]["gstin"] == GSTIN


def test_client_tax_route_checks_format_and_role(client, engine):
    with engine.begin() as conn:
        seed.reset(conn)
    for bad in ("29ABCDE1234F1Z", "not a gstin", "29ABCDE1234F1X5"):
        assert client.post("/v1/admin/clients/CL-01/tax", headers=OPS,
                           json={"gstin": bad}).status_code == 422
    assert client.post("/v1/admin/clients/CL-01/tax", headers=OPS,
                       json={"gstin": GSTIN, "place_of_supply": "X"}).status_code == 422
    for headers in (TECH, MANAGER):
        assert client.post("/v1/admin/clients/CL-01/tax", headers=headers,
                           json={"gstin": GSTIN}).status_code == 403
    assert client.post("/v1/admin/clients/NOPE/tax", headers=OPS,
                       json={"gstin": GSTIN}).status_code == 404
    ok = client.post("/v1/admin/clients/CL-01/tax", headers=OPS, json={"gstin": GSTIN})
    assert ok.status_code == 200
    cleared = client.post("/v1/admin/clients/CL-01/tax", headers=OPS, json={})
    assert cleared.json()["gstin"] is None
    with engine.begin() as conn:
        entries = conn.execute(select(audit_log.c.detail).where(
            audit_log.c.action == "client.tax_edit")).scalars().all()
    assert entries and GSTIN not in json.dumps(entries)


def test_database_refuses_a_malformed_gstin(engine, env):
    from sqlalchemy.exc import IntegrityError
    with engine.begin() as conn:
        seed.reset(conn)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(update(clients).where(clients.c.id == "CL-01").values(gstin="12345"))


def test_ops_review_lists_and_submits_once(job, client):
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    url = f"/v1/admin/work-orders/{WO}/invoice/submit"
    assert client.post(url, headers=OPS).status_code == 409  # no invoice yet
    sync_all(engine, erp, auth_op, comp_op)
    listed = client.get("/v1/admin/invoices", headers=OPS).json()
    assert [r["work_order_id"] for r in listed] == [WO] and listed[0]["tax_paise"] == TAX
    first = client.post(url, headers=OPS)
    assert first.status_code == 200 and first.json()["replayed"] is False
    again = client.post(url, headers=OPS)
    assert again.status_code == 200 and again.json()["replayed"] is True
    with engine.begin() as conn:
        rows = conn.execute(select(outbox).where(outbox.c.kind == "invoice_submit")).mappings().all()
        assert len(rows) == 1 and rows[0]["status"] == "PENDING"
        assert rows[0]["payload"]["reviewed_by"] == "O-01"
    assert dispatcher.deliver(engine, erp, f"{comp_op}:invoice_submit").state == "SYNCED"
    assert invoice_row(engine)["state"] == "invoiced"
    assert invoice_row(engine)["reviewed_by"] == "O-01"
    assert erp.submits == [f"{comp_op}:invoice_submit"]
    assert client.get("/v1/admin/invoices", headers=OPS).json() == []
    assert client.post(url, headers=OPS).json()["replayed"] is True


def test_manager_and_technician_cannot_review_an_invoice(job, client):
    engine, auth_op, comp_op = completed(job)
    sync_all(engine, FakeErpAdapter(), auth_op, comp_op)
    url = f"/v1/admin/work-orders/{WO}/invoice/submit"
    for headers in (MANAGER, TECH):
        assert client.post(url, headers=headers).status_code == 403
        assert client.get("/v1/admin/invoices", headers=headers).status_code == 403
    with engine.begin() as conn:
        assert conn.execute(select(outbox).where(outbox.c.kind == "invoice_submit")).first() is None
        assert isinstance(invoices_wf.submit(conn, "M-03", WO), ToolError)
    assert invoice_row(engine)["state"] == "draft_pending_review"


def test_an_auto_invoice_is_not_waiting_for_review(job, client, monkeypatch):
    monkeypatch.setenv("INVOICE_MODE", "auto")
    engine, auth_op, comp_op = completed(job)
    sync_all(engine, FakeErpAdapter(), auth_op, comp_op)
    reply = client.post(f"/v1/admin/work-orders/{WO}/invoice/submit", headers=OPS)
    assert reply.status_code == 409 and reply.json()["code"] == ErrorCode.ILLEGAL_STATE


def test_receipt_and_jobs_show_the_state_read_only(job, client):
    engine, auth_op, comp_op = completed(job)
    receipt = client.get(f"/v1/receipts/{comp_op}", headers=TECH).json()
    assert receipt["invoice"] == {
        "state": "not_invoiced", "mode": None, "subtotal_paise": None, "tax_rate_bp": None,
        "tax_paise": None, "total_paise": None, "gstin": None, "place_of_supply": None,
        "checked_at": None}
    sync_all(engine, FakeErpAdapter(), auth_op, comp_op)
    shown = client.get(f"/v1/receipts/{comp_op}", headers=TECH).json()["invoice"]
    assert shown["state"] == "draft_pending_review" and shown["total_paise"] == SUBTOTAL + TAX
    jobs = client.get("/v1/jobs", headers=TECH).json()
    assert [j["invoice"]["state"] for j in jobs if j["work_order_id"] == WO] == [
        "draft_pending_review"]
    authorise_receipt = client.get(f"/v1/receipts/{auth_op}", headers=TECH).json()
    assert authorise_receipt["invoice"] is None
    assert [j["invoice"] for j in jobs if j["status"] != "completed"] == [None] * len(
        [j for j in jobs if j["status"] != "completed"])


def test_reconcile_reads_paid_and_overdue_from_the_erp_and_never_writes(job):
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    sync_all(engine, erp, auth_op, comp_op)
    ref = ErpRef("Sales Invoice", invoice_row(engine)["erp_name"])
    assert reconcile_mod.reconcile(engine, erp) == 0       # still a draft
    erp.submit_invoice("x", ref)
    assert reconcile_mod.reconcile(engine, erp) == 1 and invoice_row(engine)["state"] == "invoiced"
    for word, state in (("Overdue", "overdue"), ("Paid", "paid")):
        erp.invoice_states[ref.name]["status"] = word
        assert reconcile_mod.reconcile(engine, erp) == 1
        assert invoice_row(engine)["state"] == state
    erp.invoice_states[ref.name]["status"] = "Unpaid"
    assert reconcile_mod.reconcile(engine, erp) == 0       # a paid invoice is not asked again
    assert invoice_row(engine)["state"] == "paid"


def test_reconcile_ignores_an_unknown_status_and_an_unreachable_erp(job):
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    sync_all(engine, erp, auth_op, comp_op)
    name = invoice_row(engine)["erp_name"]
    erp.invoice_states[name]["status"] = "Cancelled"
    assert reconcile_mod.reconcile(engine, erp) == 0
    assert invoice_row(engine)["state"] == "draft_pending_review"

    class Down(FakeErpAdapter):
        def invoice_status(self, invoice):
            raise ErpUnavailable("down")
    assert reconcile_mod.reconcile(engine, Down()) == 0
    assert invoice_row(engine)["state"] == "draft_pending_review"


def test_credit_note_is_refused_while_the_invoice_is_a_draft_and_allowed_after(job):
    engine, auth_op, comp_op = completed(job)
    erp = FakeErpAdapter()
    sync_all(engine, erp, auth_op, comp_op)
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        draft = conn.execute(select(outbox.c.payload).where(
            outbox.c.event_id == f"{comp_op}:complete")).scalar_one()["draft"]
        cn = tools.propose_credit_note(
            conn, "T-17", WO, ProposeCreditNote(
                ctx=ctx(draft["id"], draft["version"], turn=turn), reason="Goodwill",
                amount_paise=80000), PgFences(conn))
        assert not isinstance(cn, ToolError), cn
        val = tools.validate_draft(conn, "T-17", WO,
                                   ValidateDraft(ctx=ctx(cn.draft_id, cn.version, turn=turn)),
                                   PgFences(conn))
        assert not val.ok
        assert "waiting for office review" in json.dumps(val.model_dump(mode="json"))
        invoices_wf.submit(conn, "O-01", WO)
    assert dispatcher.deliver(engine, erp, f"{comp_op}:invoice_submit").state == "SYNCED"
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        val = tools.validate_draft(conn, "T-17", WO,
                                   ValidateDraft(ctx=ctx(cn.draft_id, cn.version, turn=turn)),
                                   PgFences(conn))
        assert val.ok
