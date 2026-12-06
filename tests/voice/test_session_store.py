"""The session store: chosen by one variable, fail-open, buffered, created off the hot path."""
from __future__ import annotations

import asyncio

import pytest
from google.adk.errors import SessionPersistenceError
from google.adk.events.event import Event
from google.adk.sessions import BufferedSessionService, InMemorySessionService
from google.adk.sessions.base_session_service import BaseSessionService
from google.genai import types

from services.core.voice.session_store import (
    DeferredCreateSessionService,
    FailOpenSessionService,
    create_session_store,
    record_server_text,
    session_namespace,
)

APP, USER = "fieldsure", "T-17"


def event(text: str = "hi", invocation_id: str = "inv-1") -> Event:
    return Event(author="user", invocation_id=invocation_id,
                 content=types.Content(role="user", parts=[types.Part(text=text)]))


class FakeStore(BaseSessionService):
    """A store that can be told to fail, and that records what it was asked to do."""

    def __init__(self, fail_appends: bool = False, fail_create: bool = False,
                 create_delay: float = 0.0) -> None:
        self.fail_appends, self.fail_create, self.create_delay = fail_appends, fail_create, create_delay
        self.created: list[str] = []
        self.appended: list[str] = []
        self.flushed: list[str] = []
        self.inner = InMemorySessionService()

    async def create_session(self, *, app_name, user_id, state=None, session_id=None, **kw):
        await asyncio.sleep(self.create_delay)
        if self.fail_create:
            raise ConnectionError("create failed")
        self.created.append(session_id)
        return await self.inner.create_session(
            app_name=app_name, user_id=user_id, state=state, session_id=session_id)

    async def get_session(self, *, app_name, user_id, session_id, config=None):
        return await self.inner.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id, config=config)

    async def list_sessions(self, *, app_name, user_id=None):
        return await self.inner.list_sessions(app_name=app_name, user_id=user_id)

    async def delete_session(self, *, app_name, user_id, session_id):
        await self.inner.delete_session(app_name=app_name, user_id=user_id, session_id=session_id)

    async def append_event(self, session, event):
        if self.fail_appends:
            raise ConnectionError("store is down")
        self.appended.append(event.content.parts[0].text)
        return await super().append_event(session, event)

    async def flush_session(self, *, app_name, user_id, session_id):
        self.flushed.append(session_id)


def stack(store: FakeStore) -> FailOpenSessionService:
    return FailOpenSessionService(BufferedSessionService(DeferredCreateSessionService(store)))


# ---- the choice of store -----------------------------------------------------------------

def test_unset_variable_means_memory():
    assert isinstance(create_session_store({}), InMemorySessionService)
    assert isinstance(create_session_store({"FIELDSURE_AGENT_ENGINE_ID": "  "}), InMemorySessionService)


def test_backend_namespace_is_stable_without_credentials_and_isolates_backends():
    a = session_namespace({"FIELDSURE_ADK_DATABASE_URL":
                           "postgresql+psycopg://alice:secret@localhost/adk"})
    b = session_namespace({"FIELDSURE_ADK_DATABASE_URL":
                           "postgresql+psycopg://bob:changed@localhost/adk"})
    other = session_namespace({"FIELDSURE_ADK_DATABASE_URL":
                               "postgresql+psycopg://alice:secret@localhost/other"})
    assert a == b and a != other and len(a) == 64
    assert session_namespace({"GCP_PROJECT": "one", "FIELDSURE_AGENT_ENGINE_ID": "1"}) != (
        session_namespace({"GCP_PROJECT": "two", "FIELDSURE_AGENT_ENGINE_ID": "1"}))
    assert session_namespace({"GCP_PROJECT": "one", "GOOGLE_CLOUD_PROJECT": "two"}) == (
        session_namespace({"GCP_PROJECT": "two"}))


