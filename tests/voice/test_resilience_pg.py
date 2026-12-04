"""Breaks and races where the server decides, on real Postgres, behind fake browser and Live."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from services.core.db import seed
from services.core.db.repo import sessions, store
from services.core.db.tables import confirmations, inventory, operations
from services.core.voice import messages as m
from services.core.voice.socket import SocketPorts, Tap
from services.core.voice.tools import LineIn, SessionRuntime, make_tools

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


class Browser:
    def __init__(self):
        self.messages = []

    async def send_json(self, message):
        self.messages.append(message)


@pytest.fixture()
def rt(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences)


async def armed(rt):
    """A draft with an armed window. Returns what a gateway would hold at that moment."""
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](
        0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    version = patched["version"]
    assert (await tools["validate_draft"](version))["ok"]
    prompt = await tools["prepare_confirmation"](version)
    assert prompt["ok"]
    with rt.begin() as conn:
        window = conn.execute(select(confirmations)).mappings().one()
        draft = store.current_draft(conn, rt.work_order_id)
    browser = Browser()
    ports = SocketPorts(browser, rt)
    ports.gateway = SimpleNamespace(feed=lambda event: None)
    await ports.arm_window(m.ArmWindow(window["nonce"], draft.id, version, 0))
    rt.user_spoke(await ports.advance_turn("s1"))  # the technician says "haan confirm"
    rt.response_turn = rt.turn  # and the model's next reply (a correction) is under this turn
    return SimpleNamespace(tools=tools, ports=ports, browser=browser, window=window, draft=draft,
                           version=version, hash=patched["canonical_hash"])


def operation_count(rt, a) -> int:
    """Operations committed for this draft (the seed already holds others)."""
    with rt.begin() as conn:
        return conn.execute(select(func.count()).select_from(operations).where(
            operations.c.draft_id == a.draft.id)).scalar_one()


def reserved(rt) -> int:
    with rt.begin() as conn:
        return conn.execute(select(inventory.c.reserved).where(
            inventory.c.part_id == "RF-410A", inventory.c.warehouse_id == "V-17")).scalar_one()


async def test_a_confirm_after_a_version_bump_commits_nothing(rt):
    a = await armed(rt)
    changed = await a.tools["apply_draft_patch"](a.version, set_qty={"RF-410A": 400})
    assert changed["ok"], changed
    assert changed["version"] == a.version + 1
    await a.ports.submit_confirmation(
        m.SubmitConfirmation(a.window["nonce"], a.draft.id, a.version, rt.turn, "voice"))
    assert operation_count(rt, a) == 0 and reserved(rt) == 0
    assert a.browser.messages and a.browser.messages[-1]["type"] == "error"


async def test_voice_and_tap_together_commit_exactly_once(rt):
    a = await armed(rt)
    voice = m.SubmitConfirmation(a.window["nonce"], a.draft.id, a.version, rt.turn, "voice")
    tap = Tap(type="tap_confirm", draft_id=str(a.draft.id), version=a.version, hash=a.hash)
    await asyncio.gather(a.ports.submit_confirmation(voice), a.ports.tap(tap))
    assert operation_count(rt, a) == 1 and reserved(rt) == 500


async def test_a_tap_with_the_old_hash_after_a_correction_commits_nothing(rt):
    a = await armed(rt)
    await a.tools["apply_draft_patch"](a.version, set_qty={"RF-410A": 400})
    await a.ports.tap(Tap(type="tap_confirm", draft_id=str(a.draft.id), version=a.version,
                          hash=a.hash))
    assert operation_count(rt, a) == 0 and reserved(rt) == 0


async def test_a_reconnect_closes_the_open_window_and_the_old_nonce_commits_nothing(rt):
    a = await armed(rt)
    with rt.begin() as conn:
        sessions.open_session(conn, "T-17", "s2")  # the new Live session after a drop
        assert conn.execute(select(confirmations.c.closed)).scalar_one() is True
    await a.ports.submit_confirmation(
        m.SubmitConfirmation(a.window["nonce"], a.draft.id, a.version, rt.turn, "voice"))
    assert operation_count(rt, a) == 0 and reserved(rt) == 0


async def test_the_old_sessions_tool_calls_are_stale_after_a_renewal(rt):
    a = await armed(rt)
    with rt.begin() as conn:
        sessions.open_session(conn, "T-17", "s2")
    late = await a.tools["apply_draft_patch"](a.version, set_qty={"RF-410A": 300})
    assert not late["ok"] and late["code"] == "STALE_SESSION"


async def test_a_second_voice_confirm_of_the_same_window_returns_the_same_receipt(rt):
    a = await armed(rt)
    action = m.SubmitConfirmation(a.window["nonce"], a.draft.id, a.version, rt.turn, "voice")
    await a.ports.submit_confirmation(action)
    await a.ports.submit_confirmation(action)
    assert operation_count(rt, a) == 1 and reserved(rt) == 500


async def test_a_barge_in_between_arming_and_the_confirm_makes_the_confirm_stale(rt):
    """The technician spoke again (turn moved on): a confirm made under the old turn is refused."""
    a = await armed(rt)
    stale_turn = rt.turn
    rt.user_spoke(await a.ports.advance_turn("s1"))
    await a.ports.submit_confirmation(
        m.SubmitConfirmation(a.window["nonce"], a.draft.id, a.version, stale_turn, "voice"))
    assert operation_count(rt, a) == 0
