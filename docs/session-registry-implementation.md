# Persistent job conversations: first implementation stage

6 Dec 2026. Branch `codex/session-state-analysis`, reconciled with origin/main `1d65532`.

## Delivered foundation

`FIELDSURE_ADK_DATABASE_URL` selects ADK DatabaseSessionService on a dedicated Postgres database. Use `postgresql+psycopg`; SQLAlchemy asyncio support is an explicit dependency. `DATABASE_URL` must also be supplied so the factory can reject equal database names. Both URLs may share a Postgres server, but not a database. Supplying the managed engine ID at the same time is an error; invalid configuration never silently falls back to memory. No credentials are included in application validation errors. With neither backend configured, disposable memory remains the default.

Create the dedicated database administratively before opting in. For host development, an example URL is `postgresql+psycopg://fieldsure:fieldsure@localhost:5432/fieldsure_adk`; inside compose use `db` as host. The ADK SDK creates/manages its own session tables in that database. FieldSure Alembic must not migrate them. No automatic database creation, cloud resource, environment activation or staging change is included.

Session close now drains available history through flush_session and disposes a database session service's pool. Cleanup is idempotent and has a five-second bound after the current runner cancellation. Cleanup failure is logged; it cannot undo a saved business transaction. This is bounded best effort, not guaranteed crash-safe delivery of buffered remote history. A deferred create with no events still has the existing wrapper lifecycle limitations; no claim of complete managed shutdown recovery is made.

Real-Postgres acceptance retrieves state_delta and conversation events using a newly constructed service after closing the first. Negative checks cover different user/app/session and misconfigured or conflicting backends. This proves the storage contract, not runtime job-session reuse: the application still creates a new ADK record on each voice opening, and does not yet seed the draft projection.

## Proposed registry contract, pending frozen-interface approval

Change request 32 requests a business-schema registry. Suggested relational shape, subject to lock/concurrency tests:

- Conversation: server-generated ID, environment, job ID, actor ID, generation, backend kind and backend resource ID, lifecycle status, created/updated timestamps. Unique `(environment, job_id, actor_id, generation)` and at most one non-archived generation per that job/actor/environment. Assignment changes require a new owner's partition.
- Ownership: references conversation and existing live_sessions row; immutable owner UUID/generation plus database-time lease expiry. Unique active ownership per actor preserves existing cross-job policy. Conditional heartbeat/release must match owner and safety session. Do not allow old cleanup to clear a new owner.
- Provider checkpoint: owner/provider attempt, encrypted or access-restricted handle, eligible flag, update sequence, model/config fingerprint and checkpoint metadata. Old owner updates fail compare-and-swap. Never put raw handle values into UI, logs or telemetry.
- Business context revision: monotonically advances for context-changing job/draft/approval transitions in the same transaction. Do not reuse draft version as an approval revision. Review existing event sequence before adding another counter.

The normal ownership handoff fences the old safety session, stops/drains its runner, then attaches the replacement. Keep transaction locks short and never hold them during ADK/provider calls. Uncertain remote termination forbids reusing that handle; unproven history-writer exclusion requires deferred takeover or an explicitly linked new ADK generation. These exceptional paths must be visible and recover the same saved job draft.

Do not introduce registry lock order implicitly. Review every acquisition path against existing live-session, work-order, draft, policy, inventory and confirmation ordering before coding the migration/repository. A lease is not a replacement for workflow fencing.

## Next implementation gate

Approve change request 32 before changing frozen schema/API. Then implement registry allocation and immutable invocation binding with real-Postgres concurrent takeover tests. Specify browser ready/retry messages before changing client behavior. Wire ADK get/create to the verified registry only after ownership is established; never catch arbitrary create errors and assume an existing authorised session. Keep current fresh-summary behavior as fallback until bounded history selection, provider handles and confirmation provenance pass the readiness review gates.

No live Gemini sessions are needed for this foundation. Provider continuity and token savings remain untested and require a separately approved live run.

## Validation, 6 Dec 2026

- `make lint`: Ruff and mypy pass (142 source files).
- `make test`: 1,537 pass, 368 deselected.
- Real local Postgres, `python -m pytest -m integrity -q`: 368 pass, 1,537 deselected.
- Focused storage/adapter suite: 51 pass, including new service-instance retrieval and cleanup failure coverage.
- `git diff --check`: clean. Existing SDK experimental and pytest/deprecation warnings remain. No web code changed by this stage; no browser or live provider validation was performed.