def test_an_engine_id_means_the_wrapped_managed_store(monkeypatch):
    made = {}

    def fake(project, location, engine_id):
        made.update(project=project, location=location, engine_id=engine_id)
        return FakeStore()

    monkeypatch.setattr(
        "services.core.voice.platform.gcp.agent_engine.make_agent_engine_sessions", fake)
    store = create_session_store({"FIELDSURE_AGENT_ENGINE_ID": "6461513177090752512"})
    assert made == {"project": "vaani-field-copilot-2026", "location": "asia-south1",
                    "engine_id": "6461513177090752512"}
    assert isinstance(store, FailOpenSessionService)
    assert isinstance(store._inner, BufferedSessionService)
    assert isinstance(store._inner._delegate, DeferredCreateSessionService)


def test_project_and_location_come_from_the_environment(monkeypatch):
    made = {}
    monkeypatch.setattr(
        "services.core.voice.platform.gcp.agent_engine.make_agent_engine_sessions",
        lambda p, loc, e: made.update(p=p, loc=loc) or FakeStore())
    create_session_store({"FIELDSURE_AGENT_ENGINE_ID": "1", "GOOGLE_CLOUD_PROJECT": "other",
                          "GOOGLE_CLOUD_LOCATION": "us-central1"})
    assert made == {"p": "other", "loc": "us-central1"}


@pytest.mark.parametrize("settings", [
    {"FIELDSURE_AGENT_ENGINE_ID": "1"},
    {"DATABASE_URL": "postgresql+psycopg://localhost/adk"},
    {"DATABASE_URL": "postgresql+psycopg://alias/adk"},
    {"FIELDSURE_ADK_DATABASE_URL": "postgresql://localhost/adk"},
    {"FIELDSURE_ADK_DATABASE_URL": "sqlite:///adk.db"},
    {"FIELDSURE_ADK_DATABASE_URL": "invalid-secret-url"},
    {"DATABASE_URL": "invalid-business-secret-url"},
    {"DATABASE_URL": ""},
])
def test_database_configuration_fails_closed_without_exposing_urls(settings):
    env = {"FIELDSURE_ADK_DATABASE_URL": "postgresql+psycopg://localhost/adk",
           "DATABASE_URL": "postgresql+psycopg://localhost/business", **settings}
    with pytest.raises(ValueError) as caught:
        create_session_store(env)
    assert "secret" not in str(caught.value)
    assert "://" not in str(caught.value)


# ---- writes go through, in the background ------------------------------------------------

@pytest.mark.asyncio
async def test_events_reach_the_store_and_flush_waits_for_them():
    store = FakeStore()
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))
    await svc.append_event(session, event("two", "inv-2"))
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")
    assert store.appended == ["one", "two"] and store.created == ["s1"]
    assert [e.content.parts[0].text for e in session.events] == ["one", "two"]


@pytest.mark.asyncio
async def test_create_session_returns_before_the_remote_create_finishes():
    store = FakeStore(create_delay=0.3)
    svc = stack(store)
    started = asyncio.get_running_loop().time()
    await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    assert asyncio.get_running_loop().time() - started < 0.1  # not waiting for the 0.3 s create
    assert store.created == []
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")


@pytest.mark.asyncio
async def test_the_session_can_be_read_back_at_once():
    svc = stack(FakeStore(create_delay=0.2))
    await svc.create_session(app_name=APP, user_id=USER, session_id="s1", state={"actor": "T-17"})
    got = await svc.get_session(app_name=APP, user_id=USER, session_id="s1")
    assert got is not None and got.state == {"actor": "T-17"}


@pytest.mark.asyncio
async def test_writes_wait_for_the_remote_create_so_the_order_is_kept():
    store = FakeStore(create_delay=0.1)
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")
    assert store.created == ["s1"] and store.appended == ["one"]


