# Scalability and stress test plan

Written 4 Dec 2026 against `origin/main` at `6367d4e`. Nothing in this plan has been run. **Every target below is a proposal, not a measurement.** The only measured numbers in the repo that bear on scale are in `docs/runbook.md` (voice spike, laptop to Mumbai, not Cloud Run). Where I say "I recall" the figure comes from memory of Google's documentation and must be checked before it goes in a slide.

## 1. What a judge asks, and the honest answer today

The design doc says "run about 20 concurrent fake-audio sessions on staging under a cost cap and report sessions per instance, p95 decision time and cost per request" (`architecture.md` section 12). That has not been done. Today the honest answer is: the design is stateless per instance, locks are row level, and one Postgres is the only shared state; capacity is unmeasured, and the likely first limits are database connections and the event stream, not CPU.

## 2. Likely bottlenecks, from the code

| # | Bottleneck | Evidence | Why it matters | Confidence |
|---|---|---|---|---|
| B1 | **Postgres connections.** Each Core instance builds an engine with `pool_size=5, max_overflow=5` (10 connections) plus one `LISTEN` connection. The worker adds its own pool. Cloud SQL is `db-f1-micro`, zonal. | `services/core/db/engine.py`, `infra/gcp/setup-cloudsql.sh` | Core can scale to 5 instances and the worker to 2: up to about 5 x 11 + 2 x 10 = 75 connections against a shared-core tier. I recall a very small `max_connections` for `db-f1-micro` (roughly 25 to 50). Check `SHOW max_connections;` on staging. Exhaustion shows as 500s and stuck voice tools, not slow pages. | High that the sum exceeds a micro tier; exact limit unmeasured |
| B2 | **Per event database checks in the event stream.** For every event and every connected browser, `visible()` runs `can_receive` in a thread: a new connection checkout, `get_user`, and for technicians `get_work_order`. It is deliberately uncached ("never a cached subscription-time job list"). | `services/core/app/routes/events.py`, `workflows/event_access.py` | Cost is subscribers x events. A hero flow emits tens of events. 100 open screens and 10 flows in a minute is thousands of checks through a 10 connection pool, and these compete with the voice tools. | High |
| B3 | **Thread pool.** Sync SQLAlchemy runs behind `asyncio.to_thread` on the same event loop that relays audio. The default executor is small (about cpu + 4 threads). | `events.py`, `voice/socket.py` (`_save`, `run()` helpers) | A slow query stalls audio relay latency for every session on that instance. On a 1 vCPU container the default is small. Cloud Run may report host cores, so the real value must be read in the container. | Medium |
| B4 | **One vCPU, 512 MiB, default concurrency.** `deploy.sh` sets `--cpu 1 --memory 512Mi --max-instances 5 --session-affinity --timeout 3600` and no `--concurrency`, so Cloud Run's default per instance applies. | `infra/gcp/deploy.sh` line 95 | A voice session is a websocket, an ADK Live websocket, four async tasks and PCM both ways (16 kHz in, 24 kHz out, 16 bit: about 32 KB/s in and 48 KB/s out per session). CPU per session is **unmeasured**. Memory per ADK session is unmeasured. | Unknown |
| B5 | **Session affinity is best effort.** A reconnect can land on another instance. | `architecture.md` 7 | Safe by design (state is in Postgres) but a rolling deploy or scale-in disconnects every voice session on that instance at once. Expect a reconnect storm. | High, behaviour known |
| B6 | **Hot rows.** Commit locks the work order, the draft and the inventory rows of its lines. Claim updates one work order row. The depot sensor row (`PT-01`) is shared by all technicians. | `architecture.md` 18.3, `dispatch.py` | These are the places a lock queue forms. Lock order is fixed, so deadlocks should not occur; queueing time is unmeasured. | Medium |
| B7 | **Outbox delivery holds a row lock across ERP calls.** `deliver()` keeps `FOR UPDATE` on the outbox row while it reserves, quotes and creates the visit. The worker is capped at 2 instances. Cloud Tasks retries a non-2xx. | `services/worker/outbox/dispatcher.py` | Throughput per work order is bounded by ERP latency times calls (one reservation per line, one quotation, one visit). Different work orders run in parallel up to the worker's capacity. | High |
| B8 | **Agent Engine Sessions quota.** 500 session writes and 1,000 event appends per minute per region. | `architecture.md` 8, 12 | 20 concurrent sessions are far below it. At several hundred concurrent sessions the append quota is the first hard wall. The wrapper is fail open, so the effect is lost log events, not failed turns. | Medium |
| B9 | **NOTIFY.** One global channel; every instance receives every event; Postgres serialises the commit step of transactions that call NOTIFY. | `db/repo/bus.py` | Fine at this scale. A scale-out answer would be a channel per work order or an external broker. Roadmap. | Medium |
| B10 | **Gemini Live concurrency and quota.** Documented at 1,000 concurrent sessions per project for Vertex pay-as-you-go; the newest Live model is not confirmed (`architecture.md` 12). | docs | We never reach it. The practical limit is money, not the quota. | Medium |
| B11 | **Cost meter is not wired.** `usage_meter` has no writer; the reducer sums tokens in memory. No daily cap is enforced. | grep of `services/` | Without it a runaway rehearsal spends the budget silently. Fix before any load test that touches Gemini (this plan does not). | High |

