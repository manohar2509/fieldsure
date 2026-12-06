"""Real business/ADK Postgres, fake provider: restore, fallback, projection and takeover."""
import asyncio
from types import SimpleNamespace

import pytest
from google.adk.events import Event
from google.genai import types
from sqlalchemy import update

from services.core.db import seed
from services.core.db.repo import conversations, sessions
from services.core.db.tables import voice_conversations
from services.core.voice.conversation import PersistentAdkAdapter
from services.core.voice.messages import Mode
from services.core.voice.session_store import create_session_store
from services.core.voice.tools import (
    LineIn,
    SessionRuntime,
    lean_tools,
    make_before_tool_callback,
    make_tools,
)

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


class ProviderRunner:
    instances = []

    def __init__(self, *, agent, app_name, session_service):
        self.agent, self.app, self.service = agent, app_name, session_service
        self.done = asyncio.Event()
        self.calls = []
        self.instances.append(self)

    async def run_live(self, *, user_id, session_id, live_request_queue, run_config):
        self.calls.append(SimpleNamespace(id=session_id, config=run_config))
        if run_config.session_resumption.handle == "expired":
            raise ConnectionError("resumption expired")
        self.session = await self.service.get_session(
            app_name=self.app, user_id=user_id, session_id=session_id)
        request = await live_request_queue.get()
        self.first_turn = request.content.parts[0].text
        self.history = list(self.session.events)
        for event in [
            Event(author="fieldsure_voice", live_session_resumption_update=(
                types.LiveServerSessionResumptionUpdate(new_handle="synthetic-handle", resumable=True))),
            Event(author="fieldsure_voice", output_transcription=(
                types.Transcription(text="Waiting for the technician.", finished=True))),
            Event(author="fieldsure_voice", turn_complete=True),
        ]:
            event.invocation_id = "synthetic-invocation"
            await self.service.append_event(self.session, event)
            yield event
        self.done.set()
        await asyncio.Event().wait()


@pytest.fixture
def context(engine, adk_url, monkeypatch):
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "s1")
        conversation = conversations.bind(conn, actor_id="T-17", work_order_id="WO-4412",
                                          session_id="s1", namespace="test")
    rt = SessionRuntime("T-17", "WO-4412", "VRF-02", "s1", engine.begin, sessions.PgFences,
                        conversation_id=conversation)
    env = {"FIELDSURE_ADK_DATABASE_URL": adk_url,
           "DATABASE_URL": "postgresql+psycopg://localhost/business"}
    monkeypatch.setattr("services.core.voice.conversation.create_session_store",
                        lambda: create_session_store(env))
    monkeypatch.setattr("services.core.voice.conversation.Runner", ProviderRunner)
    ProviderRunner.instances = []
    return rt


async def open_voice(rt, mode=Mode.LISTENING):
    adapter = PersistentAdkAdapter(rt, "gemini-live-test", "Synthetic instructions")
    conn = await adapter.open(user_id=rt.actor_id, session_id=rt.session_id, mode=mode,
                               first_turn="[system] Fresh job")

    async def drain():
        async for _ in conn.events():
            pass
    task = asyncio.create_task(drain())
    await asyncio.wait_for(conn.wait_ready(), 2)
    runner = ProviderRunner.instances[-1]
    await asyncio.wait_for(runner.done.wait(), 2)
    return adapter, conn, task, runner


def reconnect(rt, session_id, clean=True):
    with rt.begin() as conn:
        if clean:
            sessions.close_session(conn, rt.session_id)
            conversations.release(conn, rt.session_id)
        sessions.open_session(conn, rt.actor_id, session_id)
        identity = conversations.bind(conn, actor_id=rt.actor_id, work_order_id=rt.work_order_id,
                                       session_id=session_id, namespace="test")
    assert identity == rt.conversation_id
    rt.session_id = session_id


async def close_voice(conn, drain):
    await conn.close()
    await asyncio.wait_for(drain, 2)


