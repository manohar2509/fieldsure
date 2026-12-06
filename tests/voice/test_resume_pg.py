"""Leave and re-enter a job on real Postgres: what the first turn of the new session says."""
import asyncio
import json

import pytest

from services.core.db import seed
from services.core.db.repo import sessions
from services.core.domain.contracts import (
    DraftLine,
    PrepareConfirmation,
    RequestApproval,
    ToolError,
    ValidateDraft,
)
from services.core.domain.results import ApprovalDecisionRequest
from services.core.voice.messages import Mode
from services.core.voice.socket import SocketPorts
from services.core.voice.tools import LineIn, SessionRuntime, make_tools
from services.core.workflows import approvals
from services.core.workflows import tools as wf
from tests.integrity.helpers import ctx, patch

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


class Browser:
    async def send_json(self, message):
        pass


@pytest.fixture()
def rt(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences)


async def reenter(engine, reason="connect"):
    """What a fresh socket does after the old one is gone."""
    fresh = SessionRuntime("T-17", "WO-4412", "VRF-02", "", engine.begin, sessions.PgFences)
    _, summary = await SocketPorts(Browser(), fresh).new_live_session(reason, Mode.LISTENING)
    return summary


async def make_draft(rt):
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](
        0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert patched["ok"]
    return tools, patched


async def test_drafting_reentry_names_the_parts(rt, engine):
    await make_draft(rt)
    summary = await reenter(engine)
    assert "Current draft items" in summary and "RF-410A" in summary or "500" in summary
    ctx = json.loads(summary.split("Authoritative job context: ", 1)[1])
    assert ctx["draft_id"] and ctx["phase"] == "DRAFTING"


async def test_renewal_keeps_conversation_identity_but_releases_old_safety_binding(rt):
    from sqlalchemy import select

    from services.core.db.tables import voice_connections, voice_conversations

    ports = SocketPorts(Browser(), rt)
    rt.session_id, _ = await ports.new_live_session("renew", Mode.LISTENING)
    old_session, conversation = rt.session_id, rt.conversation_id
    rt.session_id, _ = await ports.new_live_session("renew", Mode.LISTENING)
    assert rt.session_id != old_session and rt.conversation_id == conversation
    with rt.begin() as conn:
        assert conn.execute(select(voice_connections.c.released_at).where(
            voice_connections.c.session_id == old_session)).scalar_one() is not None
        assert conn.execute(select(voice_conversations.c.owner_session_id).where(
            voice_conversations.c.id == conversation)).scalar_one() == rt.session_id


async def test_validated_reentry_names_the_parts(rt, engine):
    tools, patched = await make_draft(rt)
    await tools["validate_draft"](patched["version"])
    assert "Current draft items" in await reenter(engine)


async def test_opening_catalogue_excludes_other_equipment_parts(rt, engine):
    from services.core.db import seed_dashboard

    with engine.begin() as conn:
        seed_dashboard.reset_demo(conn)
    fresh = SessionRuntime("T-17", "WO-4420", "VRF-05", "", engine.begin, sessions.PgFences)
    _, summary = await SocketPorts(Browser(), fresh).new_live_session("connect", Mode.LISTENING)
    context = json.loads(summary.split("Authoritative job context: ", 1)[1])
    assert {p["part_id"] for p in context["fitted_parts"]} == {"PT-S", "PT-D", "RF-410A"}
    assert "Fan motor" not in str(context) and "Filter drier" not in str(context)
    assert "CT-01" not in str(context) and "EV-01" not in str(context)


async def test_readback_reentry_names_the_parts(rt, engine):
    tools, patched = await make_draft(rt)
    await tools["validate_draft"](patched["version"])
    prompt = await tools["prepare_confirmation"](patched["version"])
    assert prompt["phase"] == "READING_BACK"
    summary = await reenter(engine)
    assert "Current draft items" in summary
    assert "NEW open job" not in summary


async def test_race_leave_during_patch_never_tells_the_model_the_draft_is_empty(rt, engine):
    """If the old session's patch was acknowledged, the new first turn must contain it."""
    for _ in range(15):
        with engine.begin() as conn:
            seed.reset(conn)
            sessions.open_session(conn, "T-17", "s1")
        tools = {fn.__name__: fn for fn in make_tools(rt)}
        patch = asyncio.create_task(tools["apply_draft_patch"](
            0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")]))
        summary = await reenter(engine)
        result = await patch
        if result["ok"]:
            assert "Current draft items" in summary, summary[:300]
        else:
            assert result["code"] == "STALE_SESSION"


# ---- the states after validate: approval, read-back, authorised, cancel draft -------------


def _hero_until(engine, stage):
    """The 2 kg gas plus sensor job, stopped at `stage` (awaiting, approved, readback)."""
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        d = patch(conn, sessions.PgFences(conn), add=[
            DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
        assert d.ok
        assert wf.validate_draft(conn, "T-17", "WO-4412", ValidateDraft(
            ctx=ctx(d.draft_id, d.version)), sessions.PgFences(conn)).needs_manager
        assert wf.request_approval(conn, "T-17", "WO-4412", RequestApproval(
            ctx=ctx(d.draft_id, d.version)), sessions.PgFences(conn)).ok
        if stage == "awaiting":
            return
        dec = approvals.decide(conn, "M-03", d.draft_id, ApprovalDecisionRequest(
            version=d.version, hash=d.canonical_hash, decision="approved"))
        assert not isinstance(dec, ToolError), dec
        if stage == "readback":
            assert wf.prepare_confirmation(conn, "T-17", "WO-4412", PrepareConfirmation(
                ctx=ctx(d.draft_id, d.version)), sessions.PgFences(conn)).ok


@pytest.mark.parametrize("stage", ["awaiting", "approved", "readback"])
async def test_every_phase_reentry_still_carries_the_draft_items(engine, stage):
    _hero_until(engine, stage)
    summary = await reenter(engine)
    assert "Current draft items: 2000 g R410A" in summary or "2000" in summary.split(
        "Authoritative")[0], summary[:700]


async def test_open_cancel_draft_reentry_says_what_is_being_cancelled(engine):
    from tests.voice.test_m3_cancellation_voice import _authorise_hero
    op_id, auth_version, turn = _authorise_hero(engine)
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences,
                        turn=turn, response_turn=turn, response_open=True)
    rt.last_utterance = "dedh kilo"
    made = await {f.__name__: f for f in make_tools(rt)}["propose_cancellation"](
        expected_version=auth_version, original_operation_id=op_id,
        expected_work_order_version=2, part_ids=["RF-410A"], quantities={"RF-410A": 1500})
    assert made["ok"], made
    summary = await reenter(engine)
    head = summary.split("Authoritative job context: ")[0]
    assert "RF-410A" in head or "R410A" in head, head


async def test_get_job_context_tool_returns_the_draft_lines(rt):
    tools, _ = await make_draft(rt)
    reply = await tools["get_job_context"]()
    assert reply["draft"]["lines"] == [{"part_id": "RF-410A", "name": "R410A refrigerant gas",
                                         "qty": 500, "unit": "g", "warehouse_id": "V-17"}]
    assert reply["draft"]["phase"] == "DRAFTING" and reply["draft"]["version"] == 1


async def test_get_job_context_tool_says_no_draft_only_when_there_is_none(rt):
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    assert (await tools["get_job_context"]())["draft"] is None


async def test_first_turn_context_has_the_draft_object_and_tells_the_model_not_to_say_empty(
        rt, engine):
    await make_draft(rt)
    summary = await reenter(engine)
    ctx = json.loads(summary.split("Authoritative job context: ", 1)[1])
    assert ctx["draft"]["lines"][0]["qty"] == 500
    assert "never say the draft is empty" in summary


async def test_first_turn_without_a_draft_has_no_draft_note(engine):
    with engine.begin() as conn:
        seed.reset(conn)
    summary = await reenter(engine)
    assert "never say the draft is empty" not in summary
    assert "New open job with no draft yet" in summary


async def test_approval_during_session_capture_survives_worker_return(engine, monkeypatch):
    _hero_until(engine, "awaiting")
    fresh = SessionRuntime("T-17", "WO-4412", "VRF-02", "", engine.begin, sessions.PgFences)
    fresh.opening_approval = ("old-session-draft", 99)
    real_to_thread = asyncio.to_thread

    async def race(function, *args, **kwargs):
        assert fresh.opening_wait and fresh.opening_approval is None
        snapshot = await real_to_thread(function, *args, **kwargs)
        _, _, awaited = snapshot
        assert awaited is not None
        fresh.opening_event("approval.decided", *awaited, "approved")
        return snapshot

    monkeypatch.setattr(asyncio, "to_thread", race)
    await SocketPorts(Browser(), fresh).new_live_session("reconnect", Mode.LISTENING)
    assert not fresh.opening_wait
    assert fresh.opening_approval is None
    assert not fresh.opening_capture and not fresh.opening_events
