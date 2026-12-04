"""Tool calls and refusals reach the timeline hooks and the screen. Fakes only; the rows
themselves are tested on Postgres in tests/integrity/test_agent_actions.py."""
from __future__ import annotations

import pytest

from services.core.voice.action_text import describe_call
from services.core.voice.tools import SessionRuntime, make_tools

pytestmark = pytest.mark.asyncio


def runtime() -> SessionRuntime:
    return SessionRuntime("T-17", "WO-4412", "VRF-05", "s1",
                          begin=lambda: None,  # type: ignore[arg-type,return-value]
                          make_fences=lambda c: None)  # type: ignore[arg-type,return-value]


async def test_observer_gets_the_reply_of_a_tool_call():
    rt = runtime()
    seen: list[tuple] = []

    async def on_tool(name, args, reply):
        seen.append((name, reply["code"]))
    rt.on_tool = on_tool
    await rt.observe("apply_draft_patch", {}, {"ok": False, "code": "CLARIFY"})
    assert seen == [("apply_draft_patch", "CLARIFY")]


async def test_a_broken_observer_never_breaks_the_tool():
    rt = runtime()

    async def boom(*_):
        raise RuntimeError("x")
    rt.on_tool = boom
    rt.on_call = boom
    await rt.observe("x", {}, {"ok": False, "code": "CLARIFY"})
    await rt.begin_call("x", {})


async def test_a_reply_that_is_not_a_dict_is_ignored():
    rt = runtime()
    rt.on_tool = None
    await rt.observe("x", {}, "text")


async def test_wrapped_tools_call_the_hooks_in_order_and_keep_their_names():
    rt = runtime()
    order: list[str] = []

    async def on_call(name, args):
        order.append("call:" + name)

    async def on_tool(name, args, reply):
        order.append("reply:" + name)
    rt.on_call, rt.on_tool = on_call, on_tool
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    assert len(tools) == 11
    # An unknown job: the tool answers without a database, which is enough to see the order.
    with pytest.raises(Exception):  # noqa: B017, PT011  (rt.begin is None)
        await tools["get_job_context"]()
    assert order == ["call:get_job_context"]


def test_tool_calls_read_in_plain_words():
    from services.core.domain.results import PartInfo
    parts = {"RF-410A": PartInfo(part_id="RF-410A", name="R410A gas", unit="g",
                                 min_qty=1, max_qty=20000)}
    text = describe_call("apply_draft_patch",
                         {"add": [{"part_id": "RF-410A", "qty": 3000}]}, parts)
    assert text == "Asked to change the order: add 3 kg R410A gas"
    assert describe_call("request_approval", {}, parts) == "Asked for the manager's approval"
    assert "unknown" in describe_call("apply_draft_patch",
                                      {"add": [{"part_id": "ZZ", "qty": 1}]}, parts)
    assert describe_call("mystery", {}, parts) == "Called mystery"
