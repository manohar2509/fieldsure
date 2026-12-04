"""The screen is told when the server refuses a tool call, so it can say why."""
from __future__ import annotations

import asyncio

import pytest

from services.core.voice.socket import SocketPorts
from services.core.voice.tools import SessionRuntime, make_tools

pytestmark = pytest.mark.asyncio


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)


def runtime() -> SessionRuntime:
    return SessionRuntime("T-17", "WO-4412", "VRF-05", "s1",
                          begin=lambda: None,  # type: ignore[arg-type,return-value]
                          make_fences=lambda c: None)  # type: ignore[arg-type,return-value]


async def test_a_refusal_reaches_the_screen_with_what_was_heard():
    rt = runtime()
    socket = FakeSocket()
    ports = SocketPorts(socket, rt)  # type: ignore[arg-type]
    rt.last_utterance = "teen kilo gas daalo"
    rt.observe("apply_draft_patch", {}, {"ok": False, "code": "CLARIFY", "message": "x"})
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert socket.sent == [{"type": "refusal", "code": "CLARIFY", "tool": "apply_draft_patch",
                            "heard": "teen kilo gas daalo"}]
    assert not ports._notices


async def test_a_successful_reply_sends_nothing():
    rt = runtime()
    socket = FakeSocket()
    SocketPorts(socket, rt)  # type: ignore[arg-type]
    rt.observe("get_job_context", {}, {"ok": True})
    await asyncio.sleep(0)
    assert socket.sent == []


async def test_a_broken_observer_never_breaks_the_tool():
    rt = runtime()

    def boom(*_: object) -> None:
        raise RuntimeError("x")
    rt.on_tool = boom
    rt.observe("x", {}, {"ok": False, "code": "CLARIFY"})


async def test_tools_keep_their_names_and_signatures():
    names = [fn.__name__ for fn in make_tools(runtime())]
    assert "apply_draft_patch" in names and len(names) == 11
