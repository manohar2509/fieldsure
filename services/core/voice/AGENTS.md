# Voice rules

One ADK `LlmAgent` in `run_live` (`google-adk` and `google-genai` are pinned). The session reducer is pure: no I/O, no clock, tested with the fake Live source in `tests/voice`.
- There is no commit tool. The model never sees a commit, an approval or money fields; the server injects actor, job, session and turn in `before_tool_callback` and asks `domain/state/gate.py` whether a tool is legal.
- A reconnect, renewal or mode switch opens a fresh safety epoch through `db/repo/sessions.py` and invalidates old confirmation windows. Reuse the job's ADK generation after a healthy drain; an uncertain writer requires a linked new generation. Resume an eligible Gemini handle, otherwise use a bounded labelled text-history view and current business checkpoint. Never replay historical tool calls, audio or confirmations as fresh input.
- Keep the browser messages in step with `apps/web/src/voice/protocol.ts`.
- Unit tests use fakes, never Gemini.
