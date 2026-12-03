"""The Google Cloud part of the session store: Agent Engine Sessions through ADK.

Everything that names a Google Cloud service lives under `platform/gcp/`, so another cloud
means adding a sibling folder and one branch in `session_store.create_session_store`.
Uses Application Default Credentials. No API keys.
"""
from __future__ import annotations

from google.adk.sessions import VertexAiSessionService
from google.adk.sessions.base_session_service import BaseSessionService


def make_agent_engine_sessions(project: str, location: str, engine_id: str) -> BaseSessionService:
    return VertexAiSessionService(project=project, location=location, agent_engine_id=engine_id)
