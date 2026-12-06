"""CR34 option B: a full cancellation may pass a FAILED authorisation the ERP never recorded."""
import json

from sqlalchemy import select

from services.core.db.tables import outbox
from services.core.domain.vocab import OutboxStatus
from services.worker.erp.base import ErpRejected, ErpUnavailable
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.erp.test_m3_cancellation_erp import _authorise_and_commit, _cancel_and_commit

BOTH = ["RF-410A", "PT-01"]


class RefusingErp(FakeErpAdapter):
    """Refuses the nth reservation, as an ERP with no stock left would."""

    def __init__(self, refuse_call: int):
        super().__init__()
        self.refuse_call = refuse_call
        self.calls = 0

    def reserve(self, event_id, work_order_id, part_id, warehouse_id, qty):
        self.calls += 1
        if self.calls == self.refuse_call:
            raise ErpRejected("not enough stock in the ERP")
        return super().reserve(event_id, work_order_id, part_id, warehouse_id, qty)


def _failed_authorisation(engine, refuse_call=1):
    op, draft, version = _authorise_and_commit(engine, gas_qty=2000)
    erp = RefusingErp(refuse_call)
    assert dispatcher.deliver(engine, erp, f"{op}:authorise").state == OutboxStatus.FAILED
    return op, draft, version, erp


def _row(engine, event_id):
    with engine.begin() as conn:
        return conn.execute(select(outbox).where(outbox.c.event_id == event_id)).mappings().one()


def test_a_full_cancellation_clears_a_refused_authorisation_the_erp_never_recorded(engine):
    auth_op, draft, version, erp = _failed_authorisation(engine)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version, part_ids=BOTH)
    with engine.begin() as conn:
        assert f"{cancel_op}:cancel" in dispatcher.pending_events(conn)
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == OutboxStatus.SYNCED
    row = _row(engine, f"{cancel_op}:cancel")
    assert json.loads(row["erp_ref"])["nothing_in_erp"] is True
    assert row["last_error"] is None
    failed = _row(engine, f"{auth_op}:authorise")
    assert failed["status"] == OutboxStatus.FAILED and "not enough stock" in failed["last_error"]
    assert erp.reservations == {} and erp.quotations == {}


def test_a_partial_cancellation_stays_blocked_behind_the_refused_authorisation(engine):
    auth_op, draft, version, erp = _failed_authorisation(engine)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version)
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == "blocked"
    assert _row(engine, f"{cancel_op}:cancel")["status"] == OutboxStatus.PENDING


def test_a_partly_delivered_authorisation_keeps_blocking_the_cancellation(engine):
    auth_op, draft, version, erp = _failed_authorisation(engine, refuse_call=2)
    assert len(erp.reservations) == 1
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version, part_ids=BOTH)
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == "blocked"


def test_an_unreachable_erp_keeps_the_cancellation_waiting(engine):
    auth_op, draft, version, erp = _failed_authorisation(engine)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version, part_ids=BOTH)

    def down(event_id):
        raise ErpUnavailable("ERP did not answer")

    erp.find_by_event_id = down  # type: ignore[method-assign]
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == "blocked"
    assert _row(engine, f"{cancel_op}:cancel")["status"] == OutboxStatus.PENDING


def test_a_pending_or_synced_authorisation_still_orders_the_cancellation(engine):
    auth_op, draft, version = _authorise_and_commit(engine, gas_qty=2000)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version, part_ids=BOTH)
    erp = FakeErpAdapter()
    with engine.begin() as conn:
        assert f"{cancel_op}:cancel" not in dispatcher.pending_events(conn)
    assert dispatcher.deliver(engine, erp, f"{cancel_op}:cancel").state == "blocked"


def test_the_cancel_delivery_is_idempotent(engine):
    auth_op, draft, version, erp = _failed_authorisation(engine)
    cancel_op, _, _ = _cancel_and_commit(engine, auth_op, 2, draft, version, part_ids=BOTH)
    first = dispatcher.deliver(engine, erp, f"{cancel_op}:cancel")
    second = dispatcher.deliver(engine, erp, f"{cancel_op}:cancel")
    assert first.state == second.state == OutboxStatus.SYNCED
