> Updated implementation status: [completion checkpoint](session-resumption-completion.md). The foundation-stage limitations below describe the earlier checkpoint, not the latest local branch.

# Persistent job conversations: first implementation stage

6 Dec 2026. Branch `codex/session-state-analysis`, initially reconciled with origin/main `1d65532`, then with `8b20ca5` after the technician-screen changes landed. Registry/readiness code commit: `9865b97`.

## Delivered foundation

`FIELDSURE_ADK_DATABASE_URL` selects ADK DatabaseSessionService on a dedicated Postgres database. Use `postgresql+psycopg`; SQLAlchemy asyncio support is an explicit dependency. `DATABASE_URL` must also be supplied so the factory can reject equal database names. Both URLs may share a Postgres server, but not a database. Supplying the managed engine ID at the same time is an error; invalid configuration never silently falls back to memory. No credentials are included in application validation errors. With neither backend configured, disposable memory remains the default.

Create the dedicated database administratively before opting in. For host development, an example URL is `postgresql+psycopg://fieldsure:fieldsure@localhost:5432/fieldsure_adk`; inside compose use `db` as host. The ADK SDK creates/manages its own session tables in that database. FieldSure Alembic must not migrate them. No automatic database creation, cloud resource, environment activation or staging change is included.

Session close now drains available history through flush_session and disposes a database session service's pool. Cleanup is idempotent and has a five-second bound after the current runner cancellation. Cleanup failure is logged; it cannot undo a saved business transaction. This is bounded best effort, not guaranteed crash-safe delivery of buffered remote history. A deferred create with no events still has the existing wrapper lifecycle limitations; no claim of complete managed shutdown recovery is made.

Real-Postgres acceptance retrieves state_delta and conversation events using a newly constructed service after closing the first. Negative checks cover different user/app/session and misconfigured or conflicting backends. This proves the storage contract, not runtime job-session reuse: the application still creates a new ADK record on each voice opening, and does not yet seed the draft projection.

## Registry and readiness stage, approved and implemented on this branch

Owner approved CR32 on 6 Dec 2026. Migration 0009 adds a stable conversation UUID unique to `(namespace, work_order_id, actor_id)` and a separate connection row keyed by the existing safety-session ID. Namespace hashes backend identity without database credentials. Bind checks active safety session, account role/status and job assignment, serialises allocation using the existing user advisory lock and rejects rebinding a session to another job. Release compares owner_session_id; old cleanup cannot clear a replacement. A released binding cannot be resurrected. The existing unique active live_sessions row remains authority across jobs and instances.

These rows record application ownership, not exclusive ownership of remote ADK history. A crashed old runner may still exist. Consequently this stage does not attach two runners to a shared ADK session or expose provider handles. Runtime still uses fresh ADK IDs and current summaries. The remaining writer handoff and replay work is required before replacing that behavior.

The browser now waits for the explicit ready message before dispatching open, sending audio or starting push-to-talk. Production readiness waits up to 20 seconds for provider-origin events, then rechecks current safety-session/account/assignment. The browser startup limit is 30 seconds. Repeated briefly-ready failures consume the retry budget; only five continuously-ready seconds reset it. A 1008 refusal stops automatic retries; provider readiness failures close 1013. Stop and job switch clear readiness/stability timers. The fake development server supports the same ready protocol. Deploy matching server/client versions together.

The server listens for browser disconnect while waiting for provider readiness, cancels initialization on disconnect, and discards pre-ready speech/control input except queued mode selection. There is no replay of buffered startup microphone audio. Registry release on in-process renewal records the old binding as released before binding the fresh safety session to the same conversation identity.

This stage does not change the existing reducer's internal renewal/audio policy, implement a provider lease, or resolve every prior tool/runtime race. Remote handoff and immutable tool-call provenance are explicitly required before cross-invocation history/handle reuse. The registry is an identity and tracking foundation, not proof of exactly-once remote execution.

## Remaining registry contract