# ---- fail open ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_failing_store_never_stops_the_session(caplog):
    store = FakeStore(fail_appends=True)
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))  # accepted, the write fails in the background
    await asyncio.sleep(0.05)
    for i in range(3):  # later appends raise inside the buffer. The wrapper must absorb them
        await svc.append_event(session, event(f"later {i}", f"inv-{i}"))
    texts = [e.content.parts[0].text for e in session.events]
    assert texts == ["one", "later 0", "later 1", "later 2"]  # each event once, none lost
    assert (APP, USER, "s1") in svc.degraded_sessions
    assert "carrying on in memory" in caplog.text


@pytest.mark.asyncio
async def test_after_a_failure_the_session_stops_writing_to_the_store():
    store = FakeStore(fail_appends=True)
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))
    await asyncio.sleep(0.05)
    await svc.append_event(session, event("two", "inv-2"))
    store.fail_appends = False  # the store recovers, but this session's log has ended cleanly
    await svc.append_event(session, event("three", "inv-3"))
    await asyncio.sleep(0.05)
    assert store.appended == []


@pytest.mark.asyncio
async def test_a_failure_in_one_session_does_not_degrade_another():
    store = FakeStore()
    svc = stack(store)
    a = await svc.create_session(app_name=APP, user_id=USER, session_id="a")
    b = await svc.create_session(app_name=APP, user_id=USER, session_id="b")
    store.fail_appends = True
    await svc.append_event(a, event("lost"))
    await asyncio.sleep(0.05)
    await svc.append_event(a, event("local", "inv-2"))
    store.fail_appends = False
    await svc.append_event(b, event("kept"))
    await svc.flush_session(app_name=APP, user_id=USER, session_id="b")
    assert store.appended == ["kept"]
    assert (APP, USER, "b") not in svc.degraded_sessions


@pytest.mark.asyncio
async def test_a_failed_remote_create_does_not_stop_the_session_either():
    store = FakeStore(fail_create=True)
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))
    await asyncio.sleep(0.05)
    await svc.append_event(session, event("two", "inv-2"))
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")  # does not raise
    assert [e.content.parts[0].text for e in session.events] == ["one", "two"]


@pytest.mark.asyncio
async def test_flush_at_the_end_logs_a_failure_and_does_not_raise(caplog):
    store = FakeStore(fail_appends=True)
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await svc.append_event(session, event("one"))
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")
    assert (APP, USER, "s1") in svc.degraded_sessions


@pytest.mark.asyncio
async def test_the_buffered_layer_raises_and_only_the_wrapper_makes_it_safe():
    """Without the wrapper the same store would break the next append. This is why it exists."""
    store = FakeStore(fail_appends=True)
    raw = BufferedSessionService(DeferredCreateSessionService(store))
    session = await raw.create_session(app_name=APP, user_id=USER, session_id="s1")
    await raw.append_event(session, event("one"))
    await asyncio.sleep(0.05)
    with pytest.raises(SessionPersistenceError):
        await raw.append_event(session, event("two", "inv-2"))


@pytest.mark.asyncio
async def test_events_we_append_ourselves_keep_their_invocation_id():
    store = FakeStore()
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    injected = event("[system] approval granted for draft v7", invocation_id="inject-1")
    await svc.append_event(session, injected)
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")
    assert session.events[0].invocation_id == "inject-1"


@pytest.mark.asyncio
async def test_server_text_is_logged_with_its_own_invocation_id():
    store = FakeStore()
    svc = stack(store)
    session = await svc.create_session(app_name=APP, user_id=USER, session_id="s1")
    await record_server_text(svc, session, "[system] approval granted for draft v7")
    await record_server_text(svc, session, "[system] approval granted for draft v8")
    await svc.flush_session(app_name=APP, user_id=USER, session_id="s1")
    ids = [e.invocation_id for e in session.events]
    assert all(i.startswith("server-") for i in ids) and len(set(ids)) == 2
    assert store.appended == ["[system] approval granted for draft v7",
                              "[system] approval granted for draft v8"]
