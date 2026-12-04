"""Cancellation through actual Voice tools/ports and Postgres, with fake browser only."""
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.tables import confirmations, inventory
from services.core.domain.results import ConfirmRequest
from services.core.voice import messages as m
from services.core.voice.socket import SocketPorts
from services.core.voice.tools import LineIn, SessionRuntime, make_tools
from services.core.workflows.commit import confirm_and_commit

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


@pytest.fixture()
def rt(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences)


def spoke(rt, phrase):
    with rt.begin() as conn:
        turn = sessions.advance_turn(conn, rt.session_id)
    rt.user_spoke(turn)
    rt.capture_input(phrase, turn)
    rt.model_event()


async def authorise(rt, tools):
    spoke(rt, "gas 500 grams")
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert patched["ok"]
    prompt = await tools["prepare_confirmation"](patched["version"])
    assert prompt["ok"]
    reply = confirm_and_commit(rt.begin, rt.actor_id, ConfirmRequest(
        draft_id=patched["draft_id"], version=patched["version"],
        hash=patched["canonical_hash"], channel="tap"))
    assert reply.ok
    return patched


async def test_cancel_proposal_correction_fresh_spoken_commit_and_receipts(rt):
    tools = {function.__name__: function for function in make_tools(rt)}
    source = await authorise(rt, tools)
    context = await tools["get_job_context"]()
    assert context["source_operation_id"] == "OP-" + source["draft_id"]
    spoke(rt, "gas 250 grams cancel")
    wrong = await tools["propose_cancellation"](source["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"], {"RF-410A": 300})
    assert wrong["code"] == "CLARIFY"
    with rt.begin() as conn:
        assert store.current_draft(conn, rt.work_order_id).kind == "authorise"
    proposed = await tools["propose_cancellation"](source["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"], {"RF-410A": 250})
    assert proposed["ok"] and proposed["version"] == 1
    spoke(rt, "gas 300 grams cancel")
    corrected = await tools["propose_cancellation"](proposed["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"], {"RF-410A": 300})
    assert corrected["ok"] and corrected["version"] == 2
    prompt = await tools["prepare_confirmation"](corrected["version"])
    assert prompt["ok"]
    with rt.begin() as conn:
        window = conn.execute(select(confirmations).where(
            confirmations.c.draft_id == corrected["draft_id"],
            confirmations.c.closed.is_(False))).mappings().one()
    sent = []

    class Browser:
        async def send_json(self, message):
            sent.append(message)
    ports = SocketPorts(Browser(), rt)
    signals = []
    ports.gateway = SimpleNamespace(feed=signals.append)
    await ports.arm_window(m.ArmWindow(window["nonce"], corrected["draft_id"], 2, 0))
    spoke(rt, "haan confirm")
    action = m.SubmitConfirmation(window["nonce"], corrected["draft_id"], 2, rt.turn, "voice")
    await ports.submit_confirmation(action)
    await ports.submit_confirmation(action)
    assert not sent
    assert signals[-1].kind == "commit.done" and signals[-1].data["outcome"] == "LINES_CANCELLED"
    current = await tools["get_operation_status"]()
    assert current["outcome"] == "LINES_CANCELLED"
    assert current["receipt"]["released_paise"] == 96000
    assert current["receipt"]["remaining_total_paise"] == 64000
    original = await tools["get_operation_status"](context["source_operation_id"])
    assert original["outcome"] == "REPAIR_AUTHORISED" and original["receipt"]["total_paise"] == 160000
    with rt.begin() as conn:
        stock = conn.execute(select(inventory).where(inventory.c.part_id == "RF-410A",
            inventory.c.warehouse_id == "V-17")).mappings().one()
        assert stock["on_hand"] == 5000 and stock["reserved"] == 200


async def test_omitted_cancellation_amount_requires_no_spoken_number_and_keeps_revisions(rt):
    tools = {function.__name__: function for function in make_tools(rt)}
    source = await authorise(rt, tools)
    context = await tools["get_job_context"]()
    spoke(rt, "gas 250 grams cancel")
    refused = await tools["propose_cancellation"](source["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"])
    assert refused["code"] == "CLARIFY"
    spoke(rt, "gas cancel karo")
    stale = await tools["propose_cancellation"](source["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"] + 1)
    assert stale["code"] == "STALE_VERSION"
    full = await tools["propose_cancellation"](source["version"], ["RF-410A"],
        context["source_operation_id"], context["work_order_version"])
    assert full["ok"] and full["lines"][0]["qty"] == 500
