"""S1e on real Postgres: the ERP refuses the reservation after FieldSure committed."""
import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo import erp_deliveries, sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import outbox
from services.core.domain.contracts import DraftLine, ErrorCode, ProposeCompletion, ToolError
from services.core.domain.office_hold import COMPLETION_REFUSED, refused_line
from services.core.domain.vocab import OutboxStatus
from services.core.voice.tools import add_office_hold
from services.core.workflows import erp_deliveries as ops_deliveries
from services.core.workflows import tools
from services.worker.erp.base import ErpRejected
from services.worker.erp.fake import FakeErpAdapter
from services.worker.outbox import dispatcher
from tests.integrity.helpers import collect, ctx
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity


class RefusingErp(FakeErpAdapter):
    def reserve(self, *args, **kwargs):
        raise ErpRejected("Insufficient stock for PT-01 in Madhapur depot")


@pytest.fixture()
def authorised(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    return engine, *_authorise(engine)


def complete(engine, draft_id, version):
    with engine.begin() as conn:
        turn = sessions.advance_turn(conn, "s1")
        return tools.propose_completion(
            conn, "T-17", "WO-4412",
            ProposeCompletion(
                ctx=ctx(draft_id, version, turn=turn),
                actual_lines=[DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
                              DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")]),
            PgFences(conn))


def test_refused_reservation_fails_the_delivery_and_is_found(authorised):
    engine, op, _, _ = authorised
    with engine.begin() as conn:
        assert erp_deliveries.refused_authorisation(conn, "WO-4412") is None
    assert dispatcher.deliver(engine, RefusingErp(), f"{op}:authorise").state == "FAILED"
    with engine.begin() as conn:
        found = erp_deliveries.refused_authorisation(conn, "WO-4412")
        assert found == {"event_id": f"{op}:authorise",
                         "last_error": "Insufficient stock for PT-01 in Madhapur depot"}
        assert erp_deliveries.refused_authorisation(conn, "WO-9999") is None


def test_completion_is_refused_while_the_office_has_not_reserved(authorised):
    engine, op, draft_id, version = authorised
    dispatcher.deliver(engine, RefusingErp(), f"{op}:authorise")
    result = complete(engine, draft_id, version)
    assert isinstance(result, ToolError)
    assert result.code == ErrorCode.ILLEGAL_STATE
    assert result.message == COMPLETION_REFUSED


def test_completion_is_allowed_before_failure_and_after_ops_retry(authorised):
    engine, op, draft_id, version = authorised
    assert not isinstance(collect(engine), ToolError)
    assert not isinstance(complete(engine, draft_id, version), ToolError)
    dispatcher.deliver(engine, RefusingErp(), f"{op}:authorise")
    assert isinstance(complete(engine, draft_id, version), ToolError)
    with engine.begin() as conn:
        assert not isinstance(ops_deliveries.retry(conn, "O-01", f"{op}:authorise"), ToolError)
    assert dispatcher.deliver(engine, FakeErpAdapter(), f"{op}:authorise").state == (
        OutboxStatus.SYNCED)
    with engine.begin() as conn:
        assert erp_deliveries.refused_authorisation(conn, "WO-4412") is None
    assert not isinstance(complete(engine, draft_id, version), ToolError)


def test_the_voice_reply_carries_the_true_sentence_in_each_language(authorised):
    engine, op, _, _ = authorised
    with engine.begin() as conn:
        quiet: dict = {}
        add_office_hold(conn, "WO-4412", "en", quiet)
        assert quiet == {}
    dispatcher.deliver(engine, RefusingErp(), f"{op}:authorise")
    for language in ("en", "hi-en", "te-en"):
        with engine.begin() as conn:
            reply: dict = {"ok": True}
            add_office_hold(conn, "WO-4412", language, reply)
        assert reply["office_hold"] == refused_line(language)
    with engine.begin() as conn:
        denied: dict = {"ok": False}
        add_office_hold(conn, "WO-4412", "en", denied)
        assert "office_hold" not in denied


def test_a_synced_delivery_is_never_reported_as_refused(authorised):
    engine, op, _, _ = authorised
    dispatcher.deliver(engine, FakeErpAdapter(), f"{op}:authorise")
    with engine.begin() as conn:
        assert erp_deliveries.refused_authorisation(conn, "WO-4412") is None
        row = conn.execute(select(outbox.c.status).where(
            outbox.c.event_id == f"{op}:authorise")).scalar_one()
        assert row == OutboxStatus.SYNCED
