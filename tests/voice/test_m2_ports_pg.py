"""Real Postgres save paths behind fake browser/Live boundaries, never Gemini."""
import asyncio
from contextlib import suppress
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from services.core.db import seed
from services.core.db.repo import bus, sessions, store
from services.core.db.tables import confirmations, inventory, operations
from services.core.voice import messages as m
from services.core.voice.socket import SocketPorts, feed_domain
from services.core.voice.tools import LineIn, SessionRuntime, make_tools

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


@pytest.fixture()
def rt(engine):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
    return SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences)


class Browser:
    def __init__(self):
        self.messages = []

    async def send_json(self, message):
        self.messages.append(message)


async def draft_and_prompt(rt):
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert patched["ok"]
    validated = await tools["validate_draft"](patched["version"])
    assert validated["ok"] and not validated["needs_manager"]
    status = await tools["get_operation_status"]()
    assert status["ok"] and status["version"] == patched["version"]
    prompt = await tools["prepare_confirmation"](patched["version"])
    assert prompt["ok"] and prompt["phase"] == "READING_BACK"
    with rt.begin() as conn:
        row = conn.execute(select(confirmations).where(confirmations.c.session_id == "s1")).mappings().one()
        draft = store.current_draft(conn, rt.work_order_id)
    return tools, prompt, row, draft


async def test_browser_ports_arm_then_commit_one_operation_with_exact_session(rt):
    _, prompt, window, draft = await draft_and_prompt(rt)
    browser = Browser()
    ports = SocketPorts(browser, rt)
    events = []
    ports.gateway = SimpleNamespace(feed=events.append)
    await ports.arm_window(m.ArmWindow(window["nonce"], draft.id, prompt["version"], 0))
    with rt.begin() as conn:
        assert conn.execute(select(confirmations.c.armed_at)).scalar_one() is not None
    rt.user_spoke(await ports.advance_turn("s1"))
    action = m.SubmitConfirmation(window["nonce"], draft.id, prompt["version"], rt.turn, "voice")
    await ports.submit_confirmation(action)
    await ports.submit_confirmation(action)
    assert not browser.messages
    with rt.begin() as conn:
        assert conn.execute(select(func.count()).select_from(operations).where(
            operations.c.draft_id == draft.id)).scalar_one() == 1
        assert conn.execute(select(inventory.c.reserved).where(
            inventory.c.part_id == "RF-410A", inventory.c.warehouse_id == "V-17")).scalar_one() == 500


async def test_replaced_socket_cannot_arm_new_sessions_window_or_renew(rt):
    _, prompt, window, draft = await draft_and_prompt(rt)
    with rt.begin() as conn:
        sessions.open_session(conn, "T-17", "s2")
    browser = Browser()
    ports = SocketPorts(browser, rt)
    ports.gateway = SimpleNamespace(feed=lambda event: None)
    await ports.arm_window(m.ArmWindow(window["nonce"], draft.id, prompt["version"], 0))
    assert browser.messages[-1]["code"] == "STALE_SESSION"
    with pytest.raises(PermissionError):
        await ports.new_live_session("disconnect", m.Mode.LISTENING)
    with rt.begin() as conn:
        assert sessions.PgFences(conn).active_session("T-17") == "s2"


async def test_real_published_window_reaches_only_its_gateway(rt, monkeypatch):
    published = []
    original = bus.publish

    def capture(*args, **kwargs):
        payload = original(*args, **kwargs)
        published.append(payload)
        return payload
    monkeypatch.setattr(bus, "publish", capture)
    await draft_and_prompt(rt)
    window = next(event for event in published if event["event"] == "confirmation.window"
                  and event["state"] == "opened")
    queue = asyncio.Queue()
    events = []
    task = asyncio.create_task(feed_domain(queue, SimpleNamespace(feed=events.append), rt))
    queue.put_nowait(window)
    for _ in range(3):
        await asyncio.sleep(0)
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    assert len(events) == 1 and events[0].data["nonce"] == window["nonce"]


async def test_m2_wrappers_bind_approval_and_material_correction_to_new_version(rt):
    from services.core.domain.results import ApprovalDecisionRequest
    from services.core.workflows.approvals import decide

    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
        LineIn(part_id="RF-410A", qty=2500, warehouse_id="V-17")])
    version = patched["version"]
    result = await tools["validate_draft"](version)
    assert result["ok"] and result["needs_manager"]
    requested = await tools["request_approval"](version)
    assert requested["ok"] and requested["phase"] == "AWAITING_APPROVAL"
    repeated = await tools["request_approval"](version)
    assert repeated["ok"] and repeated["already_requested"]
    refused = await tools["prepare_confirmation"](version)
    assert refused["code"] == "ILLEGAL_STATE"  # awaiting-manager phase forbids preparation
    with rt.begin() as conn:
        draft = store.current_draft(conn, rt.work_order_id)
        approved = decide(conn, "M-03", draft.id, ApprovalDecisionRequest(
            version=version, hash=patched["canonical_hash"], decision="approved"))
        assert approved["ok"]
    prompt = await tools["prepare_confirmation"](version)
    assert prompt["ok"]
    changed = await tools["apply_draft_patch"](version, set_qty={"RF-410A": 2000})
    assert changed["version"] == version + 1
    stale = await tools["prepare_confirmation"](version)
    assert stale["code"] == "STALE_VERSION"
    fresh = await tools["prepare_confirmation"](changed["version"])
    assert fresh["code"] == "APPROVAL_REQUIRED"  # repeat-repair review survives the lower charge
    with rt.begin() as conn:
        assert conn.execute(select(confirmations.c.closed)).scalar_one()


async def test_status_wrapper_can_read_idle_job_and_refuses_foreign_operation(rt):
    status = {fn.__name__: fn for fn in make_tools(rt)}["get_operation_status"]
    reply = await status()
    assert reply["ok"] and reply["phase"] == "IDLE" and reply["receipt"] is None
    foreign = await status("OP-foreign")
    assert foreign["code"] == "NOT_ASSIGNED"
