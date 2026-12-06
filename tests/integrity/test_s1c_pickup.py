"""S1c on real Postgres: collecting a depot part moves the reservation to the van (CR35)."""
import pytest
from sqlalchemy import select, text, update

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import audit_log, inventory, outbox, reservation_lines
from services.core.domain.contracts import (
    ConfirmPickup,
    DraftLine,
    ErrorCode,
    ProposeCancellation,
    ProposeCompletion,
    ToolContext,
    ToolError,
)
from services.core.domain.vocab import OutboxStatus
from services.core.workflows import completion, tools
from services.worker.erp.base import ErpRejected
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.helpers import collect, ctx
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity


@pytest.fixture()
def job(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    op, draft_id, version = _authorise(engine)
    return engine, op, draft_id, version


def stock(engine, warehouse, part):
    with engine.begin() as conn:
        return tuple(conn.execute(select(inventory.c.on_hand, inventory.c.reserved).where(
            inventory.c.warehouse_id == warehouse, inventory.c.part_id == part)).one())


def line(engine, part):
    with engine.begin() as conn:
        return conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == part)).mappings().one()


def test_pickup_moves_the_reservation_and_stock_to_the_van(job):
    engine, op, _, _ = job
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (1, 1)
    result = collect(engine)
    assert not isinstance(result, ToolError), result
    assert result.replayed is False and result.work_order_version == 3
    assert [(ln.part_id, ln.qty) for ln in result.lines] == [("PT-01", 1)]
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (0, 0)
    assert stock(engine, "V-17", "PT-01") == (1, 1)
    moved = line(engine, "PT-01")
    assert moved["warehouse_id"] == "V-17" and moved["dispatched_qty"] == 1
    assert moved["remaining_qty"] == 1
    van_gas = line(engine, "RF-410A")
    assert van_gas["warehouse_id"] == "V-17" and van_gas["dispatched_qty"] == 0
    with engine.begin() as conn:
        row = conn.execute(select(outbox).where(outbox.c.event_id == f"{op}:pickup")).mappings().one()
        assert row["kind"] == "pickup" and row["status"] == OutboxStatus.PENDING and row["seq"] == 2
        assert row["payload"]["lines"][0]["to_warehouse_id"] == "V-17"
        assert conn.execute(select(audit_log.c.id).where(
            audit_log.c.action == "pickup.confirmed")).first() is not None


def test_a_second_tap_replays_and_moves_nothing(job):
    engine, op, _, _ = job
    collect(engine)
    again = collect(engine, version=2)  # the old version: a retry of the first tap
    assert not isinstance(again, ToolError) and again.replayed is True
    assert stock(engine, "V-17", "PT-01") == (1, 1)
    with engine.begin() as conn:
        assert conn.execute(select(outbox.c.id).where(outbox.c.kind == "pickup")).all().__len__() == 1


def test_a_stale_work_order_version_is_refused(job):
    engine, *_ = job
    result = collect(engine, version=1)
    assert isinstance(result, ToolError) and result.code == ErrorCode.STALE_VERSION
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (1, 1)


@pytest.mark.parametrize("actor", ["M-03", "O-01", "T-22"])
def test_only_the_assigned_technician_can_collect(job, actor):
    engine, *_ = job
    result = collect(engine, actor=actor)
    assert isinstance(result, ToolError)
    assert result.code in (ErrorCode.NOT_ASSIGNED, ErrorCode.FORBIDDEN)
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (1, 1)


