"""Local browser probe with real Postgres/ADK storage and a fake provider. No Gemini calls.

Use only freshly created disposable databases named fs_accept_* and adk_accept_*.
See docs/session-registry-implementation.md for invocation and evidence limits.
"""
import os

from sqlalchemy.engine import make_url

from services.core.app.main import create_app
from services.core.voice import conversation
from services.core.voice.conversation import PersistentAdkAdapter
from services.core.voice.prompt import INSTRUCTION
from tests.voice.test_persistent_conversation_pg import ProviderRunner

if not (make_url(os.environ["DATABASE_URL"]).database or "").startswith("fs_accept_"):
    raise RuntimeError("Probe requires a disposable fs_accept_* business database")
session_database = make_url(os.environ["FIELDSURE_ADK_DATABASE_URL"]).database or ""
if not session_database.startswith("adk_accept_"):
    raise RuntimeError("Probe requires a disposable adk_accept_* session database")

# The fake emits actual ADK Events through the real persistence adapter; it never
# instantiates a Google model connection or consumes a live-session budget.
conversation.Runner = ProviderRunner
app = create_app()
app.state.voice_adapter_factory = lambda runtime: PersistentAdkAdapter(
    runtime, "gemini-live-test", INSTRUCTION)


@app.get("/v1/acceptance/status")
def status():
    """Disposable probe metadata only; no handle, token or transcript content."""
    return {"runs": [{"adk_session_id": call.id,
                       "used_handle": bool(call.config.session_resumption.handle),
                       "phase": runner.session.state.get("business", {}).get("phase"),
                       "draft_version": (runner.session.state.get("business", {}).get("draft")
                                         or {}).get("version")}
                      for runner in ProviderRunner.instances for call in runner.calls]}
