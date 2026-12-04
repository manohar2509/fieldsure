"""The voice layer writes what was heard, each tool call and each refusal to the timeline."""
import pytest

from services.core.db import seed
from services.core.db.repo import actions, sessions
from services.core.voice.socket import SocketPorts
from services.core.voice.tools import LineIn, SessionRuntime, make_tools
from tests.voice.test_m2_ports_pg import Browser

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


@pytest.fixture()
def rig(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences)
    browser = Browser()
    SocketPorts(browser, rt)  # type: ignore[arg-type]
    return rt, browser, {fn.__name__: fn for fn in make_tools(rt)}


def rows(engine):
    with engine.connect() as conn:
        return actions.for_work_order(conn, "WO-4412")


async def test_heard_text_is_a_row(engine, rig):
    rt, _, _ = rig
    ports = rt.on_call.__self__  # the SocketPorts that installed the hooks
    await ports.transcript("user", "do sensor badlo", True)
    await ports.transcript("model", "Theek hai", True)
    got = rows(engine)
    assert [r["kind"] for r in got] == ["heard"]
    assert got[0]["summary"] == 'Heard: "do sensor badlo"'


async def test_unfinished_speech_is_not_a_row(engine, rig):
    rt, _, _ = rig
    await rt.on_call.__self__.transcript("user", "do sen", False)
    assert rows(engine) == []


async def test_a_tool_call_then_the_server_decision_in_order(engine, rig):
    _, _, tools = rig
    reply = await tools["apply_draft_patch"](
        0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert reply["ok"]
    got = rows(engine)
    assert [(r["kind"], r["outcome"]) for r in got] == [("tool_call", "info"),
                                                       ("decision", "allowed")]
    assert got[0]["summary"].startswith("Asked to change the order: add 500 g")


async def test_a_refusal_is_a_row_with_its_code_and_reaches_the_screen(engine, rig):
    rt, browser, tools = rig
    rt.last_utterance = "teen kilo gas"
    reply = await tools["apply_draft_patch"](
        0, add=[LineIn(part_id="RF-410A", qty=300, warehouse_id="V-17")])
    assert reply["ok"] is False and reply["code"] == "CLARIFY"
    got = rows(engine)
    assert [(r["kind"], r["outcome"], r["code"]) for r in got] == [
        ("tool_call", "info", None), ("decision", "refused", "CLARIFY")]
    assert browser.messages[-1] == {"type": "refusal", "code": "CLARIFY",
                                    "tool": "apply_draft_patch", "heard": "teen kilo gas"}


async def test_a_gate_refusal_is_a_row_too(engine, rig):
    from services.core.voice.tools import make_before_tool_callback

    rt, browser, _ = rig
    callback = make_before_tool_callback(rt)
    tool = type("T", (), {"name": "prepare_confirmation"})()
    reply = await callback(tool, {}, None)
    assert reply is not None and reply["ok"] is False
    got = rows(engine)
    assert [r["kind"] for r in got] == ["tool_call", "decision"]
    assert got[1]["outcome"] == "refused" and got[1]["code"] == reply["code"]
    assert browser.messages[-1]["type"] == "refusal"


async def test_a_read_only_call_leaves_one_row_and_no_refusal_message(engine, rig):
    _, browser, tools = rig
    await tools["get_job_context"]()
    assert [r["kind"] for r in rows(engine)] == ["tool_call"]
    assert browser.messages == []