## 3. Principles for a cheap test

1. **No Gemini, no ERPNext in any load test.** Voice sessions use a fake Live adapter. The ERP is `ERP_MODE=fake` with injected latency. Reason: one real full session costs about $0.08 to $0.10 (`spec-v4.2.md` 14, an estimate), so 1,000 of them would cost the whole budget.
2. **Test the cheapest layer that holds the risk.** Locks and transactions are tested in-process against a throwaway Postgres (free). HTTP is tested against local Core first and staging second.
3. **Two environments, one rule.** Local for shape and correctness, staging for Cloud Run and Cloud SQL limits. Never prod.
4. **Cost ceiling by construction.** Staging core is already capped at `--max-instances 5`, worker at 2. Set a billing budget alert at $25 and check the billing report after the first staging run. Stop a run if Cloud Run spend for the day passes a few dollars. I have no measured cost for a run, so verify after the first.
5. **Synthetic data only**, already the project rule.

## 4. The seam that is missing

`build_adapter` in `services/core/voice/socket.py` always builds the real ADK adapter. The fake Live source (`tests/voice/fake_live.py`) lives under `tests/` and is not in the container image. So a deployed Core cannot run a voice session without calling Gemini.

**Small add (Voice owner, no frozen file):** an environment switch, off by default and refused when `DEMO_LOGIN_ENABLED` is false and the environment is prod, that returns a scripted fake adapter from a non-test module. Without it, voice websocket load can be tested only against a locally run Core in a test harness, not on Cloud Run. Everything else in this plan works without it.

## 5. Test plan

Targets are starting points to argue about with the owner. Tighten after the first run.

### T1. Commit and claim contention (in process, free)

- **What:** the save path under concurrency, on real Postgres. Extend the pattern of `eval/ablation.py` and `tests/integrity/` (they call workflows directly with fixtures from `tests/integrity/helpers.py`).
- **Cases:**
  - 50 technicians each commit a different work order against different van stock (parallel, no contention): baseline commit time.
  - 50 technicians commit against the same depot part with stock 10: exactly 10 succeed, 40 get `STOCK_CONFLICT`, `reserved <= on_hand`, no deadlock (T09 at scale).
  - 20 claims of one pool job: exactly one winner, 19 `ALREADY_CLAIMED`.
  - Same operation retried 20 times concurrently: one receipt, 19 replays, one outbox row.
  - Correction racing commit, 50 pairs, both lock orders (T24 at scale).
