"""S1d on real Postgres: one need split across van, depot and order, each portion its own line
(CR39). Van 2, depot 1, order 1 for a need of 4 pressure transducers."""
import pytest
from sqlalchemy import select, text, update

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import (
    confirmations,
    inventory,
    outbox,
    reservation_lines,
)
from services.core.domain.contracts import (
    ChooseOption,
    DraftLine,
    ErrorCode,
    PrepareConfirmation,
    ProposeCancellation,
    ProposeCompletion,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ConfirmRequest
from services.core.domain.vocab import Fulfilment, OutboxStatus
from services.core.workflows import commit, confirmation, tools
from services.core.workflows import procurement as procurement_wf
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.helpers import collect, ctx, patch
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity
WO = "WO-4412"
NEED = [DraftLine(part_id="PT-01", qty=4)]


@pytest.fixture()
def stocked(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        conn.execute(update(inventory).where(
            inventory.c.warehouse_id == "V-17", inventory.c.part_id == "PT-01").values(on_hand=2))
    return engine


@pytest.fixture()
def job(stocked):
    op, draft_id, version = _authorise(stocked, lines=NEED)
    return stocked, op, draft_id, version


def portions(engine):
    with engine.begin() as conn:
        rows = conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01").order_by(
            reservation_lines.c.original_line_no)).mappings().all()
    return [(r["warehouse_id"], r["remaining_qty"]) for r in rows]


def stock(engine, warehouse):
    with engine.begin() as conn:
        return tuple(conn.execute(select(inventory.c.on_hand, inventory.c.reserved).where(
            inventory.c.warehouse_id == warehouse, inventory.c.part_id == "PT-01")).one())


def draft_lines(result):
    return sorted((ln.warehouse_id, ln.qty) for ln in result.lines if ln.part_id == "PT-01")


def test_the_server_splits_the_need_van_first_then_depot_then_order(stocked, ):
    with stocked.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        result = patch(conn, PgFences(conn), add=NEED)
    assert draft_lines(result) == [("DEPOT-MADHAPUR", 1), ("PROCUREMENT", 1), ("V-17", 2)]
    assert result.source_note == (
        "Pressure transducer: 2 from Van 17, 1 from Madhapur depot, 1 to be ordered")


def test_a_need_the_van_covers_makes_one_line_and_no_note(stocked):
    with stocked.begin() as conn:
        conn.execute(update(inventory).where(
            inventory.c.warehouse_id == "V-17", inventory.c.part_id == "PT-01").values(on_hand=9))
        sessions.open_session(conn, "T-17", "s1")
        result = patch(conn, PgFences(conn), add=NEED)
    assert draft_lines(result) == [("V-17", 4)] and result.source_note is None


def test_commit_saves_each_portion_with_its_own_reservation_and_state(job):
    engine, op, *_ = job
    assert sorted(portions(engine)) == [("DEPOT-MADHAPUR", 1), ("PROCUREMENT", 1), ("V-17", 2)]
    assert stock(engine, "V-17") == (2, 2) and stock(engine, "DEPOT-MADHAPUR") == (1, 1)
    with engine.begin() as conn:
        rows = conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01")).mappings().all()
        by_wh = {r["warehouse_id"]: r for r in rows}
        assert by_wh["PROCUREMENT"]["fulfilment"] == "requested"
        assert by_wh["PROCUREMENT"]["reserve"] is False and by_wh["V-17"]["reserve"] is True
        assert by_wh["V-17"]["fulfilment"] is None
        row = conn.execute(select(outbox).where(
            outbox.c.event_id == f"{op}:procurement")).mappings().one()
        assert [(ln["part_id"], ln["qty"]) for ln in row["payload"]["lines"]] == [("PT-01", 1)]
        auth = conn.execute(select(outbox.c.payload).where(
            outbox.c.event_id == f"{op}:authorise")).scalar_one()
        assert sorted(ln["qty"] for ln in auth["lines"]) == [1, 1, 2]


def test_the_readback_the_server_wrote_says_where_each_part_comes_from(job):
    engine, _, draft_id, _ = job
    with engine.begin() as conn:
        text_said = conn.execute(select(confirmations.c.readback_text).where(
            confirmations.c.draft_id == draft_id)).scalar_one()
    # T-17 speaks Hinglish, so the server wrote the read-back in Hinglish.
    assert ("4 Pressure transducer, covered: 2 Van 17 se, 1 Madhapur depot se, "
            "1 mangwana hai, lagbhag 2 to 3 din") in text_said


def test_changing_the_split_is_a_new_version_and_ends_the_old_approval(stocked):
    with stocked.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        v1 = patch(conn, PgFences(conn), add=NEED)
        conn.execute(text(
            "INSERT INTO approvals (draft_id, version, canonical_hash, manager_id, decision)"
            " VALUES (CAST(:d AS uuid), 1, :h, 'M-03', 'approved')"),
            {"d": v1.draft_id, "h": v1.canonical_hash})
        v2 = patch(conn, PgFences(conn), draft_id=v1.draft_id, version=1, set_qty={"PT-01": 3})
        assert v2.version == 2 and v2.superseded_approvals == 1
        assert v2.canonical_hash != v1.canonical_hash
        assert draft_lines(v2) == [("DEPOT-MADHAPUR", 1), ("V-17", 2)]
        stale = patch(conn, PgFences(conn), draft_id=v1.draft_id, version=1, set_qty={"PT-01": 2})
        assert isinstance(stale, ToolError) and stale.code is ErrorCode.STALE_VERSION