async def test_clean_reconnect_reuses_adk_and_handle_without_archive_replay(context):
    rt = context
    _, conn, drain, first = await open_voice(rt)
    await close_voice(conn, drain)
    with rt.begin() as db:
        record = conversations.checkpoint(db, rt.conversation_id, "s1")
        assert record["drained"]
        assert record["provider_handle"] == "synthetic-handle"
    reconnect(rt, "s2")
    _, conn, drain, second = await open_voice(rt)
    try:
        assert first.calls[0].id == second.calls[0].id
        assert second.calls[0].config.session_resumption.handle == "synthetic-handle"
        assert "Continue the same job" in second.first_turn
        assert "Fresh job" not in second.first_turn
        assert rt.require_capture
        assert len(second.history) <= 2
        assert "synthetic-handle" not in str(second.session.events)
    finally:
        await close_voice(conn, drain)


async def test_unclean_takeover_uses_separate_adk_generation_and_fences_old_writer(context):
    rt = context
    _, old, old_drain, first = await open_voice(rt)
    reconnect(rt, "s2", clean=False)
    _, new, new_drain, second = await open_voice(rt)
    try:
        assert first.calls[0].id != second.calls[0].id
        assert second.calls[0].config.session_resumption.handle is None
        with pytest.raises(PermissionError):
            await first.service.append_event(first.session, Event(
                author="fieldsure_voice", invocation_id="obsolete"))
        await close_voice(old, old_drain)
        with rt.begin() as db:
            assert conversations.checkpoint(db, rt.conversation_id, "s2")["adk_session_id"] == (
                second.calls[0].id)
    finally:
        await close_voice(new, new_drain)


async def test_rejected_handle_falls_back_once_with_same_adk_identity(context):
    rt = context
    _, conn, drain, first = await open_voice(rt)
    await close_voice(conn, drain)
    with rt.begin() as db:
        db.execute(update(voice_conversations).values(provider_handle="expired"))
    reconnect(rt, "s2")
    _, conn, drain, second = await open_voice(rt)
    try:
        assert len(second.calls) == 2
        assert second.calls[0].id == second.calls[1].id == first.calls[0].id
        assert second.calls[0].config.session_resumption.handle == "expired"
        assert second.calls[1].config.session_resumption.handle is None
        assert not conn.resumed
    finally:
        await close_voice(conn, drain)


async def test_committed_patch_projects_current_state_and_old_tools_keep_old_fence(context):
    rt = context
    adapter, conn, drain, runner = await open_voice(rt)
    old_tools = {fn.__name__: fn for fn in make_tools(rt)}
    reply = await old_tools["apply_draft_patch"](
        0, add=[LineIn(part_id="RF-410A", qty=500, warehouse_id="V-17")])
    assert reply["ok"]
    await adapter.refresh()
    business = runner.session.state["business"]
    assert business["draft"]["version"] == 1
    assert business["draft"]["lines"][0]["qty"] == 500
    await close_voice(conn, drain)
    reconnect(rt, "s2")
    refused = await old_tools["apply_draft_patch"](1, set_qty={"RF-410A": 1000})
    assert refused["code"] == "STALE_SESSION"
    _, conn, drain, restored = await open_voice(rt, Mode.PTT)
    try:
        assert restored.calls[0].config.session_resumption.handle is None  # mode changed
        assert restored.session.state["business"]["draft"]["version"] == 1
        assert restored.session.state["business"]["draft"]["lines"][0]["qty"] == 500
    finally:
        await close_voice(conn, drain)


