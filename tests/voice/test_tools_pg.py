"""The tool wrappers and the guard callback on a real Postgres (fences, phases, pricing)."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from services.core.db.repo import sessions, store
from services.core.db.repo.sessions import PgFences
from services.core.domain.state.fences import InMemoryFences
from services.core.platform.stock import StockRefreshError
from services.core.voice.tools import (
    LineIn,
    SessionRuntime,
    make_before_tool_callback,
    make_tools,
)

pytestmark = pytest.mark.integrity


@pytest.fixture()
def rt(conn):
    sessions.open_session(conn, "T-17", "s1")
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", begin=lambda: nullcontext(conn),
                          make_fences=PgFences)


@pytest.fixture()
def tools(rt):
    return {fn.__name__: fn for fn in make_tools(rt)}


def tool(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


async def first_draft(tools) -> dict:
    return await tools["apply_draft_patch"](
        expected_version=0,
        add=[LineIn(part_id="RF-410A", qty=3000), LineIn(part_id="PT-01", qty=1)])


@pytest.mark.asyncio
async def test_ravi_client_cap_refusal_and_valid_revision_reach_the_correct_manager(conn, rt, tools):
    import json

    from services.core.db.repo import auth
    from services.core.voice.socket import resume_summary
    from services.core.workflows import status, views

    auth.update_my_preferences(conn, "T-17", language="te-en")
    rt.last_utterance = "five kilo gas"
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="EV-01", qty=1, warehouse_id="PROCUREMENT"),
        LineIn(part_id="RF-410A", qty=5000, warehouse_id="V-17")])
    assert patched["ok"] and "Request pampaledu" in patched["say_aloud"]
    checked = await tools["validate_draft"](patched["version"])
    assert not checked["ok"] and checked["needs_manager"]
    assert "Request pampaledu" in checked["say_aloud"]
    refused = await tools["request_approval"](patched["version"])
    assert refused["code"] == "CLIENT_CAP_EXCEEDED" and not refused["approval_requested"]
    assert refused["phase"] == "DRAFTING" and "Request pampaledu" in refused["say_aloud"]
    draft = store.current_draft(conn, "WO-4412")
    assert views.draft_view(conn, "T-17", draft.id).approvals == []
    assert not status.pending(conn, "M-03").items
    context = await tools["get_job_context"]()
    assert "Request pampaledu" in context["draft"]["say_aloud"]
    summary = resume_summary(json.dumps(context), "renew", "te-en")
    assert "Request pampaledu" in summary and "Ignore older claims" in summary

    rt.last_utterance = "two kilo gas"
    revised = await tools["apply_draft_patch"](patched["version"], set_qty={"RF-410A": 2000})
    accepted = await tools["request_approval"](revised["version"])
    assert accepted["ok"] and accepted["approval_requested"]
    assert accepted["phase"] == "AWAITING_APPROVAL"
    queue = status.pending(conn, "M-03")
    assert len(queue.items) == 1 and queue.items[0].version == revised["version"]
    assert queue.items[0].work_order_id == "WO-4412"


@pytest.mark.asyncio
async def test_yes_to_gas_type_does_not_create_a_draft(conn, rt, tools):
    rt.last_utterance = "అవును."
    reply = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=5000, warehouse_id="V-17")])
    assert reply["code"] == "CLARIFY" and reply["phase"] == "IDLE"
    assert store.current_draft(conn, "WO-4412") is None


@pytest.mark.asyncio
async def test_stock_source_block_does_not_hide_the_client_limit(rt, tools):
    rt.last_utterance = "five kilo gas"
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=5000, warehouse_id="DEPOT-MADHAPUR")])
    assert "Client ki limit se upar" in patched["say_aloud"]
    refused = await tools["request_approval"](patched["version"])
    assert refused["code"] == "INSUFFICIENT_STOCK" and not refused["approval_requested"]
    assert "Client ki limit se upar" in refused["say_aloud"]


# ---- the guard callback ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_tool_that_is_not_legal_in_this_phase_is_answered_without_running(rt):
    reply = await make_before_tool_callback(rt)(tool("request_approval"), {}, None)
    assert reply["code"] == "ILLEGAL_STATE" and reply["phase"] == "IDLE"
    assert "apply_draft_patch" in reply["allowed_tools"]
    assert "request_approval" not in reply["allowed_tools"]


@pytest.mark.asyncio
async def test_a_legal_tool_passes_the_guard(rt):
    assert await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None) is None
    assert await make_before_tool_callback(rt)(tool("get_job_context"), {}, None) is None


@pytest.mark.asyncio
async def test_job_context_and_validation_refresh_stock_and_report_the_source(rt, tools):
    calls = []

    class Refresher:
        def refresh(self, work_order_id):
            calls.append(work_order_id)
            return True

    rt.stock_refresher = Refresher()
    context = await tools["get_job_context"]()
    assert context["ok"] and context["stock_source"] == "fresh_mirror"
    patched = await tools["apply_draft_patch"](
        expected_version=0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    result = await tools["validate_draft"](patched["version"])
    assert result["ok"] and result.get("stock_source") == "fresh_mirror", result
    assert calls == ["WO-4412", "WO-4412"]


@pytest.mark.asyncio
async def test_failed_stock_refresh_stops_context_and_validation_without_mutating_the_draft(
    rt, tools,
):
    class Offline:
        def refresh(self, work_order_id):
            raise StockRefreshError("Live stock could not be checked. Please wait and try again.")

    rt.stock_refresher = Offline()
    assert (await tools["get_job_context"]())["code"] == "STOCK_UNAVAILABLE"
    patched = await first_draft(tools)
    result = await tools["validate_draft"](patched["version"])
    assert result["code"] == "STOCK_UNAVAILABLE"
    with rt.begin() as conn:
        draft = store.current_draft(conn, rt.work_order_id)
        assert draft.state.version == patched["version"]


@pytest.mark.asyncio
async def test_there_is_no_commit_tool_for_the_guard_to_allow(rt):
    for name in ("commit", "commit_draft", "approve"):
        reply = await make_before_tool_callback(rt)(tool(name), {}, None)
        assert reply["code"] == "ILLEGAL_STATE", name


@pytest.mark.asyncio
async def test_a_call_from_a_replaced_session_is_stale(conn, rt):
    sessions.open_session(conn, "T-17", "s2")  # the technician reconnected
    reply = await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None)
    assert reply["code"] == "STALE_SESSION" and reply["allowed_tools"]


@pytest.mark.asyncio
async def test_a_call_from_before_the_technician_spoke_again_is_stale(conn, rt):
    sessions.advance_turn(conn, "s1")  # the fence moves on
    reply = await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None)
    assert reply["code"] == "STALE_TURN" and reply["allowed_tools"]
    rt.user_spoke(1)
    rt.model_event()  # a new response under the new turn is fine
    assert await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None) is None


@pytest.mark.asyncio
async def test_the_guard_and_the_domain_agree_on_the_phase_after_a_patch(rt, tools):
    await first_draft(tools)
    reply = await make_before_tool_callback(rt)(tool("get_operation_status"), {}, None)
    assert reply is None  # legal in any phase
    reply = await make_before_tool_callback(rt)(tool("propose_cancellation"), {}, None)
    assert reply["phase"] == "DRAFTING" and reply["code"] == "ILLEGAL_STATE"


# ---- the tools ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_job_context_uses_the_server_side_actor_and_work_order(tools):
    reply = await tools["get_job_context"]()
    assert reply["ok"] and reply["work_order_id"] == "WO-4412" and reply["serial_no"] == "VRF-02"
    assert reply["allowed_tools"] and "apply_draft_patch" in reply["allowed_tools"]


@pytest.mark.asyncio
async def test_another_technicians_job_is_not_assigned(conn):
    rt = SessionRuntime("T-22", "WO-4412", "VRF-02", "s9", begin=lambda: nullcontext(conn),
                        make_fences=PgFences)
    reply = await {fn.__name__: fn for fn in make_tools(rt)}["get_job_context"]()
    assert reply["ok"] is False and reply["code"] == "NOT_ASSIGNED"
    assert reply["allowed_tools"]  # even a refusal says what is legal


@pytest.mark.asyncio
async def test_resolve_part_uses_the_serial_number_of_the_job(tools):
    reply = await tools["resolve_part"]("pressure sensor")
    assert reply["status"] == "resolved" and reply["candidates"][0]["part_id"] == "PT-01"
    assert reply["phase"] == "IDLE" and reply["allowed_tools"]


@pytest.mark.asyncio
async def test_resolve_part_on_equipment_with_two_sensors_is_a_question(conn):
    rt = SessionRuntime("T-17", "WO-4420", "VRF-05", "s1", begin=lambda: nullcontext(conn),
                        make_fences=PgFences)
    sessions.open_session(conn, "T-17", "s1")
    reply = await {fn.__name__: fn for fn in make_tools(rt)}["resolve_part"]("pressure sensor")
    assert reply["status"] == "ambiguous"
    assert {c["part_id"] for c in reply["candidates"]} == {"PT-S", "PT-D"}


@pytest.mark.asyncio
async def test_the_first_patch_creates_a_priced_draft(tools):
    reply = await first_draft(tools)
    assert reply["ok"] and reply["version"] == 1 and reply["changed"]
    gas = next(ln for ln in reply["lines"] if ln["part_id"] == "RF-410A")
    assert gas["coverage"] in {"covered", "excluded", "unknown"}  # set by the server
    assert isinstance(gas["amount_paise"], int) and isinstance(gas["rate_paise"], int)
    assert reply["phase"] == "DRAFTING" and "apply_draft_patch" in reply["allowed_tools"]


@pytest.mark.asyncio
async def test_a_second_patch_with_the_right_version_works_and_the_wrong_one_is_stale(tools):
    v1 = await first_draft(tools)
    v2 = await tools["apply_draft_patch"](expected_version=v1["version"],
                                          set_qty={"RF-410A": 2500})
    assert v2["ok"] and v2["version"] == 2
    stale = await tools["apply_draft_patch"](expected_version=1, set_qty={"RF-410A": 2000})
    assert stale["ok"] is False and stale["code"] == "STALE_VERSION"
    assert stale["current_version"] == 2 and stale["allowed_tools"]


@pytest.mark.asyncio
async def test_a_patch_with_no_draft_but_a_version_is_stale(tools):
    reply = await tools["apply_draft_patch"](
        expected_version=5, add=[LineIn(part_id="PT-01", qty=1)])
    assert reply["code"] == "STALE_VERSION"


@pytest.mark.asyncio
async def test_a_rejection_from_the_domain_carries_the_legal_tools(tools):
    reply = await tools["apply_draft_patch"](
        expected_version=0, add=[LineIn(part_id="RF-410A", qty=99999)])
    assert reply["code"] == "QTY_OUT_OF_RANGE" and reply["allowed_tools"]


@pytest.mark.asyncio
async def test_the_domain_checks_the_fence_again_at_the_mutation(conn, rt, tools):
    """The callback passed, then the technician spoke: the mutation itself still refuses."""
    sessions.advance_turn(conn, "s1")
    reply = await tools["apply_draft_patch"](expected_version=0,
                                             add=[LineIn(part_id="PT-01", qty=1)])
    assert reply["code"] == "STALE_TURN"


@pytest.mark.asyncio
async def test_in_memory_fences_work_in_the_same_wrappers(conn):
    fences = InMemoryFences()
    fences.open_session("T-17", "s1")
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", begin=lambda: nullcontext(conn),
                        make_fences=lambda c: fences)
    reply = await {fn.__name__: fn for fn in make_tools(rt)}["apply_draft_patch"](
        expected_version=0, add=[LineIn(part_id="PT-01", qty=1)])
    assert reply["ok"]
    fences.advance_turn("s1")
    rt.user_spoke(1)
    stale = await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None)
    assert stale["code"] == "STALE_TURN"  # the old response's call
    rt.model_event()  # a new response starts under the new turn
    assert await make_before_tool_callback(rt)(tool("apply_draft_patch"), {}, None) is None


# ---- the repeat-repair sentence (say_aloud) ------------------------------------------------

@pytest.mark.asyncio
async def test_validate_draft_carries_the_server_sentence_for_a_repeat_repair(rt, conn):
    from sqlalchemy import text
    conn.execute(text("UPDATE users SET language='hi-en' WHERE id='T-17'"))
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
    reply = await tools["validate_draft"](patched["version"])
    assert reply["say_aloud"].startswith("Pressure transducer 19 din pehle badla tha. Manager dekhega.")
    assert "WO-4301" not in reply["say_aloud"] and "R06" not in reply["say_aloud"]


@pytest.mark.asyncio
async def test_validate_draft_has_no_sentence_without_a_flag(rt):
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    reply = await tools["validate_draft"](patched["version"])
    assert reply["ok"] and not any(f["rule"] == "R06" for f in reply["findings"])
    assert "say_aloud" not in reply


# ---- fewer model turns: batched calls and the check that follows a patch --------------------

@pytest.mark.asyncio
async def test_resolve_part_takes_every_part_of_the_request_in_one_call(tools):
    reply = await tools["resolve_part"]("expansion valve", 0, also=["pressure sensor", "gas"])
    assert reply["ok"] and [r["status"] for r in reply["results"]] == ["resolved"] * 3
    assert [r["candidates"][0]["part_id"] for r in reply["results"]] == [
        "EV-01", "PT-01", "RF-410A"]
    assert reply["phase"] == "IDLE" and reply["allowed_tools"]


@pytest.mark.asyncio
async def test_a_patch_reply_already_carries_the_check_result(tools):
    reply = await tools["apply_draft_patch"](expected_version=0, add=[
        LineIn(part_id="RF-410A", qty=3000, warehouse_id="DEPOT-MADHAPUR"),
        LineIn(part_id="PT-01", qty=1)])
    assert reply["ok"] and reply["version"] == 1
    # the named source holds no gas, so the check blocks and says where stock is
    assert any(f["severity"] == "block" and f["options"] for f in reply["findings"])
    checked = await tools["validate_draft"](reply["version"])  # the version did not move
    assert checked["findings"] == reply["findings"]


@pytest.mark.asyncio
async def test_a_refused_patch_has_no_check_result(tools):
    reply = await tools["apply_draft_patch"](expected_version=5, add=[LineIn(
        part_id="PT-01", qty=1)])
    assert reply["ok"] is False and "findings" not in reply


@pytest.mark.asyncio
async def test_choose_option_applies_each_choice_in_order_and_stops_at_the_first_refusal(tools):
    from services.core.voice.tools import SourceChoice

    v1 = await tools["apply_draft_patch"](expected_version=0, add=[
        LineIn(part_id="RF-410A", qty=2000), LineIn(part_id="PT-01", qty=1)])
    done = await tools["choose_option"](v1["version"], "RF-410A", "V-17",
                                        also=[SourceChoice(part_id="PT-01",
                                                           warehouse_id="DEPOT-MADHAPUR")])
    assert done["ok"]
    got = {ln["part_id"]: ln["warehouse_id"] for ln in done["lines"]}
    assert got == {"RF-410A": "V-17", "PT-01": "DEPOT-MADHAPUR"}
    refused = await tools["choose_option"](done["version"], "RF-410A", "NOPE",
                                           also=[SourceChoice(part_id="PT-01",
                                                              warehouse_id="PROCUREMENT")])
    assert refused["ok"] is False


@pytest.mark.asyncio
async def test_automatic_and_pending_turns_cannot_patch_but_fresh_speech_can(conn, rt):
    from services.core.voice.guardrails import READ_TOOLS

    callback = make_before_tool_callback(rt)
    rt.permitted_tools = READ_TOOLS
    refused = await callback(tool("apply_draft_patch"), {}, None)
    assert refused["code"] == "CLARIFY"
    assert store.current_draft(conn, rt.work_order_id) is None
    functions = {fn.__name__: fn for fn in make_tools(rt)}
    direct = await functions["apply_draft_patch"](0, add=[LineIn(part_id="PT-01", qty=1)])
    assert direct["code"] == "CLARIFY"
    assert store.current_draft(conn, rt.work_order_id) is None
    assert await callback(tool("get_job_context"), {}, None) is None
    rt.accept_input("one pressure sensor")
    assert await callback(tool("apply_draft_patch"), {}, None) is None
    functions = {fn.__name__: fn for fn in make_tools(rt)}
    result = await functions["apply_draft_patch"](0, add=[LineIn(part_id="PT-01", qty=1)])
    assert result["changed"]


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", [False, True], ids=["stale-turn", "stale-session"])
async def test_interaction_denial_preserves_stale_error(conn, rt, replacement):
    from services.core.voice.guardrails import READ_TOOLS

    callback = make_before_tool_callback(rt)
    functions = {fn.__name__: fn for fn in make_tools(rt)}
    rt.permitted_tools = READ_TOOLS
    if replacement:
        sessions.open_session(conn, rt.actor_id, "replacement")
        expected = "STALE_SESSION"
    else:
        sessions.advance_turn(conn, "s1")
        expected = "STALE_TURN"
    assert (await callback(tool("apply_draft_patch"), {}, None))["code"] == expected
    assert (await functions["apply_draft_patch"](0, add=[
        LineIn(part_id="PT-01", qty=1)]))["code"] == expected
    assert store.current_draft(conn, rt.work_order_id) is None
