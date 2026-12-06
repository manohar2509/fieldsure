"""S1b on real Postgres: a procurement part has a fulfilment state and gates completion (CR37)."""
import pytest
from sqlalchemy import select, update

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import audit_log, outbox, parts, reservation_lines, work_orders
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    ProposeCancellation,
    ProposeCompletion,
    ToolError,
)
from services.core.domain.vocab import Fulfilment, OutboxStatus
from services.core.workflows import procurement as procurement_wf
from services.core.workflows import tools
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from services.worker.outbox import procurement as reconcile_mod
from tests.integrity.helpers import ctx
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity
WO = "WO-4412"


@pytest.fixture()
def job(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    op, draft_id, version = _authorise(engine, second_source="PROCUREMENT")
    return engine, op, draft_id, version


def part_line(engine):
    with engine.begin() as conn:
        return conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01")).mappings().one()


def wo_version(engine):
    with engine.begin() as conn:
        return conn.execute(select(work_orders.c.version).where(
            work_orders.c.id == WO)).scalar_one()


def propose(engine, draft_id, version, lines):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_completion(
            conn, "T-17", WO,
            ProposeCompletion(ctx=ctx(draft_id, version, turn=turn), actual_lines=lines),
            PgFences(conn))


LINES = [DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
         DraftLine(part_id="PT-01", qty=1, warehouse_id="PROCUREMENT")]


def mark(engine, op, actor="O-01", version=None, line_no=2):
    with engine.begin() as conn:
        return procurement_wf.mark_received(
            conn, actor, WO, op, line_no, version if version is not None else wo_version(engine))


def test_commit_stores_requested_state_range_cost_and_a_request_row(job):
    engine, op, _, _ = job
    line = part_line(engine)
    assert line["fulfilment"] == "requested" and line["reserve"] is False
    assert (line["eta_days_min"], line["eta_days_max"]) == (2, 3)
    assert line["purchase_cost_paise"] == 420000
    with engine.begin() as conn:
        row = conn.execute(select(outbox).where(
            outbox.c.event_id == f"{op}:procurement")).mappings().one()
        assert row["kind"] == "procurement" and row["status"] == OutboxStatus.PENDING
        assert row["seq"] == 2
        assert [(ln["line_no"], ln["part_id"], ln["qty"]) for ln in row["payload"]["lines"]] == [
            (2, "PT-01", 1)]
        van = conn.execute(select(reservation_lines.c.fulfilment).where(
            reservation_lines.c.part_id == "RF-410A")).scalar_one()
        assert van is None


def test_a_part_default_lead_time_wins_over_the_server_default(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        conn.execute(update(parts).where(parts.c.id == "PT-01").values(
            lead_time_days_min=5, lead_time_days_max=7))
    _authorise(engine, second_source="PROCUREMENT")
    line = part_line(engine)
    assert (line["eta_days_min"], line["eta_days_max"]) == (5, 7)


def test_completion_is_refused_until_the_part_is_received_then_allowed(job):
    engine, op, draft_id, version = job
    refused = propose(engine, draft_id, version, LINES)
    assert isinstance(refused, ToolError) and refused.code == ErrorCode.ILLEGAL_STATE
    assert "not arrived" in refused.message
    done = mark(engine, op)
    assert not isinstance(done, ToolError) and done.replayed is False
    allowed = propose(engine, draft_id, version, LINES)
    assert not isinstance(allowed, ToolError), allowed


def test_ops_mark_is_fenced_replayed_audited_and_closed_to_other_roles(job):
    engine, op, _, _ = job
    for actor in ("T-17", "M-03"):
        denied = mark(engine, op, actor=actor)
        assert isinstance(denied, ToolError) and denied.code == ErrorCode.FORBIDDEN
    assert part_line(engine)["fulfilment"] == "requested"
    stale = mark(engine, op, version=1)
    assert isinstance(stale, ToolError) and stale.code == ErrorCode.STALE_VERSION
    before = wo_version(engine)
    first = mark(engine, op)
    assert first.work_order_version == before + 1
    line = part_line(engine)
    assert line["fulfilment"] == "received" and line["received_via"] == "ops"
    assert line["received_by"] == "O-01" and line["received_at"] is not None
    again = mark(engine, op)
    assert again.replayed is True and wo_version(engine) == before + 1
    with engine.begin() as conn:
        assert conn.execute(select(audit_log.c.id).where(
            audit_log.c.action == "procurement.received")).first() is not None


def test_ops_cannot_mark_a_line_that_is_not_a_part_to_order(job):
    engine, op, _, _ = job
    result = mark(engine, op, line_no=1)
    assert isinstance(result, ToolError) and result.code == ErrorCode.ILLEGAL_STATE


def cancel_part(engine, op, draft_id, version):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_cancellation(
            conn, "T-17", WO,
            ProposeCancellation(ctx=ctx(draft_id, version, turn=turn), original_operation_id=op,
                                expected_work_order_version=wo_version(engine),
                                part_ids=["PT-01"]),
            PgFences(conn))


def test_a_requested_part_can_be_cancelled(job):
    engine, op, draft_id, version = job
    result = cancel_part(engine, op, draft_id, version)
    assert not isinstance(result, ToolError), result


@pytest.mark.parametrize("state", [Fulfilment.ORDERED, Fulfilment.RECEIVED])
def test_an_ordered_or_received_part_is_not_cancelled_by_voice(job, state):
    engine, op, draft_id, version = job
    with engine.begin() as conn:
        conn.execute(update(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01").values(fulfilment=state.value))
    result = cancel_part(engine, op, draft_id, version)
    assert isinstance(result, ToolError) and result.code == ErrorCode.ILLEGAL_STATE
    assert "already ordered" in result.message


def test_reconcile_follows_the_erp_forward_and_never_back(job):
    engine, op, _, _ = job
    erp = FakeErpAdapter()
    while (pending := _pending(engine)):
        for event in pending:
            dispatcher.deliver(engine, erp, event)
    key = f"{op}:procurement:2"
    assert erp.part_requests[key]["qty"] == 1
    assert reconcile_mod.reconcile(engine, erp) == 0
    erp.set_part_request(key, "ordered", lead_time_days=4)
    assert reconcile_mod.reconcile(engine, erp) == 1
    line = part_line(engine)
    assert line["fulfilment"] == "ordered" and (line["eta_days_min"], line["eta_days_max"]) == (4, 5)
    erp.set_part_request(key, "received")
    assert reconcile_mod.reconcile(engine, erp) == 1
    line = part_line(engine)
    assert line["fulfilment"] == "received" and line["received_via"] == "erp"
    erp.set_part_request(key, "requested")
    assert reconcile_mod.reconcile(engine, erp) == 0
    assert part_line(engine)["fulfilment"] == "received"


def _pending(engine):
    with engine.begin() as conn:
        return dispatcher.pending_events(conn)


def test_reconcile_waits_for_the_request_row_to_sync(job):
    engine, op, _, _ = job
    erp = FakeErpAdapter()
    erp.part_requests[f"{op}:procurement:2"] = {
        "state": "received", "lead_time_days": None, "cancelled": False}
    assert reconcile_mod.reconcile(engine, erp) == 0
    assert part_line(engine)["fulfilment"] == "requested"


def _validate(engine):
    from services.core.domain.contracts import ValidateDraft
    from tests.integrity.helpers import patch
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        draft = patch(conn, PgFences(conn), add=[
            DraftLine(part_id="PT-01", qty=1, warehouse_id="PROCUREMENT")])
        return tools.validate_draft(conn, "T-17", WO, ValidateDraft(
            ctx=ctx(draft.draft_id, draft.version)), PgFences(conn))


def _r12(reply):
    return [f.severity for f in reply.findings if f.rule.value == "R12"]


def test_cost_above_the_configured_limit_adds_a_manager_approval(engine, monkeypatch):
    monkeypatch.setenv("PROCUREMENT_COST_LIMIT_PAISE", "100000")
    reply = _validate(engine)
    assert _r12(reply) == ["warn"] and reply.needs_manager is True


def test_cost_below_the_limit_is_information_only(engine, monkeypatch):
    monkeypatch.setenv("PROCUREMENT_COST_LIMIT_PAISE", "9000000")
    assert _r12(_validate(engine)) == ["info"]
