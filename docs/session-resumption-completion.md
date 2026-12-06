# Job conversation continuity implementation

Status: 6 December 2026, merged to main and deployed to staging. [Deployment record](session-continuity-deployment-2026-12-06.md): source `797efd1`, successful build `525c0f44`, migrations through 0010.
Owner approved CR32. Migrations 0009 and 0010 are applied on staging.

For a step-by-step diagram and plain-language explanation of the whole lifecycle, see [Session continuity: the full lifecycle](session-continuity-lifecycle.md).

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

Completed: implementation, merge, staging migrations/deployment, local real-Vertex lifecycle checks and separate managed storage checks. Remaining: physical browser/microphone with Gemini and full staging voice/business-flow acceptance, including a combined managed-storage/Runner/browser run. Earlier fake-provider acceptance used no paid connections; live-run evidence is recorded below. Existing timed renewal remains in place.

## Local checks

Ruff and mypy passed (148 source files). Python: 1,545 tests without database dependencies and 384 real-Postgres integrity tests passed. Web: 726 tests, ESLint, formatting, TypeScript and production build passed. Existing test deprecation warnings and the production bundle-size warning remain. Probe processes were stopped and both disposable databases removed after evidence capture. Browser evidence precedes the final connection-generation audit columns and language-helper extraction; the final automated suites cover those changes.

Latest main (`2f92ec8`, Ops Insights) was merged into this branch as `eba9f3b`. Post-merge web acceptance passed 744 tests, lint, formatting, type checking and production build; Python lint/type checking and 1,545 tests without database dependencies also passed. Implementation commits are `f8e397e` and `cf71d50`. At that earlier checkpoint these commits were local; the deployment record above supersedes that status.
Post-merge real-Postgres acceptance also passed all 384 integrity tests. Working tree checks passed without whitespace errors.

## Real Vertex acceptance follow-up

Owner approved total cap 54. [Live results](../eval/rehearsal/results/session-resumption-live-2026-12-06.md) record six attempts (49–54), 6.84375 seconds of additional synthetic input including silence, clean same-ADK handle reuse, mode-change reconstruction, invalid-handle fallback and uncertain-writer generation isolation. No probe-job commit or deployment occurred; disposable databases were removed. One first-answer completion assertion is partial due to the harness waiting on a tool-related turn end. The reconnect answer completed. Physical browser/microphone with Gemini, the combined live Runner on managed storage and full staging voice/business-flow acceptance remain unproven. The cap is exhausted.

The separate [managed storage probe](../eval/rehearsal/results/session-storage-managed-2026-12-06.json) then passed against the existing Agent Engine instance: custom ID preserved, state version 2 and the event retrieved by a new service instance, no degraded writes, disposable session deleted and absence verified. It used zero Gemini attempts. This verifies the backend storage contract; it is not a combined managed-storage/Gemini/browser run. Final checks: 1,548 Python tests without database dependencies, 384 real-Postgres tests, Ruff and mypy passed. The web code is unchanged since its 744-test/build pass.

Deployment and post-deploy REST/role/asset checks are complete. Full staging voice acceptance remains open; no post-deploy Gemini attempt was made under the exhausted cap.