def test_a_job_with_only_van_parts_has_nothing_to_collect(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    _authorise(engine)
    with engine.begin() as conn:
        conn.execute(update(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01").values(warehouse_id="V-17"))
    result = collect(engine)
    assert isinstance(result, ToolError) and result.code == ErrorCode.ILLEGAL_STATE


def test_no_van_means_a_plain_refusal(job):
    engine, *_ = job
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE technician_profiles SET van_warehouse_id = NULL WHERE user_id = 'T-17'"))
    result = collect(engine)
    assert isinstance(result, ToolError) and result.code == ErrorCode.ILLEGAL_STATE
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (1, 1)


def test_a_refused_authorisation_blocks_the_pickup(job):
    engine, op, *_ = job

    class Refusing(FakeErpAdapter):
        def reserve(self, *args, **kwargs):
            raise ErpRejected("no stock")

    dispatcher.deliver(engine, Refusing(), f"{op}:authorise")
    result = collect(engine)
    assert isinstance(result, ToolError) and result.code == ErrorCode.ILLEGAL_STATE


def test_a_collected_part_cannot_be_cancelled(job):
    engine, op, draft_id, version = job
    collect(engine)
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        result = tools.propose_cancellation(
            conn, "T-17", "WO-4412",
            ProposeCancellation(ctx=ctx(draft_id, version, turn=turn), original_operation_id=op,
                                expected_work_order_version=3, part_ids=["PT-01"]),
            PgFences(conn))
    assert isinstance(result, ToolError) and result.code == ErrorCode.OVER_RELEASE


def test_a_cancellation_made_before_the_pickup_is_stale_after_it(job):
    engine, op, draft_id, version = job
    collect(engine)
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        result = tools.propose_cancellation(
            conn, "T-17", "WO-4412",
            ProposeCancellation(ctx=ctx(draft_id, version, turn=turn), original_operation_id=op,
                                expected_work_order_version=2, part_ids=["RF-410A"]),
            PgFences(conn))
    assert isinstance(result, ToolError) and result.code == ErrorCode.STALE_VERSION


def propose(engine, draft_id, version, lines):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_completion(
            conn, "T-17", "WO-4412",
            ProposeCompletion(ctx=ctx(draft_id, version, turn=turn), actual_lines=lines),
            PgFences(conn))


def test_completion_is_refused_until_the_part_is_collected(job):
    engine, _, draft_id, version = job
    used = [DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")]
    refused = propose(engine, draft_id, version, used)
    assert isinstance(refused, ToolError) and refused.code == ErrorCode.ILLEGAL_STATE
    assert refused.message == completion.NOT_COLLECTED
    # A part that is not used does not need collecting.
    unused = propose(engine, draft_id, version,
                     [DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17")])
    assert not isinstance(unused, ToolError)
    collect(engine)
    ok = propose(engine, draft_id, version, used)
    assert not isinstance(ok, ToolError)
    assert {(ln.part_id, ln.warehouse_id) for ln in ok.lines} == {
        ("RF-410A", "V-17"), ("PT-01", "V-17")}


def test_the_worker_moves_the_part_once_and_completion_issues_from_the_van(job):
    engine, op, *_ = job
    erp = FakeErpAdapter()
    # The pickup row waits for the authorisation, then goes through.
    collect(engine)
    assert dispatcher.deliver(engine, erp, f"{op}:pickup").state == "blocked"
    assert dispatcher.deliver(engine, erp, f"{op}:authorise").state == OutboxStatus.SYNCED
    assert dispatcher.deliver(engine, erp, f"{op}:pickup").state == OutboxStatus.SYNCED
    levels = {(s.warehouse_id, s.part_id): s.actual_qty for s in erp.stock}
    assert levels[("DEPOT-MADHAPUR", "PT-01")] == 0 and levels[("V-17", "PT-01")] == 1
    held = {(s["warehouse_id"], s["part_id"]): s["docstatus"] for s in erp.reservations.values()}
    assert held[("DEPOT-MADHAPUR", "PT-01")] == 2 and held[("V-17", "PT-01")] == 1
    with engine.begin() as conn:
        refs = conn.execute(select(outbox.c.erp_ref).where(
            outbox.c.event_id == f"{op}:pickup")).scalar_one()
    assert "stock_entry" in refs and "van_reservations" in refs
    # Completion issues the part from the van, not from the depot.
    _, draft_id, version = job[0], job[2], job[3]
    complete = propose(engine, draft_id, version, [
        DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
        DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    assert {ln.warehouse_id for ln in complete.lines} == {"V-17"}


def test_the_voice_tool_has_the_same_fences(job):
    engine, *_ = job
    from services.core.db.tables import live_sessions

    def ask(session, turn, version=2):
        with engine.begin() as conn:
            return tools.confirm_pickup(
                conn, "T-17", "WO-4412",
                ConfirmPickup(ctx=ToolContext(session_id=session, turn_id=turn),
                              expected_work_order_version=version), PgFences(conn))

    with engine.begin() as conn:
        turn = conn.execute(select(live_sessions.c.turn).where(
            live_sessions.c.id == "s1")).scalar_one()
    old = ask("not-the-session", turn)
    assert isinstance(old, ToolError) and old.code == ErrorCode.STALE_SESSION
    late = ask("s1", turn + 5)
    assert isinstance(late, ToolError) and late.code == ErrorCode.STALE_TURN
    assert stock(engine, "DEPOT-MADHAPUR", "PT-01") == (1, 1)
    done = ask("s1", turn)
    assert not isinstance(done, ToolError) and done.replayed is False
    assert stock(engine, "V-17", "PT-01") == (1, 1)


def test_the_tap_route(job, db_url, monkeypatch):
    from fastapi.testclient import TestClient

    from services.core.app.auth import issue_token
    from services.core.app.main import create_app

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", "dev-only-change-me-dev-only-change-me")

    def auth(user, role):
        return {"Authorization": f"Bearer {issue_token(user, role)}"}

    with TestClient(create_app()) as client:
        url = "/v1/jobs/WO-4412/pickup"
        body = {"expected_work_order_version": 2}
        assert client.post(url, json=body, headers=auth("M-03", "manager")).status_code == 403
        assert client.post(url, json=body, headers=auth("O-01", "ops")).status_code == 403
        assert client.post(url, json=body, headers=auth("T-22", "technician")).status_code == 404
        stale = client.post(url, json={"expected_work_order_version": 1},
                            headers=auth("T-17", "technician"))
        assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"
        ok = client.post(url, json=body, headers=auth("T-17", "technician"))
        assert ok.status_code == 200 and ok.json()["replayed"] is False
        again = client.post(url, json=body, headers=auth("T-17", "technician"))
        assert again.status_code == 200 and again.json()["replayed"] is True
        ctx_json = client.get("/v1/jobs/WO-4412", headers=auth("T-17", "technician")).json()
        line = [ln for ln in ctx_json["reservation_lines"] if ln["part_id"] == "PT-01"][0]
        assert line["warehouse_id"] == "V-17" and line["dispatched_qty"] == 1


def test_the_job_context_for_the_model_names_the_part_until_it_is_collected(job):
    engine, *_ = job
    from services.core.voice.tools import add_pickup_note

    def reply():
        out: dict = {"ok": True}
        with engine.begin() as conn:
            add_pickup_note(conn, "WO-4412", "en", out)
        return out

    before = reply()
    assert "Pressure transducer" in before["pickup_note"] and "pickup_note_rule" in before
    collect(engine)
    assert "pickup_note" not in reply()
