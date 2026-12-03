# Web app rules

React, Vite and TypeScript in strict mode. Run `make web-install`, then `make web-lint`, `make web-test` and `make web-build` from the repository root before saying done.

- API types are generated from Core's OpenAPI (`npm run gen:api`) into a git-ignored file. Never hand-write them and never commit generated code.
- Event names come from `services/core/domain/events.py`; a test fails if the web list differs. Phases, tool names and error codes use the Core spelling.
- Read the event stream with `fetch` and an `Authorization: Bearer` header. Never use `EventSource` and never put a token in a URL.
- Money is integer paise everywhere; format only for display. UI wording is plain and human.
- The voice socket messages are in `src/voice/protocol.ts` and the fake server in `dev/`; change them together and record the change in `docs/change-requests.md`.
