"""Real ADK storage contract, isolated from FieldSure's business schema and Gemini."""
import uuid

import pytest
from google.adk.events import Event, EventActions
from google.genai import types
from sqlalchemy import create_engine, inspect, text

from services.core.voice.session_store import create_session_store

pytestmark = [pytest.mark.integrity, pytest.mark.asyncio]


@pytest.fixture
def adk_url(admin_url):
    name = "adk_" + uuid.uuid4().hex[:10]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield admin_url.rsplit("/", 1)[0] + "/" + name
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


async def test_state_and_events_survive_service_recreation_and_remain_user_scoped(adk_url):
    env = {"FIELDSURE_ADK_DATABASE_URL": adk_url,
           "DATABASE_URL": "postgresql+psycopg://localhost/business"}
    identity = {"app_name": "fieldsure", "user_id": "T-17", "session_id": "job-conversation"}
    first = create_session_store(env)
    try:
        session = await first.create_session(**identity, state={"job_id": "WO-4412"})
        await first.append_event(session, Event(
            author="fieldsure_voice", invocation_id="inv-1",
            content=types.Content(role="model", parts=[types.Part(text="Draft saved")]),
            actions=EventActions(state_delta={"draft_version": 4})))
    finally:
        await first.close()

    second = create_session_store(env)
    try:
        restored = await second.get_session(**identity)
        assert restored is not None
        assert restored.id == identity["session_id"]
        assert restored.state == {"job_id": "WO-4412", "draft_version": 4}
        assert [event.content.parts[0].text for event in restored.events] == ["Draft saved"]
        assert await second.get_session(**{**identity, "user_id": "T-18"}) is None
        assert await second.get_session(**{**identity, "app_name": "another-app"}) is None
        assert await second.get_session(**{**identity, "session_id": "missing"}) is None
    finally:
        await second.close()

    engine = create_engine(adk_url)
    try:
        assert "drafts" not in inspect(engine).get_table_names()
        assert "sessions" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
