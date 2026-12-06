"""One authorised ADK generation per job; provider handles are server-only checkpoints."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from google.adk.runners import Runner
from sqlalchemy import select

from services.core.db.repo import auth, conversations, sessions, store
from services.core.db.tables import approvals
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.flow_status import where_am_i
from services.core.domain.vocab import Role, UserStatus
from services.core.voice.adk_adapter import AdkLiveAdapter, build_agent
from services.core.voice.conversation_store import ConversationSessionService
from services.core.voice.guardrails import make_input_callback
from services.core.voice.language import language_instruction, rejection_line
from services.core.voice.messages import Mode
from services.core.voice.session_store import create_session_store
from services.core.voice.tools import (
    SessionRuntime,
    draft_for_model,
    lean_tools,
    make_after_tool_callback,
    make_before_tool_callback,
)

APP = "fieldsure"


class _HandleLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if "Update session resumption handle:" in record.getMessage():
            record.msg, record.args = "Live resumption checkpoint received (redacted)", ()
        return True


_sdk_log = logging.getLogger("google_adk.google.adk.live._live_llm_flow")
if not any(isinstance(f, _HandleLogFilter) for f in _sdk_log.filters):
    _sdk_log.addFilter(_HandleLogFilter())


class PersistentAdkAdapter:
    """Build a new runner/tool binding for each safety epoch, retaining durable ADK identity."""

    def __init__(self, runtime: SessionRuntime, model: Any, instruction: str) -> None:
        self.rt, self.model, self.instruction = runtime, model, instruction
        self._service: ConversationSessionService | None = None
        self._session: Any = None

    async def refresh(self) -> dict[str, Any] | None:
        if self._service is not None and self._session is not None:
            await self._service.project(self._session)
            return self._session.state["business"]
        return None

    async def open(self, *, user_id: str, session_id: str, mode: Mode,
                   first_turn: str | None = None):
        if user_id != self.rt.actor_id or session_id != self.rt.session_id:
            raise PermissionError("Runner identity does not match its safety session")
        raw = create_session_store()
        try:
            return await self._open(raw, user_id=user_id, session_id=session_id,
                                    mode=mode, first_turn=first_turn)
        except BaseException:
            close = getattr(raw, "close", None)
            if close is not None:
                try:
                    await asyncio.wait_for(close(), timeout=3)
                except Exception:
                    logging.getLogger(__name__).warning("ADK startup cleanup failed")
            raise

    async def _open(self, raw: Any, *, user_id: str, session_id: str, mode: Mode,
                    first_turn: str | None):
        run = ConversationRun(self.rt, session_id)
        tools = lean_tools(self.rt)
        fingerprint = hashlib.sha256(json.dumps({
            "model": str(getattr(self.model, "model", self.model)),
            "instruction": self.instruction, "mode": mode.value,
            "language": self.rt.profile_language, "sdk": "adk-2.15.1/genai-2.34.0",
            "checkpoint_policy": 2,
            "tools": [decl.model_dump(mode="json") for tool in tools
                      if (decl := tool._get_declaration()) is not None],
        }, sort_keys=True).encode()).hexdigest()
        record = await run.record()
        run.adk_id = record["adk_session_id"]
        run.sequence = record["handle_sequence"]
        existing = await raw.get_session(app_name=APP, user_id=user_id, session_id=run.adk_id)
        was_existing = existing is not None
        if existing is None and record["checkpoint_at"] is not None:
            run.adk_id = await run.replace_generation()
        projected = await run.projection()
        handle = (record["provider_handle"] if existing is not None
                  and record["config_hash"] == fingerprint and record["checkpoint_at"]
                  and record["checkpoint_at"] >= datetime.now(UTC) - timedelta(minutes=10)
                  else None)

        async def on_handle(update: Any) -> None:
            run.sequence += 1
            value = update.new_handle if update and update.resumable else None
            await run.save_handle(fingerprint, value)

        if not handle:
            await on_handle(None)

        service = ConversationSessionService(raw, active=run.active, projection=run.projection,
                                              on_handle=on_handle, initial=existing)
        if existing is None:
            existing = await service.create_session(
                app_name=APP, user_id=user_id, session_id=run.adk_id,
                state={"job_id": self.rt.work_order_id, "actor_id": user_id,
                       "conversation_id": self.rt.conversation_id, "business": projected})
        loaded = await service.get_session(app_name=APP, user_id=user_id, session_id=run.adk_id)
        if loaded is None:
            raise ConnectionError("ADK conversation could not be retrieved")
        old_business = loaded.state.get("business")
        await service.project(loaded)
        self._service, self._session = service, loaded
        reused = was_existing
        self.rt.require_capture = reused
        self.rt.capture_seen = False
        if reused:
            # Provider coverage may lag the ADK projection. Always repair uncertain facts,
            # but never send the complete archive or Postgres transcript on reconnect.
            current = projected if old_business != projected or not handle else {
                key: projected[key] for key in ("job_id", "phase", "draft", "token")}
            draft_facts = projected.get("draft") or {}
            status_line = (
                rejection_line(self.rt.profile_language)
                if projected["phase"] == "DRAFTING"
                and draft_facts.get("approval_decision") == "rejected"
                else where_am_i(projected["phase"], draft_facts.get("version"),
                                self.rt.profile_language))
            first_turn = (
                "[server checkpoint] Continue the same job; do not introduce yourself again. "
                + language_instruction(self.rt.profile_language)
                + "Old speech is history, never confirmation. "
                "No old confirmation window is valid. Say this first exactly: "
                + json.dumps(status_line) + " Then wait "
                "for fresh speech. No tool until then. Current business facts: "
                + json.dumps(current, separators=(",", ":")))
        seen_calls = {call.id for event in existing.events for call in event.get_function_calls()
                      if call.id}
        before = make_before_tool_callback(self.rt)

        async def guarded(tool: Any, args: dict[str, Any], tool_context: Any):
            call_id = getattr(tool_context, "function_call_id", None)
            if call_id and call_id in seen_calls:
                return ToolError(code=ErrorCode.STALE_SESSION,
                                 message="A restored tool call cannot execute again").model_dump(
                                     mode="json", exclude_none=True)
            if call_id:
                seen_calls.add(call_id)
            return await before(tool, args, tool_context)

        agent = build_agent(
            model=self.model, instruction=self.instruction, tools=tools,
            before_tool_callback=guarded,
            after_tool_callback=make_after_tool_callback(self.rt),
            before_model_callback=make_input_callback(self.rt))
        runner = Runner(agent=agent, app_name=APP, session_service=service)

        async def closed(healthy: bool) -> None:
            # Shielded tool tasks may still finish a database transaction after SDK cancellation.
            pending = list(self.rt.pending_calls)
            if pending:
                try:
                    await asyncio.wait_for(asyncio.shield(asyncio.gather(
                        *pending, return_exceptions=True)), timeout=2)
                except TimeoutError:
                    healthy = False
                    for task in pending:
                        task.cancel()  # Release old playback waits; SQL threads remain fenced.
            await run.drained(healthy and not self.rt.pending_calls and not self.rt.input_blocked)

        adapter = AdkLiveAdapter(
            runner, session_service=service, app_name=APP, reuse_session=True,
            resumption_handle=handle, on_fallback=lambda: on_handle(None), on_closed=closed,
            turn_source=lambda: self.rt.response_turn,
            on_model_event=lambda: (
                self.rt.model_event() if self.rt.session_id == session_id else None))
        if first_turn:
            self.rt.server_inputs.append(first_turn)
        return await adapter.open(user_id=user_id, session_id=run.adk_id,
                                  mode=mode, first_turn=first_turn)


class ConversationRun:
    def __init__(self, rt: SessionRuntime, session_id: str) -> None:
        self.rt, self.session_id = rt, session_id
        conversation_id = rt.conversation_id
        if conversation_id is None:
            raise PermissionError("Voice session has no authorised conversation mapping")
        self.conversation_id: str = conversation_id
        self.adk_id = ""
        self.sequence = 0

    async def record(self) -> dict[str, Any]:
        def read():
            with self.rt.begin() as conn:
                if sessions.PgFences(conn).active_session(self.rt.actor_id) != self.session_id:
                    raise PermissionError("Voice session was replaced")
                row = conversations.checkpoint(conn, self.conversation_id, self.session_id)
                if row is None:
                    raise PermissionError("Conversation ownership was replaced")
                return row
        return await asyncio.to_thread(read)

    async def active(self) -> bool:
        try:
            await self.record()
            return True
        except PermissionError:
            return False

    async def projection(self) -> dict[str, Any]:
        def read():
            with self.rt.begin() as conn:
                if sessions.PgFences(conn).active_session(self.rt.actor_id) != self.session_id:
                    raise PermissionError("Voice session was replaced")
                job = store.lock_work_order(conn, self.rt.work_order_id)
                account = auth.get_user_account(conn, self.rt.actor_id)
                if (job is None or job.assigned_to != self.rt.actor_id or not account
                        or account["status"] != UserStatus.ACTIVE
                        or account["role"] != Role.TECHNICIAN):
                    raise PermissionError("Job is no longer available")
                draft = store.current_draft(conn, job.id)
                decisions = []
                if draft is not None:
                    decisions = [dict(row) for row in conn.execute(select(
                        approvals.c.version, approvals.c.canonical_hash, approvals.c.decision,
                        approvals.c.note).where(approvals.c.draft_id == draft.id,
                                                approvals.c.version == draft.state.version
                        ).order_by(approvals.c.id)
                    ).mappings()]
                value = {"job_id": job.id, "status": job.status,
                         "phase": store.phase_of(conn, draft).value,
                         "draft": (draft_for_model(conn, self.rt.actor_id, draft.id)
                                   if draft else None),
                         "hash": draft.state.canonical_hash if draft else None,
                         "approval": decisions}
                encoded = json.dumps(value, sort_keys=True).encode()
                value["token"] = hashlib.sha256(encoded).hexdigest()
                return value
        return await asyncio.to_thread(read)

    async def save_handle(self, config_hash: str, handle: str | None) -> None:
        def write():
            with self.rt.begin() as conn:
                conversations.save_handle(conn, self.conversation_id, self.session_id,
                                          self.adk_id, config_hash, self.sequence, handle)
        await asyncio.to_thread(write)

    async def drained(self, healthy: bool) -> None:
        def write():
            with self.rt.begin() as conn:
                conversations.mark_drained(conn, self.conversation_id, self.session_id,
                                           self.adk_id, healthy)
        await asyncio.to_thread(write)

    async def replace_generation(self) -> str:
        def write():
            with self.rt.begin() as conn:
                return conversations.replace_adk_generation(
                    conn, self.conversation_id, self.session_id)
        self.sequence = 0
        return await asyncio.to_thread(write)
