"""Check existing managed ADK storage with one disposable record; no Gemini call."""
import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from google.adk.events import Event, EventActions
from google.genai import types

from services.core.voice.platform.gcp.agent_engine import make_agent_engine_sessions
from services.core.voice.session_store import create_session_store


async def main():
    record = {"start": datetime.now(UTC).isoformat(), "gemini_attempts": 0}
    session_id = str(uuid.uuid4())
    keys = {"app_name": "fieldsure", "user_id": "acceptance-storage-" + session_id,
            "session_id": session_id}
    env = {"FIELDSURE_AGENT_ENGINE_ID": "6461513177090752512",
           "GOOGLE_CLOUD_PROJECT": "vaani-field-copilot-2026",
           "GOOGLE_CLOUD_LOCATION": "asia-south1"}
    record.update(session_id=session_id, backend="existing fieldsure-sessions Agent Engine")
    first = create_session_store(env)
    second = None
    # Strict delegate used only to verify deletion; no fail-open cleanup assertion.
    strict = make_agent_engine_sessions(env["GOOGLE_CLOUD_PROJECT"],
                                       env["GOOGLE_CLOUD_LOCATION"],
                                       env["FIELDSURE_AGENT_ENGINE_ID"])
    try:
        session = await first.create_session(**keys, state={"business": {"version": 1}})
        await first.append_event(session, Event(author="user", invocation_id="storage-probe",
            actions=EventActions(state_delta={"business": {"version": 2}}),
            content=types.Content(role="user", parts=[
                types.Part(text="Synthetic storage probe.")])))
        await first.flush_session(**keys)
        assert not first.degraded_sessions
        await first.close()
        second = create_session_store(env)
        restored = await second.get_session(**keys)
        assert restored is not None and restored.id == session_id
        assert restored.state["business"]["version"] == 2
        assert any(event.invocation_id == "storage-probe" for event in restored.events)
        record.update(verdict="PASS", custom_id_preserved=True, state_restored=True,
                      event_restored=True, event_count=len(restored.events), degraded=False)
    except Exception as exc:
        record.update(verdict="FAIL", error_type=type(exc).__name__)
    finally:
        for service in (first, second):
            if service is not None:
                await service.close()
        try:
            await strict.delete_session(**keys)
            assert await strict.get_session(**keys) is None
            record["cleanup"] = "disposable session deleted and absence verified"
        except Exception as exc:
            record.update(cleanup="unverified", cleanup_error_type=type(exc).__name__)
        record["end"] = datetime.now(UTC).isoformat()
        Path("eval/rehearsal/results/session-storage-managed-2026-12-06.json").write_text(
            json.dumps(record, indent=2) + "\n")
    print(json.dumps(record))


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(asyncio.wait_for(main(), timeout=55))