def test_a_total_above_the_part_limit_is_refused_and_changes_nothing(stocked):
    with stocked.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        refused = patch(conn, PgFences(conn), add=[DraftLine(part_id="PT-01", qty=5)])
        assert isinstance(refused, ToolError) and refused.code is ErrorCode.QTY_OUT_OF_RANGE
    with stocked.begin() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM drafts WHERE work_order_id = 'WO-4412'")).scalar_one() == 0


def test_the_same_part_at_the_same_source_twice_is_still_a_duplicate(stocked):
    with stocked.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        first = patch(conn, PgFences(conn),
                      add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
        again = patch(conn, PgFences(conn), draft_id=first.draft_id, version=1,
                      add=[DraftLine(part_id="PT-01", qty=1, warehouse_id="V-17")])
        assert isinstance(again, ToolError) and again.code is ErrorCode.DUPLICATE_LINE


def test_choosing_one_source_puts_the_split_part_back_together(stocked):
    with stocked.begin() as conn:
        sessions.open_session(conn, "T-17", "s1")
        v1 = patch(conn, PgFences(conn), add=NEED)
        too_small = tools.choose_option(
            conn, "T-17", WO, ChooseOption(
                ctx=ctx(v1.draft_id, 1), part_id="PT-01", warehouse_id="V-17"), PgFences(conn))
        assert isinstance(too_small, ToolError)
        assert too_small.code is ErrorCode.INSUFFICIENT_STOCK
        whole = tools.choose_option(
            conn, "T-17", WO, ChooseOption(
                ctx=ctx(v1.draft_id, 1), part_id="PT-01", warehouse_id="PROCUREMENT"),
            PgFences(conn))
        assert draft_lines(whole) == [("PROCUREMENT", 4)]


def cancel(engine, op, draft_id, version, quantities=None):
    with engine.begin() as conn:
        with_version = conn.execute(text(
            "SELECT version FROM work_orders WHERE id = :w"), {"w": WO}).scalar_one()
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_cancellation(
            conn, "T-17", WO, ProposeCancellation(
                ctx=ctx(draft_id, version, turn=turn), original_operation_id=op,
                expected_work_order_version=with_version, part_ids=["PT-01"],
                quantities=quantities), PgFences(conn))


def test_cancelling_a_split_part_releases_every_portion_that_can_be_cancelled(job):
    engine, op, draft_id, version = job
    result = cancel(engine, op, draft_id, version)
    assert not isinstance(result, ToolError), result
    assert draft_lines(result) == [("DEPOT-MADHAPUR", 1), ("PROCUREMENT", 1), ("V-17", 2)]


def test_a_cancelled_quantity_comes_off_the_order_then_the_depot_then_the_van(job):
    engine, op, draft_id, version = job
    result = cancel(engine, op, draft_id, version, quantities={"PT-01": 2})
    assert draft_lines(result) == [("DEPOT-MADHAPUR", 1), ("PROCUREMENT", 1)]
    too_many = cancel(engine, op, draft_id, version, quantities={"PT-01": 5})
    assert isinstance(too_many, ToolError) and too_many.code is ErrorCode.OVER_RELEASE


def test_an_ordered_portion_is_not_dropped_by_a_voice_cancel(job):
    engine, op, draft_id, version = job
    with engine.begin() as conn:
        conn.execute(update(reservation_lines).where(
            reservation_lines.c.warehouse_id == "PROCUREMENT").values(
            fulfilment=Fulfilment.ORDERED.value))
    refused = cancel(engine, op, draft_id, version)
    assert isinstance(refused, ToolError) and refused.code is ErrorCode.ILLEGAL_STATE
    assert "already ordered" in refused.message


def test_pickup_moves_only_the_depot_portion_and_the_van_portion_stays(job):
    engine, *_ = job
    done = collect(engine)
    assert not isinstance(done, ToolError), done
    assert [(ln.part_id, ln.qty) for ln in done.lines] == [("PT-01", 1)]
    assert stock(engine, "V-17") == (3, 3) and stock(engine, "DEPOT-MADHAPUR") == (0, 0)
    with engine.begin() as conn:
        rows = conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01")).mappings().all()
    held = sorted((r["warehouse_id"], r["remaining_qty"], r["dispatched_qty"]) for r in rows)
    assert held == [("PROCUREMENT", 1, 0), ("V-17", 1, 1), ("V-17", 2, 0)]
    again = collect(engine, version=2)
    assert not isinstance(again, ToolError) and again.replayed is True
    assert stock(engine, "V-17") == (3, 3)


def propose(engine, draft_id, version, lines):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_completion(
            conn, "T-17", WO, ProposeCompletion(
                ctx=ctx(draft_id, version, turn=turn), actual_lines=lines), PgFences(conn))


def finish(engine, draft_id, version, lines):
    """Propose, read back, confirm by voice and commit a completion."""
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        comp = tools.propose_completion(
            conn, "T-17", WO, ProposeCompletion(
                ctx=ctx(draft_id, version, turn=turn), actual_lines=lines), PgFences(conn))
        assert not isinstance(comp, ToolError), comp
        checked = tools.validate_draft(
            conn, "T-17", WO, ValidateDraft(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn))
        assert checked.ok and not checked.needs_manager, checked
        prep = tools.prepare_confirmation(
            conn, "T-17", WO, PrepareConfirmation(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn))
        win = conn.execute(select(confirmations).where(
            confirmations.c.draft_id == comp.draft_id,
            confirmations.c.closed.is_(False))).mappings().one()
        confirmation.arm_window(conn, "T-17", win["nonce"], turn, PgFences(conn))
        confirm_turn = sessions.advance_turn(conn, "s1")
    reply = commit.confirm_and_commit(engine.begin, "T-17", ConfirmRequest(
        draft_id=comp.draft_id, version=comp.version, nonce=win["nonce"], channel="voice",
        session_id="s1", turn=confirm_turn))
    return prep, reply


USED = [DraftLine(part_id="PT-01", qty=3, warehouse_id="V-17"),
        DraftLine(part_id="PT-01", qty=1, warehouse_id="PROCUREMENT")]


def test_completion_waits_for_the_ordered_portion_and_the_depot_pickup(job):
    engine, op, draft_id, version = job
    not_collected = propose(engine, draft_id, version, USED)
    assert isinstance(not_collected, ToolError) and not_collected.code is ErrorCode.ILLEGAL_STATE
    assert not isinstance(collect(engine), ToolError)
    not_received = propose(engine, draft_id, version, USED)
    assert isinstance(not_received, ToolError) and "not arrived" in not_received.message


def test_completion_of_a_split_part_issues_every_portion_once(job):
    engine, op, draft_id, version = job
    collect(engine)
    with engine.begin() as conn:
        version_now = conn.execute(text(
            "SELECT version FROM work_orders WHERE id = :w"), {"w": WO}).scalar_one()
        done = procurement_wf.mark_received(
            conn, "O-01", WO, op, _order_line_no(conn), version_now)
        assert not isinstance(done, ToolError), done
    unnamed = propose(engine, draft_id, version, [DraftLine(part_id="PT-01", qty=4)])
    assert isinstance(unnamed, ToolError) and unnamed.code is ErrorCode.UNKNOWN_WAREHOUSE
    prep, reply = finish(engine, draft_id, version, USED)
    assert not isinstance(reply, ToolError), reply
    assert "Used 4 Pressure transducer, covered: 3 Van 17 se, 1 Procurement (2 days) se" in (
        prep.readback_text)
    assert stock(engine, "V-17") == (0, 0) and stock(engine, "DEPOT-MADHAPUR") == (0, 0)
    with engine.begin() as conn:
        rows = conn.execute(select(reservation_lines).where(
            reservation_lines.c.part_id == "PT-01")).mappings().all()
    assert sum(r["issued_qty"] for r in rows) == 4 and all(r["remaining_qty"] == 0 for r in rows)
    erp = FakeErpAdapter()
    for event in (f"{op}:authorise", f"{op}:procurement", f"{op}:pickup",
                  f"{reply.receipt.operation_id}:complete"):
        assert dispatcher.deliver(engine, erp, event).state == OutboxStatus.SYNCED, event
    levels = {(lv.warehouse_id, lv.part_id): lv.actual_qty for lv in erp.stock}
    assert levels[("DEPOT-MADHAPUR", "PT-01")] == 0  # the depot portion moved to the van once


def _order_line_no(conn):
    return conn.execute(select(reservation_lines.c.original_line_no).where(
        reservation_lines.c.warehouse_id == "PROCUREMENT")).scalar_one()


def test_using_fewer_than_reserved_releases_the_rest_of_every_portion(job):
    engine, op, draft_id, version = job
    collect(engine)
    with engine.begin() as conn:
        version_now = conn.execute(text(
            "SELECT version FROM work_orders WHERE id = :w"), {"w": WO}).scalar_one()
        procurement_wf.mark_received(conn, "O-01", WO, op, _order_line_no(conn), version_now)
    # One piece less than was reserved in the van: the manager must see the difference.
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        comp = tools.propose_completion(
            conn, "T-17", WO, ProposeCompletion(
                ctx=ctx(draft_id, version, turn=turn),
                actual_lines=[DraftLine(part_id="PT-01", qty=2, warehouse_id="V-17"),
                              DraftLine(part_id="PT-01", qty=1, warehouse_id="PROCUREMENT")]),
            PgFences(conn))
        assert not isinstance(comp, ToolError), comp
        checked = tools.validate_draft(
            conn, "T-17", WO, ValidateDraft(ctx=ctx(comp.draft_id, comp.version, turn=turn)),
            PgFences(conn))
        assert checked.needs_manager