The following extensions remain subject to handoff/lock/concurrency tests; they are not present in migration 0009:

- Conversation: server-generated ID, environment, job ID, actor ID, generation, backend kind and backend resource ID, lifecycle status, created/updated timestamps. Unique `(environment, job_id, actor_id, generation)` and at most one non-archived generation per that job/actor/environment. Assignment changes require a new owner's partition.
- Ownership: references conversation and existing live_sessions row; immutable owner UUID/generation plus database-time lease expiry. Unique active ownership per actor preserves existing cross-job policy. Conditional heartbeat/release must match owner and safety session. Do not allow old cleanup to clear a new owner.
- Provider checkpoint: owner/provider attempt, encrypted or access-restricted handle, eligible flag, update sequence, model/config fingerprint and checkpoint metadata. Old owner updates fail compare-and-swap. Never put raw handle values into UI, logs or telemetry.
- Business context revision: monotonically advances for context-changing job/draft/approval transitions in the same transaction. Do not reuse draft version as an approval revision. Review existing event sequence before adding another counter.

The normal ownership handoff fences the old safety session, stops/drains its runner, then attaches the replacement. Keep transaction locks short and never hold them during ADK/provider calls. Uncertain remote termination forbids reusing that handle; unproven history-writer exclusion requires deferred takeover or an explicitly linked new ADK generation. These exceptional paths must be visible and recover the same saved job draft.

Do not introduce registry lock order implicitly. Review every acquisition path against existing live-session, work-order, draft, policy, inventory and confirmation ordering before coding the migration/repository. A lease is not a replacement for workflow fencing.

## Next implementation gate

Registry allocation and readiness are implemented. Next implement immutable invocation binding and verified remote writer handoff. Wire ADK get/create to the registry only after remote ownership is established; never catch arbitrary create errors and assume an existing authorised session. Keep current fresh-summary behavior as fallback until bounded history selection, provider handles and confirmation provenance pass the readiness review gates. Owner approval to CR32 already covers that work; no repeated frozen-interface permission request is needed for its stated scope.

No live Gemini sessions are needed for this foundation. Provider continuity and token savings remain untested and require a separately approved live run.

## Validation, 6 Dec 2026

- `make lint`: Ruff and mypy pass (142 source files).
- `make test`: 1,537 pass, 368 deselected.
- Real local Postgres, `python -m pytest -m integrity -q`: 368 pass, 1,537 deselected.
- Focused storage/adapter suite: 51 pass, including new service-instance retrieval and cleanup failure coverage.
- `git diff --check`: clean. Existing SDK experimental and pytest/deprecation warnings remain. No web code changed by this stage; no browser or live provider validation was performed.

## Registry/readiness validation, 6 Dec 2026

- Ruff and mypy pass (144 source files).
- Full suites before the final disconnect/renewal refinements: 1,542 tests without a database and 374 real-Postgres tests passed. Subsequent focused checks cover the final refinements; results recorded with the commit.
- Web: 702 tests, lint and production build pass after adding ready/retry handling. An earlier full run hit an unrelated asynchronous manager phone badge assertion; the unchanged test passed in the rerun. One additional startup-timeout regression test was then added.
- Actual provider readiness/control-event behavior is tested with real ADK Event objects and fake runners, not live Gemini. No provider connection, staging migration, deployment or paid session used. Real-browser/microphone testing and cross-invocation handle recovery remain pending.
- Final refinements: 50 socket/resume/registry/M2-port tests passed on real Postgres; 53 browser voice/retry tests and TypeScript passed; the final registry-refusal addition and API parity passed in a 25-test socket/API run. Ruff/mypy and web lint are clean. These focused reruns cover the changes made after the full suites.
- After reconciling main `8b20ca5`, repeated full checks passed: 1,544 tests without a database, 375 real-Postgres tests, 726 web tests, Ruff/mypy, web lint/typecheck and production build. Existing warnings remain, including the web bundle size advisory. No live acceptance is implied by these offline checks.
