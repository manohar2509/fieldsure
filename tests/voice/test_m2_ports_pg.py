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


async def test_tool_readback_waits_until_actual_window_marker_is_sent(rt, monkeypatch):
    from services.core.voice.gateway import Gateway
    from tests.voice.fake_live import FakeLive

    toolset = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await toolset["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    original = bus.publish
    entered = asyncio.Event()
    release = asyncio.Event()

    def capture(*args, **kwargs):
        payload = original(*args, **kwargs)
        loop.call_soon_threadsafe(queue.put_nowait, payload)
        return payload
    monkeypatch.setattr(bus, "publish", capture)

    class SlowBrowser(Browser):
        async def send_json(self, message):
            if message["type"] == "playback":
                entered.set()
                await release.wait()
            await super().send_json(message)

    browser = SlowBrowser()
    ports = SocketPorts(browser, rt)
    gateway = Gateway(FakeLive(), ports, rt, rt.actor_id)
    ports.gateway = gateway
    await gateway.start()
    runner = asyncio.create_task(gateway.run())
    feed = asyncio.create_task(feed_domain(queue, gateway, rt))
    preparation = asyncio.create_task(toolset["prepare_confirmation"](patched["version"]))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert not preparation.done()  # model cannot receive text before browser marker setup
        release.set()
        prompt = await asyncio.wait_for(preparation, 2)
        assert prompt["ok"]
        assert [message["type"] for message in browser.messages] == ["flush", "playback"]
        assert browser.messages[-1]["id"] == gateway.state.window.nonce
    finally:
        release.set()
        for task in (preparation, runner, feed):
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await gateway.stop()


async def test_failed_readback_tap_recovery_has_fresh_unarmed_window_and_rest_commit(rt):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.core.app.auth import AuthUser, current_user
    from services.core.app.routes import pending
    from services.core.workflows import confirmation
    from services.core.workflows.views import draft_view

    _, _, old, draft = await draft_and_prompt(rt)
    with rt.begin() as conn:
        confirmation.close_window(conn, rt.actor_id, old["nonce"], "readback_mismatch")
    browser = Browser()
    ports = SocketPorts(browser, rt)
    await ports.show_tap("readback_mismatch")
    with rt.begin() as conn:
        current = conn.execute(select(confirmations).where(
            confirmations.c.closed.is_(False))).mappings().one()
        view = draft_view(conn, rt.actor_id, draft.id)
        assert current["nonce"] != old["nonce"] and current["armed_at"] is None
        assert view.confirmation is not None and view.confirmation.state == "opened"
    assert rt.tap_only_next  # notification adapter marks this new window tap-only locally
    app = FastAPI()
    app.include_router(pending.router)
    app.state.engine = rt.begin.__self__
    app.dependency_overrides[current_user] = lambda: AuthUser(rt.actor_id, "technician")
    with TestClient(app) as client:
        response = client.post(f"/v1/drafts/{draft.id}/confirm", json={
            "version": draft.state.version, "hash": draft.state.canonical_hash})
    assert response.status_code == 200
    assert response.json()["ok"] and not response.json()["replayed"]


async def test_every_session_rereads_saved_profile_language_on_connect_and_renewal(rt):
    from services.core.db.repo import auth

    browser = Browser()
    ports = SocketPorts(browser, rt)
    for reason, language, label, mode in [
        ("connect", "te-en", "Telugu with English technical terms", m.Mode.LISTENING),
        ("disconnect", "hi-en", "Hindi with English technical terms", m.Mode.LISTENING),
        ("mode_switch", "en", "English", m.Mode.PTT),
        ("age", "te-en", "Telugu with English technical terms", m.Mode.PTT),
    ]:
        with rt.begin() as conn:
            auth.update_my_preferences(conn, rt.actor_id, language=language)
        rt.session_id, summary = await ports.new_live_session(reason, mode)
        assert f"Server-selected profile language: {label}." in summary
        assert "Greet in a few words of Hinglish" not in summary
        with rt.begin() as conn:
            assert sessions.PgFences(conn).active_session(rt.actor_id) == rt.session_id


async def test_voice_pause_closes_real_window_and_fences_subsequent_model_tool(rt):
    from services.core.voice.gateway import Gateway
    from services.core.voice.tools import make_before_tool_callback
    from tests.voice.fake_live import FakeLive

    _, _, window, _ = await draft_and_prompt(rt)
    browser = Browser()
    ports = SocketPorts(browser, rt)
    live = FakeLive()
    gateway = Gateway(live, ports, rt, rt.actor_id, clock=live.clock)
    ports.gateway = gateway
    await gateway.start()
    runner = asyncio.create_task(gateway.run())
    try:
        # Same model event ordering as production, where the pump's inbox barrier
        # must finish closing Postgres before any subsequent tool callback runs.
        live.connections[0].push(m.VoiceActivity(True))
        live.connections[0].push(m.VoiceActivity(False))
        live.connections[0].push(m.InputTranscript("pause listening", True))
        await asyncio.wait_for(runner, 10)
        assert browser.messages[-1] == {"type": "session_control", "action": "pause"}
        assert live.connections[0].closed
        with rt.begin() as conn:
            assert sessions.PgFences(conn).active_session(rt.actor_id) is None
            assert conn.execute(select(confirmations.c.closed).where(
                confirmations.c.nonce == window["nonce"])).scalar_one()
        callback = make_before_tool_callback(rt)
        rejected = await callback(SimpleNamespace(name="get_job_context"), {}, None)
        assert rejected["code"] == "STALE_SESSION"
        assert not gateway._submissions
    finally:
        await gateway.stop()
        if not runner.done():
            runner.cancel()
            with suppress(asyncio.CancelledError):
                await runner
