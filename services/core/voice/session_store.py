"""Where the ADK session log lives, and how a failed log write is kept from ending a voice turn.

The log (transcripts, tool calls, usage) is not authority. Postgres holds business state. So the
managed store is wrapped three times, outside in:

    FailOpenSessionService       a failed write is logged and the session carries on in memory
      BufferedSessionService     writes happen in the background, so a slow store does not delay
                                 events (measured: barge-in `interrupted` 0.67 s -> 0.17 s)
        DeferredCreateSessionService   `create_session` answers at once, the remote session is
                                 created in the background (about 1.6 s on Agent Engine)

One environment variable picks the store: unset means in memory (tests, local runs), a value
means that Agent Engine instance id.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from typing import Any, override

from google.adk.errors import SessionPersistenceError
from google.adk.events.event import Event
from google.adk.sessions import BufferedSessionService, InMemorySessionService
from google.adk.sessions.base_session_service import (
    BaseSessionService,
    GetSessionConfig,
    ListSessionsResponse,
)
from google.adk.sessions.session import Session
from google.genai import types

log = logging.getLogger(__name__)

ENV_AGENT_ENGINE_ID = "FIELDSURE_AGENT_ENGINE_ID"
DEFAULT_PROJECT = "vaani-field-copilot-2026"
DEFAULT_LOCATION = "asia-south1"


def _key(app_name: str, user_id: str, session_id: str) -> tuple[str, str, str]:
    return (app_name, user_id, session_id)


class DeferredCreateSessionService(BaseSessionService):
    """Creates a session locally at once and creates it in the delegate in the background.

    Needs a caller-chosen session id. Writes to the delegate wait for the background create.
    If the create fails, those writes fail too, and the fail-open layer above carries on.
    """

    def __init__(self, delegate: BaseSessionService) -> None:
        self._delegate = delegate
        self._local: dict[tuple[str, str, str], Session] = {}
        self._creating: dict[tuple[str, str, str], asyncio.Task[Any]] = {}

    @override
    async def create_session(
        self, *, app_name: str, user_id: str, state: dict[str, Any] | None = None,
        session_id: str | None = None, **kwargs: Any,
    ) -> Session:
        if not session_id:
            return await self._delegate.create_session(
                app_name=app_name, user_id=user_id, state=state, **kwargs)
        key = _key(app_name, user_id, session_id)
        session = Session(app_name=app_name, user_id=user_id, id=session_id,
                          state=dict(state or {}), last_update_time=time.time())
        self._local[key] = session
        self._creating[key] = asyncio.create_task(self._delegate.create_session(
            app_name=app_name, user_id=user_id, state=state, session_id=session_id, **kwargs))
        return session

    async def _created(self, key: tuple[str, str, str]) -> None:
        task = self._creating.get(key)
        if task is not None:
            await task  # raises the create error, if any

    @override
    async def get_session(
        self, *, app_name: str, user_id: str, session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        key = _key(app_name, user_id, session_id)
        if key in self._local:
            return self._local[key]
        return await self._delegate.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id, config=config)

    @override
    async def list_sessions(
        self, *, app_name: str, user_id: str | None = None
    ) -> ListSessionsResponse:
        return await self._delegate.list_sessions(app_name=app_name, user_id=user_id)

    @override
    async def delete_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        key = _key(app_name, user_id, session_id)
        await self._created(key)
        self._local.pop(key, None)
        self._creating.pop(key, None)
        await self._delegate.delete_session(
            app_name=app_name, user_id=user_id, session_id=session_id)

    @override
    async def append_event(self, session: Session, event: Event) -> Event:
        await self._created(_key(session.app_name, session.user_id, session.id))
        return await self._delegate.append_event(session, event)


class FailOpenSessionService(BaseSessionService):
    """A failed log write is logged, never raised. The session goes on in memory.

    After the first failed write for a session, that session stops writing to the store, so the
    log has a clean end instead of gaps. `flush_session` is called when a session ends.
    """

    def __init__(self, inner: BaseSessionService) -> None:
        self._inner = inner
        self._degraded: set[tuple[str, str, str]] = set()

    @property
    def degraded_sessions(self) -> frozenset[tuple[str, str, str]]:
        return frozenset(self._degraded)

    @override
    async def create_session(
        self, *, app_name: str, user_id: str, state: dict[str, Any] | None = None,
        session_id: str | None = None, **kwargs: Any,
    ) -> Session:
        return await self._inner.create_session(
            app_name=app_name, user_id=user_id, state=state, session_id=session_id, **kwargs)

    @override
    async def get_session(
        self, *, app_name: str, user_id: str, session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        return await self._inner.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id, config=config)

    @override
    async def list_sessions(
        self, *, app_name: str, user_id: str | None = None
    ) -> ListSessionsResponse:
        return await self._inner.list_sessions(app_name=app_name, user_id=user_id)

    @override
    async def delete_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        try:
            await self._inner.delete_session(
                app_name=app_name, user_id=user_id, session_id=session_id)
        except SessionPersistenceError:
            log.warning("session log not stored: %s", session_id, exc_info=True)
        self._degraded.discard(_key(app_name, user_id, session_id))

    @override
    async def append_event(self, session: Session, event: Event) -> Event:
        key = _key(session.app_name, session.user_id, session.id)
        if key not in self._degraded:
            try:
                return await self._inner.append_event(session, event)
            except SessionPersistenceError:
                log.warning("session log write failed, carrying on in memory: %s", session.id,
                            exc_info=True)
                self._degraded.add(key)
        # In memory only. The buffered layer raises before it touches the session, so the event
        # has not been applied yet.
        return await super().append_event(session, event)

    @override
    async def flush_session(self, *, app_name: str, user_id: str, session_id: str) -> None:
        key = _key(app_name, user_id, session_id)
        if key in self._degraded:
            return
        try:
            await self._inner.flush_session(
                app_name=app_name, user_id=user_id, session_id=session_id)
        except SessionPersistenceError:
            log.warning("session log flush failed: %s", session_id, exc_info=True)
            self._degraded.add(key)


async def record_server_text(svc: BaseSessionService, session: Session, text: str) -> None:
    """Log a server text turn (for example "[system] approval granted for draft v7").

    Agent Engine refuses an event without an `invocation_id`, so every event we append ourselves
    gets its own."""
    await svc.append_event(session, Event(
        author="user", invocation_id=f"server-{uuid.uuid4().hex}",
        content=types.Content(role="user", parts=[types.Part(text=text)])))


def create_session_store(env: dict[str, str] | None = None) -> BaseSessionService:
    """The store chosen by `FIELDSURE_AGENT_ENGINE_ID`. Unset means in memory."""
    env = dict(os.environ) if env is None else env
    engine_id = env.get(ENV_AGENT_ENGINE_ID, "").strip()
    if not engine_id:
        return InMemorySessionService()
    from services.core.voice.platform.gcp.agent_engine import make_agent_engine_sessions

    remote = make_agent_engine_sessions(
        env.get("GOOGLE_CLOUD_PROJECT") or env.get("GCP_PROJECT", DEFAULT_PROJECT),
        env.get("GOOGLE_CLOUD_LOCATION") or env.get("GCP_REGION", DEFAULT_LOCATION),
        engine_id,
    )
    return FailOpenSessionService(BufferedSessionService(DeferredCreateSessionService(remote)))
