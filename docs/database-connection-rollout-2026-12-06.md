# Database connection resilience rollout, 6 December 2026

Owner requested implementation, merge and staging deployment. This record is updated as rollout completes. No live Gemini attempt or new cloud resource is needed.

## Implemented

- Core job reads release their initial connection before Worker HTTP and recheck current access in a new consistent snapshot afterwards.
- Worker stock refresh releases database connections before ERP I/O. Sorted part advisory transaction locks serialize only publication. Database-clock refresh-start timestamps reject older overlapping replies and preserve conservative 60-second freshness; incomplete/stale fallback still fails closed.
- Google identity verification runs before acquiring the login transaction. Invitation SMTP was already outside its write transaction.
- Database pool waits and connect attempts are bounded at five seconds. Invalid unbounded pool configuration is rejected. HTTP pool saturation returns retryable 503. Long checkouts log sanitized duration/pool status and sessions carry service labels.
- Locked duplicate outbox deliveries return retryable busy instead of waiting on the row lock. ERP delivery ordering and idempotency remain unchanged; its owning transaction still spans ERP writes.
- Dedicated local ADK storage uses NullPool rather than retaining a separate idle pool per conversation. Staging managed storage is unaffected.
- Visible screen refresh intervals have 45–60-second jitter; no change to current event authorization or business stock rules.
- Deployment sets pool 2, overflow 0, Core max 2 and Worker max 1 at both service/revision levels; Worker concurrency 2, Core 40. Existing revision pruning is retained. Normal business connection allowance including listeners is eight, with additional operational/rollout headroom required.

## Measurements and acceptance

Read-only SQL before deployment: max_connections 25; superuser_reserved_connections 3; nine idle staging application sessions; no transaction older than 30 seconds. Background pg_stat_activity entries are not all client connection slots. No credentials, tokens or query text are recorded.

Local full suites before final small refinements: 1,552 Python non-integrity tests and 392 real-Postgres tests passed. Web rerun with two test workers passed all 749 tests, lint, formatting and production build. The initial parallel web run had an existing manager keyboard-navigation timing failure (748 passed); it passed in the full bounded-worker rerun. Ruff and mypy passed. Final focused suite after ADK pool, saturation and stock-ordering refinements passed 83 tests. Pool exhaustion returns 503 and recovers once the held connection is released.

Tests cover: twelve simultaneous job loads through one pooled connection; no checked-out connection during ERP/identity verification; assignment change during stock refresh; fresh/expired/incomplete fallback; older reply arriving after newer publication; duplicate locked outbox retry and recovery. A pre-existing test leaked two connections and blocked the next test's TRUNCATE; it now closes its read connections explicitly.

Pending: final focused checks, main push, Cloud Build and deployed smoke/concurrent job reads with post-rollout SQL measurements. Full production-scale load, real ERP outage and live browser/Gemini acceptance are separate from this bounded database rollout.

## First staging rollout and idle cleanup follow-up

Full Cloud Build `f3e50765-3c84-45d5-af5e-d532dc11b0b9` succeeded from source `f16208d`. Clean archive cloud checks passed 1,264 unit tests and 393 real-Postgres tests. The local unit count is larger because repository file-discovery tests see local worktrees.

All twelve staging job reads returned 200 with four concurrent readers and three open SSE streams; maximum observed latency was 0.601 seconds. Auth configuration fingerprint was preserved. Each service had exactly one Ready revision, all image tags matched the build, and the pool/scaling settings were verified. Worker stayed fake ERP with poller off.

Direct inspection then found lingering idle unlabeled sessions predating deployment; none had a transaction. Most drained while investigated. A guarded one-time cleanup terminated the remaining three with `datname=fieldsure_staging`, current database user, empty application_name, backend start before 05:49 UTC, state idle and null transaction start. The active new pools and listener were excluded. [Cleanup evidence](../eval/rehearsal/results/database-connections-cleanup-2026-12-06.json).

Final code follow-up gives business query connections server-side 60-second idle expiry plus TCP keepalives. Pre-ping transparently replaces expired connections; an integration test forces expiry and verifies a different backend is successfully acquired. LISTEN is labelled separately and exempt from idle expiry so healthy event streams are retained. Full local rerun: 1,552 unit tests and 394 Postgres tests passed; 24 focused checks include the final recovery test added after full-suite collection. Ruff and mypy pass. Web remains unchanged since its 749-test/lint/build pass. This follow-up uses the cached build pipeline after these local checks; final deployment measurements follow below.

## Listener lifetime refinement

Live probing confirmed the query idle expiry is active (`1min`), while Cloud SQL reports TCP keepalive idle as zero on its underlying transport. The final listener policy therefore supersedes the interim idle-expiry exemption: LISTEN uses the same 60-second server idle deadline and a 20-second heartbeat. A healthy process keeps the listener alive; an abandoned backend expires without relying on TCP probes. With Cloud Run request CPU, an instance without active requests may also let its listener expire and reconnect when it receives CPU again. On reconnect the hub sends a resync hint, since NOTIFY has no replay.

Real-Postgres listener acceptance uses a 300ms idle deadline and a 50ms heartbeat: the same backend survives beyond the deadline, delivers a notification, and is removed after cancellation. A separate unit check verifies initial listener readiness emits no resync and reconnection does. Query pre-ping recovery after server expiry is tested separately. Final staging acceptance will retain SSE requests for more than 60 seconds, verify healthy listener continuity and query-pool expiry, then read the job again to verify recovery.

Final listener-aware source passed the complete local suites: 1,553 unit tests, 396 real-Postgres tests, Ruff and mypy. Web remains unchanged since its 749-test/lint/build pass. Focused listener, pool, architecture and query-layer checks passed 36 tests plus the resync unit check. The final cached rollout uses a clean archive of this checked source.