- **Tool:** a Python script with `ThreadPoolExecutor` or `asyncio.to_thread`, using the repo's own engine and fixtures. **Pass:** the invariants hold in every run (zero oversold units, zero duplicate outbox rows, zero deadlock errors). **Record:** commit time p50 and p95 per case, lock wait, retries counted by the deadlock retry loop.
- **Starting target:** p95 commit under 300 ms with 50 concurrent, uncontended, on a laptop Postgres. (The spec's own target for backend decision is p95 under 300 ms, `spec-v4.2.md` 13.3.) Labelled as laptop numbers, not Cloud SQL.

### T2. REST load (local first, then staging)

- **What:** the read and approval paths: `GET /v1/jobs`, `GET /v1/jobs/{wo}`, `GET /v1/approvals`, `POST /v1/drafts/{id}/approve`, `POST /v1/drafts/{id}/confirm`, `POST /v1/jobs/{wo}/claim`, `POST /v1/auth/refresh`.
- **Setup:** seed drafts with workflows directly (drafts change only through tools, not REST); mint demo tokens through `/v1/auth/demo` (staging only, demo login is on there). Never create real accounts.
- **Tool:** k6 (JavaScript scenarios, thresholds, cheap to run from a laptop) or Locust. One of them is enough.
- **Shape:** ramp 0 to 50 virtual users over 2 minutes, hold 5 minutes, ramp down. Mix: 60% reads, 20% approve or confirm on pre-seeded drafts, 10% claim, 10% refresh.
- **Starting targets:** p95 read under 300 ms, p95 write under 500 ms, error rate under 1%, no `5xx` from pool exhaustion. All unmeasured.
- **Record:** requests per second, latency percentiles per route, Core instance count reached, Cloud SQL connections in use (Cloud SQL metrics), CPU and memory per instance (Cloud Run metrics).

### T3. SSE fan-out (the most likely first failure)

- **What:** B2. Hold N event streams open and measure how long events take to arrive while a script emits events.
- **Tool:** a small asyncio Python script with `httpx` streaming (k6's core does not stream SSE; its extension is another thing to install). Each client sends `Authorization` and reads `GET /v1/events`.
- **Cases:** 25, 100, 250 subscribers (mix of technician and manager tokens, technicians are costlier because of the work order lookup). A driver commits or patches drafts at 5 events per second for 2 minutes.
- **Record:** delivery delay p50 and p95 (event `ts` against receive time), `resync` events (queue overflow at 256), connection pool wait, voice-tool latency during the run (to see if B2 starves B3).
- **Starting targets:** 100 subscribers at 5 events per second with p95 delay under 1 s and no `resync`. **Expect to fail first.** The cheap fix is in `flows-and-pain-points.md` (cache the role and assignment lookup for a few seconds, or invalidate on role and assignment events).

### T4. Voice websocket sessions (needs the seam in section 4, or run locally)

- **What:** B3, B4, B8. N websocket sessions, each streaming 20 ms PCM frames (640 bytes) from a prerecorded clip, with a fake Live adapter that answers with scripted events and tool calls.
- **Tool:** the same asyncio Python harness using `websockets`. The repo already has a recorded clip method and a fake voice server on the web side (`apps/web/dev/fake-voice-server.ts`), useful for the browser shape but not for load.
- **Cases:** 10, 20, 40 concurrent sessions, 3 minutes each, with one commit per session. Step the count until a latency threshold is crossed.
- **Record:** sessions per instance at p95 tool round trip under 500 ms, CPU and memory per instance at that point, reconnect time after a forced instance restart (B5), count of lost session-store appends.
- **Starting target:** 20 concurrent sessions on 2 instances with no dropped session. The design doc names this exact number as the judge-facing figure.

### T5. Outbox delivery

- **What:** B7. Commit M operations, let the worker drain them with the fake ERP adapter set to a fixed latency.
- **Cases:** 200 operations over 50 work orders; fake ERP latency 100 ms, 500 ms, 2 s; fault injection: 10% `ErpUnavailable`, 1% `ErpRejected` (watch the FAILED row block its work order and nothing else).
- **Tool:** a Python driver calling the commit workflow plus the worker's `/tasks/reconcile` or the Cloud Tasks queue on staging.
- **Record:** drain rate (operations per minute), time from commit to SYNCED p50 and p95 (the spec scorecard metric "sync lag"), retries per row, duplicate records (must be zero).
- **Pass:** zero duplicate ERP records under repeated delivery; per-work-order order kept.

### T6. Failure drills (not load, but they belong in the same run)

Stop the worker mid-run (backlog grows, then drains in order). Restart Core during T4 (sessions reconnect, no stuck confirmation window). Kill the Cloud SQL connection once (pool pre-ping recovers). Record what the screens show.

## 6. Cost and safety of the test runs

| Item | Risk | Control |
|---|---|---|
| Gemini | Highest cost per second | Not called at all. Fake adapter or the in-process tests. |
| ERPNext | Rate limits on the trial site | Fake adapter only; real ERPNext gets one separate acceptance run, not a load test. |
| Cloud Run | Instances multiply | `--max-instances 5` and 2 already set; no change to those during tests. |
| Cloud SQL | Micro tier saturates | That is what the test is for; do not upgrade the tier before reading the numbers. A tier change is a cost decision for the owner. |
| Cloud Tasks | Retry storms | Queue rate limits left at defaults; watch the queue depth. |
| Logs | Verbose logs cost | Keep the test at info level; do not log tokens. |
| Real people | Demo tokens in a load script | Staging only, demo users only, never prod credentials in a script. |

I cannot give a dollar figure for a run because none has been measured. Check Cloud Billing after the first run and write the figure in the runbook.

## 7. What to record in `docs/runbook.md`

A new section "Stress tests (date)" with, for each test T1 to T6: date, commit SHA, environment (local or staging build id), tool and version, the exact command, the load shape, the result table (percentiles, error rate, resource use), pass or fail against the target, and the bottleneck found. Use the same discipline as the voice spike: state laptop versus Cloud Run, and never write a target as a result. Add the first-run cost from the billing report. Keep failures in; a failure with a fix is a better judge slide than a clean number.

Proposed result table, one per test:

| Run | Load | p50 | p95 | Errors | Instances | DB connections | Bottleneck |
|---|---|---|---|---|---|---|---|
| (fill from the run) | | | | | | | |

## 8. Cheap fixes to apply once the numbers say so (not before)

| Finding | Fix | Owner |
|---|---|---|
| B2 starves the pool | Cache `can_receive` role and assignment lookups for 2 to 5 seconds, and invalidate on `work_order.assigned` and user changes | Core |
| B1 connections | Use `max_overflow=0` and a lower pool per instance, or put PgBouncer or Cloud SQL's managed pooling in front. Change the Cloud SQL tier only with the owner. | Core, Worker |
| B3 audio latency under load | Dedicated executor for database calls with a bounded size; keep the audio path off it | Voice |
| B4 CPU | Set `--concurrency` explicitly per measured sessions per instance; raise `--cpu` to 2 only if the numbers need it | Worker (infra) |
| B5 reconnect storm | Jittered reconnect delay in the browser, if not already there (check `apps/web/src/core/` reconnect code) | Web |
| B7 FAILED row blocks | A "retry FAILED" operator action | Worker |
| B11 no cap | Write `usage_meter` and refuse new sessions over a daily limit | Voice, Core |
