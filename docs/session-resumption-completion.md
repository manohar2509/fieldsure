# Job conversation continuity implementation

Status: 6 December 2026, local branch implementation. Not merged or deployed.
Owner approved CR32. Migrations 0009 and 0010 are required before rollout.

## Identity and reconnects

A logical conversation belongs to the storage namespace, technician and job. Every browser connection still creates a new safety session. After a healthy runner drain, the next connection retrieves the same ADK session. A persisted Gemini handle is eligible only with matching configuration and a recent checkpoint (currently ten minutes).

The ADK session and Gemini session are different layers. ADK retains events and application state; Gemini retains streaming context through an eligible resumption handle. Closing a browser does not itself require a new ADK conversation. Resumption remains conditional: an uncertain writer, missing archive or unhealthy drain allocates a linked ADK generation. A rejected handle gets one fresh-provider fallback. Changing configuration also starts fresh provider context. These paths retain the saved business draft.

## Authority and intercepts

Postgres remains business authority. ADK state contains a maintained projection of the job, draft, lines and current approval decisions. A content hash detects approval changes even when draft version stays unchanged; it is not a monotonic business revision. Each projection is freshly read under business locks. Domain notifications refresh it and delayed notifications are checked against current facts.

Tool callbacks capture the safety session, turn and utterance before awaiting anything. Restored tool-call IDs cannot execute again. Opening progression waits for fresh speech or the existing matching approval transition. Browser speech markers suppress restored transcripts as fresh input; they cannot authorize confirmation. Version, ownership, playback and confirmation-window checks remain server side.

History is not routinely fetched from the Postgres transcript archive on reconnect. A valid handle carries provider context. Fresh-provider fallback receives at most six labelled text snippets (1,200 characters total) from ADK, plus current server facts and profile-language instructions. Old tools, media and confirmation text are excluded. Stored handles are server-only and stripped from ADK archive events and known SDK handle logs.

## Acceptance and remaining gates

Real Postgres tests cover clean reuse, uncertain takeover, stale writers and turns, projection refresh, handle rejection and invalidation, configuration changes, and actual ADK Runner history behavior with a fake model. The browser probe uses a real browser, native WebSocket and Postgres with a fake provider and synthetic audio engine. It recovered the same ADK ID and handle after restarting the backend, sent no audio before readiness and created no transaction for the probe job.

Evidence: [local browser results](../eval/rehearsal/results/session-resumption-local-2026-12-06.json). The optional probe is dev-only (`eval/session_resumption_probe.py` and `apps/web/dev/session-acceptance.html`), restricted to disposable database names. It is not live Gemini or microphone evidence.

Pending: separately budgeted real Vertex/Gemini acceptance, physical microphone/browser acceptance, review/merge, staging migration and deployment acceptance. The requested additional live budget is awaiting an answer. No paid connection was used for this implementation acceptance. Production readiness must not be inferred from fake-provider results. Existing timed renewal remains in place.

## Local checks

Ruff and mypy passed (148 source files). Python: 1,545 tests without database dependencies and 384 real-Postgres integrity tests passed. Web: 726 tests, ESLint, formatting, TypeScript and production build passed. Existing test deprecation warnings and the production bundle-size warning remain. Probe processes were stopped and both disposable databases removed after evidence capture. Browser evidence precedes the final connection-generation audit columns and language-helper extraction; the final automated suites cover those changes.

Latest main (`2f92ec8`, Ops Insights) was merged into this branch as `eba9f3b`. Post-merge web acceptance passed 744 tests, lint, formatting, type checking and production build; Python lint/type checking and 1,545 tests without database dependencies also passed. Implementation commits are `f8e397e` and `cf71d50`. These commits are local and have not been pushed or deployed.
Post-merge real-Postgres acceptance also passed all 384 integrity tests. Working tree checks passed without whitespace errors.
