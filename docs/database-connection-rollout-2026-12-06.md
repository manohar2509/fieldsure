# Database connection resilience rollout, 6 December 2026

Completed: implemented, pushed to main and deployed to staging. Final runtime source is `e6b87a6`, build `84317e8f-02c3-402b-9104-471cf2524ef9` (SUCCESS). Final acceptance is recorded below. No Gemini attempt or new cloud resource was used.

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

The pending checks listed at the initial checkpoint are complete; see final acceptance below. Full production-scale load, real ERP outage and live browser/Gemini acceptance are separate from this bounded database rollout.

## First staging rollout and idle cleanup follow-up

Full Cloud Build `f3e50765-3c84-45d5-af5e-d532dc11b0b9` succeeded from source `f16208d`. Clean archive cloud checks passed 1,264 unit tests and 393 real-Postgres tests. The local unit count is larger because repository file-discovery tests see local worktrees.

All twelve staging job reads returned 200 with four concurrent readers and three open SSE streams; maximum observed latency was 0.601 seconds. Auth configuration fingerprint was preserved. Each service had exactly one Ready revision, all image tags matched the build, and the pool/scaling settings were verified. Worker stayed fake ERP with poller off.

Direct inspection then found lingering idle unlabeled sessions predating deployment; none had a transaction. Most drained while investigated. A guarded one-time cleanup terminated the remaining three with `datname=fieldsure_staging`, current database user, empty application_name, backend start before 05:49 UTC, state idle and null transaction start. The active new pools and listener were excluded. [Cleanup evidence](../eval/rehearsal/results/database-connections-cleanup-2026-12-06.json).

Final code follow-up gives business query connections server-side 60-second idle expiry plus TCP keepalives. Pre-ping transparently replaces expired connections; an integration test forces expiry and verifies a different backend is successfully acquired. LISTEN is labelled separately and exempt from idle expiry so healthy event streams are retained. Full local rerun: 1,552 unit tests and 394 Postgres tests passed; 24 focused checks include the final recovery test added after full-suite collection. Ruff and mypy pass. Web remains unchanged since its 749-test/lint/build pass. This follow-up uses the cached build pipeline after these local checks; final deployment measurements follow below.

## Listener lifetime refinement

Live probing confirmed the query idle expiry is active (`1min`), while Cloud SQL reports TCP keepalive idle as zero on its underlying transport. The final listener policy therefore supersedes the interim idle-expiry exemption: LISTEN uses the same 60-second server idle deadline and a 20-second heartbeat. A healthy process keeps the listener alive; an abandoned backend expires without relying on TCP probes. With Cloud Run request CPU, an instance without active requests may also let its listener expire and reconnect when it receives CPU again. On reconnect the hub sends a resync hint, since NOTIFY has no replay.

Real-Postgres listener acceptance uses a 300ms idle deadline and a 50ms heartbeat: the same backend survives beyond the deadline, delivers a notification, and is removed after cancellation. A separate unit check verifies initial listener readiness emits no resync and reconnection does. Query pre-ping recovery after server expiry is tested separately. Final staging acceptance will retain SSE requests for more than 60 seconds, verify healthy listener continuity and query-pool expiry, then read the job again to verify recovery.

Final listener-aware source passed the complete local suites: 1,553 unit tests, 396 real-Postgres tests, Ruff and mypy. Web remains unchanged since its 749-test/lint/build pass. Focused listener, pool, architecture and query-layer checks passed 36 tests plus the resync unit check. The final cached rollout uses a clean archive of this checked source.

## Final staging acceptance

Final cached build `84317e8f-02c3-402b-9104-471cf2524ef9` succeeded from a clean archive of main `e6b87a6`, after the complete local checks above. Intermediate cached build `48b9315a-c5b0-4a03-b8c5-bc9c073c4d87` succeeded with query expiry before the listener heartbeat refinement. Initial archive build `eba812eb` was cancelled and replaced by the clean-archive full build; it is not counted as successful acceptance.

| Service | Final Ready revision | Service / revision max | Request concurrency |
| --- | --- | --- | --- |
| Core | `fieldsure-core-staging-00035-ts8` | 2 / 2 | 40 |
| Worker | `fieldsure-worker-staging-00034-8ct` | 1 / 1 | 2 |
| Web | `fieldsure-web-staging-00029-rrj` | 20 / 3 (no SQL pool) | 80 |

All have exactly one revision, 100% traffic on it, and image tags matching the final build. Core and Worker both have pool size 2, overflow 0, checkout timeout 5. Worker remains fake ERP with poller off. Google sign-in configuration fingerprint and staging demo-login configuration were preserved. Migration deployment succeeded without a reseed; schema remains 0010.

Twelve job reads with four concurrent readers and three live SSE streams all returned 200. Maximum observed latency was 0.654 seconds. The streams stayed open for another 70 seconds: application-labelled connections fell from eight (four Core query connections, two listeners, two Worker query connections) to four (two Core query connections and two listeners). All Worker query connections and two Core query connections expired; remaining Core activity was not claimed to be quiescent. The next job read returned 200 and query connections reopened as needed. Sign-out returned 200. No transaction older than 30 seconds appeared in any sample, and no ERROR-level log entries were found for the final Core/Worker revisions when checked.

Two DBeaver sessions and two unlabeled sessions were also observed during this run. They are reported separately from the new labelled application pools and were not terminated. Aggregate connection charts therefore should not be treated as application pool usage. The staging application's observed peak of eight matches its configured normal allowance; rollout and operator headroom remain necessary.

After verifying only final revisions remained, a second guarded cleanup removed three idle legacy listener/unlabeled sessions predating the final Core revision. Current final listeners and all open transactions were excluded. These old sessions did not have the final heartbeat/idle-expiry protocol. Both cleanup scopes and exact results are retained in the evidence.

Evidence:

- [Final deployed images, limits and environment settings](../eval/rehearsal/results/database-connections-deployment-2026-12-06.json)
- [Concurrent reads, 70-second idle observation and recovery](../eval/rehearsal/results/database-connections-staging-2026-12-06.json)
- [Guarded legacy-session cleanup](../eval/rehearsal/results/database-connections-cleanup-2026-12-06.json)

This is bounded staging database acceptance, not a production-scale technician load benchmark or live Gemini/browser acceptance. Larger-scale capacity, real ERP outage testing and the existing live voice acceptance gates remain open. No new live voice budget was consumed.