async def test_manager_decision_updates_projection_without_draft_version_change(context):
    from services.core.db.repo import store
    from services.core.domain.results import ApprovalDecisionRequest
    from services.core.workflows import approvals

    rt = context
    adapter, conn, drain, runner = await open_voice(rt)
    try:
        tools = {fn.__name__: fn for fn in make_tools(rt)}
        patched = await tools["apply_draft_patch"](0, add=[
            LineIn(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            LineIn(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR")])
        requested = await tools["request_approval"](patched["version"])
        assert requested["ok"]
        await adapter.refresh()
        waiting = runner.session.state["business"]
        assert waiting["phase"] == "AWAITING_APPROVAL"
        with rt.begin() as db:
            draft = store.current_draft(db, rt.work_order_id)
            decision = approvals.decide(db, "M-03", draft.id, ApprovalDecisionRequest(
                version=draft.state.version, hash=draft.state.canonical_hash, decision="approved"))
            assert decision["ok"]
        await adapter.refresh()
        approved = runner.session.state["business"]
        assert approved["phase"] == "APPROVED"
        assert approved["draft"]["version"] == waiting["draft"]["version"]
        assert approved["token"] != waiting["token"]
        # A tool reply that claims something else cannot overwrite server-owned facts.
        await runner.service.append_event(runner.session, Event(
            author="fieldsure_voice", invocation_id="tool-result",
            content=types.Content(role="user", parts=[types.Part(function_response=(
                types.FunctionResponse(name="apply_draft_patch", id="fake-result",
                                       response={"version": 999})))])))
        assert runner.session.state["business"]["draft"]["version"] == approved["draft"]["version"]
    finally:
        await close_voice(conn, drain)


async def test_tool_interception_retains_original_turn_when_runtime_advances(context):
    rt = context
    tool = next(t for t in lean_tools(rt) if t.name == "apply_draft_patch")
    call_context = SimpleNamespace(function_call_id="new-call")
    args = {"expected_version": 0, "add": [
        {"part_id": "RF-410A", "qty": 500, "warehouse_id": "V-17"}]}
    assert await make_before_tool_callback(rt)(tool, args, call_context) is None
    with rt.begin() as db:
        turn = sessions.advance_turn(db, rt.session_id)
    rt.user_spoke(turn)
    rt.model_event()
    refused = await tool.run_async(args=args, tool_context=call_context)
    assert refused["code"] == "STALE_TURN"


async def test_non_resumable_update_clears_checkpoint_and_does_not_persist_secret(context):
    rt = context
    _, conn, drain, runner = await open_voice(rt)
    try:
        await runner.service.append_event(runner.session, Event(
            author="fieldsure_voice", invocation_id="not-resumable",
            live_session_resumption_update=types.LiveServerSessionResumptionUpdate(
                new_handle="must-not-be-stored", resumable=False)))
        with rt.begin() as db:
            assert conversations.checkpoint(db, rt.conversation_id, rt.session_id)["provider_handle"] is None
        assert "must-not-be-stored" not in str(runner.session.events)
    finally:
        await close_voice(conn, drain)


async def test_real_adk_runner_restores_bounded_history_and_skips_it_for_valid_handle(context, monkeypatch):
    from contextlib import asynccontextmanager

    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.base_llm_connection import BaseLlmConnection
    from google.adk.models.llm_response import LlmResponse
    from google.adk.runners import Runner
    from pydantic import PrivateAttr

    class Connection(BaseLlmConnection):
        def __init__(self, request):
            self.request = request
            self.history = []
            self.sent = asyncio.Event()
            self.finished = asyncio.Event()

        async def send_history(self, history):
            self.history = history

        async def send_content(self, content):
            self.sent.set()

        async def send_realtime(self, blob):
            pass

        async def send_context_update(self, **kw):
            pass

        async def close(self):
            pass

        async def receive(self):
            await self.sent.wait()
            yield LlmResponse(live_session_resumption_update=(
                types.LiveServerSessionResumptionUpdate(new_handle="real-runner-handle", resumable=True)))
            yield LlmResponse(output_transcription=types.Transcription(text="Waiting.", finished=True))
            yield LlmResponse(turn_complete=True)
            self.finished.set()
            await asyncio.Event().wait()

    class Model(BaseLlm):
        _connections: list = PrivateAttr(default_factory=list)

        async def generate_content_async(self, *args, **kwargs):
            yield LlmResponse()

        @asynccontextmanager
        async def connect(self, request):
            connection = Connection(request)
            self._connections.append(connection)
            yield connection

    monkeypatch.setattr("services.core.voice.conversation.Runner", Runner)
    rt, model = context, Model(model="synthetic-live")

    async def start(mode=Mode.LISTENING):
        adapter = PersistentAdkAdapter(rt, model, "Synthetic instructions")
        conn = await adapter.open(user_id=rt.actor_id, session_id=rt.session_id,
                                   mode=mode, first_turn="[system] Fresh job")

        async def drain():
            async for _ in conn.events():
                pass
        draining = asyncio.create_task(drain())
        await asyncio.wait_for(conn.wait_ready(), 2)
        await asyncio.wait_for(model._connections[-1].finished.wait(), 2)
        return conn, draining

    first, first_drain = await start()
    await close_voice(first, first_drain)
    reconnect(rt, "s2")
    second, second_drain = await start()
    try:
        connection = model._connections[-1]
        assert connection.request.live_connect_config.session_resumption.handle == "real-runner-handle"
        assert not connection.history  # Pinned SDK resumes instead of replaying the archive.
    finally:
        await close_voice(second, second_drain)
    reconnect(rt, "s3")
    third, third_drain = await start(Mode.PTT)
    try:
        connection = model._connections[-1]
        assert connection.request.live_connect_config.session_resumption.handle is None
        assert len(connection.history) == 1
        assert len(str(connection.history)) < 1800
        assert "Historical conversation only" in str(connection.history)
        assert all(not part.function_call for content in connection.history for part in content.parts)
    finally:
        await close_voice(third, third_drain)


async def test_restored_context_cannot_progress_job_before_fresh_speech(context):
    rt = context
    rt.opening_wait = True
    callback = make_before_tool_callback(rt)
    tool = next(t for t in lean_tools(rt) if t.name == "apply_draft_patch")
    refused = await callback(tool, {}, SimpleNamespace())
    assert refused["code"] == "ILLEGAL_STATE"
    rt.opening_wait = False
    assert await callback(tool, {}, SimpleNamespace()) is None


async def test_rejected_input_clears_handle_and_forces_new_generation(context):
    from services.core.voice.socket import SocketPorts

    rt = context
    _, conn, drain, first = await open_voice(rt)
    rt.input_blocked = True
    await SocketPorts(None, rt).session_ended("rejected_input")
    # A late checkpoint cannot restore the released owner's provider context.
    with rt.begin() as db:
        assert not conversations.save_handle(
            db, rt.conversation_id, "s1", first.calls[0].id, "old", 999, "late-handle")
    await close_voice(conn, drain)
    reconnect(rt, "s2")
    rt.input_blocked = False
    _, conn, drain, second = await open_voice(rt)
    try:
        assert second.calls[0].id != first.calls[0].id
        assert second.calls[0].config.session_resumption.handle is None
    finally:
        await close_voice(conn, drain)


async def test_rejected_resume_carries_current_decision_and_plain_opening(context):
    from services.core.domain.results import ApprovalDecisionRequest
    from services.core.voice.tools import draft_for_model
    from services.core.workflows import approvals

    rt = context
    tools = {fn.__name__: fn for fn in make_tools(rt)}
    patched = await tools["apply_draft_patch"](0, add=[
        LineIn(part_id="RF-410A", qty=2000, warehouse_id="V-17")])
    requested = await tools["request_approval"](patched["version"])
    assert requested["approval_requested"]
    _, conn, drain, _ = await open_voice(rt)
    await close_voice(conn, drain)
    with rt.begin() as db:
        from services.core.db.repo import store
        draft = store.current_draft(db, rt.work_order_id)
        result = approvals.decide(db, "M-03", draft.id, ApprovalDecisionRequest(
            version=draft.state.version, hash=draft.state.canonical_hash,
            decision="rejected", note="reduce gas to one kilogram"))
        assert result["ok"]
        facts = draft_for_model(db, rt.actor_id, draft.id)
        assert facts["approval_decision"] == "rejected"
        assert '"untrusted_text"' in facts["manager_note"]
    reconnect(rt, "s2")
    _, conn, drain, runner = await open_voice(rt)
    try:
        assert "The manager rejected this request" in runner.first_turn
        assert "Say this first exactly" in runner.first_turn
    finally:
        await close_voice(conn, drain)
