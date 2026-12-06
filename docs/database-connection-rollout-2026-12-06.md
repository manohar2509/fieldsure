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
