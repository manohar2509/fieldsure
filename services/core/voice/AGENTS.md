# Voice rules

One ADK `LlmAgent` in `run_live` (`google-adk` and `google-genai` are pinned). The session reducer is pure: no I/O, no clock, tested with the fake Live source in `tests/voice`.
- There is no commit tool. The model never sees a commit, an approval or money fields; the server injects actor, job, session and turn in `before_tool_callback` and asks `domain/state/gate.py` whether a tool is legal.
- A reconnect, a renewal or a mode switch opens a new session through `db/repo/sessions.py`, and the first turn is a summary built from Postgres. Chat history is never replayed.
- Keep the browser messages in step with `apps/web/src/voice/protocol.ts`.
- Unit tests use fakes, never Gemini.
