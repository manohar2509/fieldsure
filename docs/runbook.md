# Runbook (filled in during M1 to M5)
Deploy: `make deploy-staging`, run smoke, then `make promote`. Roll back: redeploy an earlier image tag (`deploy.sh` deletes old revisions). Reset demo: `make reset-demo`. Rotate keys: Secret Manager, then redeploy.

## Gemini access check (2 Dec 2026)
Project `vaani-field-copilot-2026`, Application Default Credentials, no API key.

| Model | asia-south1 | us-central1 | global |
|---|---|---|---|
| `gemini-3.8-live` (primary voice) | works | works | not tested |
| `gemini-live-2.5-flash-native-audio` (fallback voice) | fails | works | not tested |
| `gemini-3.8-flash` (English reports) | not available | not found | works |
| `gemini-3.5-flash` | works | listed | not tested |

What this means:
- Core runs in asia-south1 and uses `gemini-3.8-live` there.
- The fallback Live model only works from us-central1. Use it cross-region as an emergency path, and expect higher latency.
- Call `gemini-3.8-flash` through the `global` location (`GEMINI_TEXT_LOCATION=global`). `gemini-3.5-flash` is the regional alternative.
- Still to check: Live tool calling and server event injection (Gate 0).

## GCP resources created
- Billing budget `fieldsure-100usd`: INR 8,800 (about $100), alerts at 25%, 50%, 75% and 100%. Alerts only notify.
- Service accounts: `fieldsure-core`, `fieldsure-worker`, `fieldsure-tasks-invoker`. The invoker gets `run.invoker` on the worker service once it exists.
- Artifact Registry `fieldsure-images` and Cloud Tasks queue `fieldsure-outbox`, both in asia-south1.
- Not created yet: Cloud SQL, Cloud Run services, secrets.

## Voice spike (3 Dec 2026)

Setup: Python 3.12.15 (installed with Homebrew, the laptop only had 3.13), `google-adk` 2.15.1, `google-genai` 2.34.0, Vertex AI through Application Default Credentials, project `vaani-field-copilot-2026`, `asia-south1`, model `gemini-3.8-live`. No API keys. Test audio from macOS `say` (Lekha, Geeta, Aman), converted to 16 kHz mono PCM, sent in 100 ms chunks in real time with 2 s of silence at the end. Laptop in Hyderabad, so these are laptop-to-Mumbai numbers, not Cloud Run numbers. Every run opened a new Live session. The probe scripts are not in the repo; the code that came out of them is in `services/core/voice`.

**Result in one line:** everything on the list works on 3.12 with one exception that changes a design rule: ADK handles the provider's `go_away` itself, so our code never sees it (item d).

### Re-run on 3.12

| Check | Result |
|---|---|
| Connect and first reply | A new session answered a "say ready" prompt in 2.2 to 3.2 s (9 runs, typically 2.9 s). This includes the websocket handshake. |
| Hindi, Telugu, English in | All three transcribed. Hindi: "मुझे VRF 05 पर 3 किलो R410A गैस और एक प्रेशर सेंसर बदलना है।" Telugu: "ఈ యూనిట్ కి రెండున్నర కిలోల గ్యాస్ కావాలి." English: "...add 2 kilos of R410A gas." |
| Number words | Digits are common ("3 किलो", "2 kilos") but not guaranteed: Telugu came back as the word "రెండున్నర" in this run and as "2 1/2" in an earlier one. Telugu also gives inflected units ("కిలోల"). The normaliser handles both; these transcripts are test cases. |
| Tool call from speech | `resolve_part` then `apply_draft_patch` ran in the loop. The reply spoke only what the tool returned (sensor covered, gas excluded). |
| Stale call | `before_tool_callback` returned `STALE_VERSION` instead of running the tool. The model retried with `current_version` 9 within 0.5 s and the second call ran. |
| Server text turn | "[system] approval granted for draft v7" sent while the model was idle: it called `get_status`, then spoke. First audio 0.82 s after the text was sent. |
| Server text turn while the model is speaking | Sent about 1 s into a reply: the provider sent `interrupted` and the reply was cut. So inject only when the model's turn is complete (the reducer does this). |
| Barge-in | See (c). |
| Push to talk | With `AutomaticActivityDetection(disabled=True)` and `send_activity_start` / `send_activity_end` it worked. The tool call came 0.37 s after `activity_end`, against about 1.3 s after the end of speech in always-listening mode. |
| Time from end of speech to reply (always listening) | Voice detection ends the utterance about 1.0 to 1.2 s after the last speech sample. First audio of the reply came 1.7 to 2.2 s after the end of speech, with one tool call in between. |

### (a) Forced disconnect, then a fresh `run_live` with a server summary

Cancelled the reader mid-session (drops the websocket without a clean close), then opened a new `run_live` on a new ADK session with "[system] Reconnected. Work order WO-1, draft v8 holds R410A 3000 g..." as the first turn.
- The model said it was back and that the draft had R410A. First audio 2.97 s after the new `run_live` started (this included one stale `get_status` retry, because the prompt still said v7). The whole turn took 6.2 s.
- It did not know a code word told to the old session ("I do not know"). That is what we want: history is not replayed, Postgres is the authority.
- Resuming with the saved resumption handle also works: a new `run_live` with `SessionResumptionConfig(handle=...)` answered "MANGO". The handle must be the last one received, taken at least a second after the last turn. We do not rely on this. It is a possible shortcut later.
- Pass.

### (b) Switching between always-listening and push to talk

The mode is fixed when the Live session opens.
- A push-to-talk session ignores continuous audio that has no activity signals: no reply within 15 s.
- An always-listening session ignores manual activity signals: it answered when its own voice detection ended the utterance (6.85 s), before our `activity_end` was sent.
- So a mode switch needs a new Live session (a new epoch). The reducer treats `ModeSwitchRequested` like a renewal: it waits for a safe moment and opens the new session in the new mode. Pass (the assumption was right).

### (c) `voice_activity` against `interrupted`

Started a correction 1.5 s into a long spoken reply (2 runs).
- `voice_activity` ACTIVITY_START and `interrupted` arrived in the same instant: 0.37 s and 0.42 s after the first speech sample was sent. `voice_activity` carries `audio_offset` (0.36 s in both runs).
- `voice_activity` also arrives when the model is silent, for example for the confirmation utterance. `interrupted` does not. So `voice_activity` (with `explicit_vad_signal=True` in `RunConfig`) is the earliest boundary in every state and `interrupted` is the backup. The reducer advances the turn generation once per burst, on whichever comes first.
- In push to talk the provider also echoes a `voice_activity` start (offset 0) about 0.04 s after our own `activity_start`. The reducer ignores `voice_activity` in push to talk and uses the button press instead.
- ACTIVITY_END arrives at the same moment as the final input transcript, and the transcript comes first or at the same time. Only finished transcripts were seen (no partials). Pass.

### (d) `go_away`, resumption and the 10 minute cap

Held one `run_live` open for 849 s, asking for a code word every 2 minutes.
- The provider sent `go_away` with `time_left` 30 s after 542.6 s (9 min 2.6 s).
- ADK reconnected 54 ms later with the resumption handle (`Attempting to reconnect (Attempt 1)` in its log). Nothing reached our event loop: no `go_away` event, no gap, no error. The code word was still remembered in the three questions after the reconnect.
- ADK stops at `go_away` inside its own loop and does not yield the event, so our code cannot see it, and cannot delay the reconnect to a safe moment. The only fingerprint is that `last_consumed_client_message_index` in the resumption updates changes from null to a number after a reconnect.
- `live_session_resumption_update` arrives after every turn, with `resumable` true and a new handle.
- What the reducer does instead: it keeps a timer. After 8 minutes it asks for a renewal at the next safe moment (never during read-back, waiting for a confirmation, a commit, or while someone is speaking). At 8 min 45 s it closes an open window, shows the tap button and renews. The reducer also handles a `GoAway` event, in case a future ADK version or the google-genai fallback yields one.
- What can still go wrong: if a confirmation window is open when the provider's own `go_away` arrives (about 9 min), ADK reconnects at once and the read-back audio in flight is lost. The window then never arms (the playback or the critical fields do not match), so it fails closed to a retry or the tap. No wrong commit is possible. A 30 s window opened after 8 min 30 s can hit this.
- This is a gap against `docs/architecture.md` section 4 ("renew only at safe moments"). It is closed for the common case by the timer and fails closed otherwise. The fallback if the owner wants it fully closed: drive `google-genai` directly behind the same `LiveModelAdapter`, which yields `go_away`. That means writing our own tool loop and reconnect code, about a day. I did not do it.
- **Decision (owner, 3 Dec 2026): keep ADK with the timer.** No google-genai fallback for now.

### (e) `usage_metadata` for the cost meter

Each response carries its own usage (not a running total). Fields seen: `prompt_token_count`, `prompt_tokens_details` (by `AUDIO` and `TEXT`), `candidates_token_count`, `candidates_tokens_details` (`AUDIO` and `TEXT`), `thoughts_token_count`, `total_token_count`. No cached-token fields appeared.
- The whole context is billed again on every response: in the 14 minute run the prompt grew from 220 to 539 tokens (audio part 0 to 207) while each reply stayed near 28 tokens. So a session's cost is the sum over responses, not the last value.
- About 25 audio tokens per second of input.
- `thoughts_token_count` is billed output and is separate from `candidates_token_count`.
- The reducer sums these by kind in `state.tokens`. Prices for `gemini-3.8-live` are not in this repo, so the cost meter should multiply the counts by rates from configuration, not from code.

### Other findings

- ADK needs the session to exist before `run_live` connects (it reads it first), so creating the session cannot run at the same time as the websocket handshake. Instead `create_session` returns at once and the remote Agent Engine session is created in the background (`DeferredCreateSessionService`). Measured today: wrapped `create_session` 0.0 s, raw 0.37 s (it took about 1.6 s in the earlier probe).
- `VertexAiSessionService` needs the `gcp` extra, so `pyproject.toml` pins `google-adk[gcp]==2.15.1`. Without it the import fails with a message about `google-cloud-agentplatform`.
- Agent Engine check with the real instance (`6461513177090752512`, test sessions deleted afterwards): a full voice run stored 17 events, the same count as in memory; a server text event with its own `invocation_id` was stored; `flush_session` took 1.8 s; no write failed. Custom session ids are accepted.
- `BufferedSessionService` is marked experimental in ADK 2.15.1 and prints a feature warning. It raises on the next append after a failed write, so the fail-open wrapper is needed (tested with a fake store that fails).
- `turn_complete` comes right after a tool call, before the model speaks, and `interaction_status` stayed empty on this model. Sometimes the model did not speak after a tool call at all. The reducer therefore treats a turn that ended on a tool result as "probably more to come" and waits 3 s before it calls the model idle.
- The tool schema with a pydantic argument (`list[LineIn]`, which produces `$defs`) was accepted by the Live API.
- Behaviour varies between runs: the same request once produced a patch and once a question about the stock source.

## Voice build notes for the other agents

- `services/core/voice/gateway.py` is the executor. It needs an app layer to supply `Ports` (browser socket, `domain.sessions` calls, the commit) and the WebSocket route. That is not built here. The `Ports` docstrings say what each call must do.
- Core must emit `confirmation.window` with `data.state="opened"` and `data.nonce`, `data.critical` (the strings the spoken read-back must contain, for example `["r410a", "3 kg|3000 g", "pressure transducer"]`; `|` means any of) when `prepare_confirmation` creates the window. The reducer arms the window only if the spoken read-back contains every one of them.
- `commit.done` should carry `receipt_id`, `outcome` and `sync` in `data`; `approval.decided` carries `decision` ("approved" or "rejected") and `reason`; `commit.rejected` carries `code`. These feed the `[system]` texts.
- A new session (renewal, mode switch, reconnect) must call `domain.sessions.open_session`, which closes the old windows, and build the first-turn summary from Postgres. The reducer never invents state.
- The voice layer never sees a commit tool. `SubmitConfirmation` is an action for the app layer, which writes the confirmation and runs the commit under the lock order in CLAUDE.md.

## Local database (Docker) and Cloud SQL later

Locally the database is a Postgres 16 container from `docker-compose.yml`, with its data in the
`pgdata` volume. The code only ever reads `DATABASE_URL`, so moving to Cloud SQL changes that one
value and nothing else.

| Command | What it does |
|---|---|
| `make db-up` | Start the Postgres container and wait until it is healthy |
| `make migrate` | Apply the Alembic migrations to it |
| `make reset-demo` | Migrate, then reload the demo data (empties the demo tables) |
| `make test-integrity` | Run the real-Postgres tests. Each test module gets its own throwaway database on this container, so the dev data is not touched |
| `make dev` | Start the whole stack. The core container runs the migrations on start |
| `make db-down` / `make db-reset` | Stop it / stop it and delete the data volume |

Set `FIELDSURE_DB_PORT` if another Postgres already uses port 5432.

Cloud SQL (not created yet; about $8 to $10 a month while it runs, so ask first):
- Instance `fieldsure-db`, databases `fieldsure_staging` and `fieldsure_prod`.
- On Cloud Run, attach the instance and use the socket URL, for example
  `postgresql+psycopg://USER:PASSWORD@/fieldsure_prod?host=/cloudsql/vaani-field-copilot-2026:asia-south1:fieldsure-db`.
  The password comes from Secret Manager as an environment variable.
- Run the migrations as a one-off job or through the Cloud SQL Auth Proxy with
  `make migrate DB_URL=...`. Do not rely on the app container for production migrations.


## Worker and platform (M1)

### ERP adapters (`services/worker/erp`)
- `ERP_MODE=fake` (default) uses `FakeErpAdapter`: stock equals the demo seed (van V-17 has RF-410A
  5000 g, the depot has PT-01 1), and a repeated write with the same event id returns the same record.
- `ERP_MODE=erpnext` uses `ErpNextAdapter` and needs `ERP_BASE_URL`, `ERP_API_KEY` and
  `ERP_API_SECRET`. M1 builds `get_stock` only (Frappe `Bin`, actual and reserved quantity). Writes
  raise `NotImplementedError` until M2.
- An ERPNext item code is our part id and an ERPNext warehouse name is our warehouse id. Quantities
  must be whole base units; a fraction is refused, not rounded.
- Reads time out after 3 s to connect and 5 s to read, and are tried 3 times on a timeout, a 429 or
  a 5xx. Any other 4xx, or a reply that is not the expected JSON, is `ErpRejected` at once.

### Stock mirror (`services/worker/stock/mirror.py`)
`stock_for_job(conn, erp, work_order_id)` reads the stock of the parts fitted to the job's equipment
and replaces their `stock_mirror` rows. If the ERP is unreachable, rows under 60 seconds old are
used and `from_mirror` is true, but only when every part has one; otherwise `ErpUnavailable`
("ask the technician to wait"). A refused request (`ErpRejected`) never falls back to the mirror.
Nothing calls it yet: see change request 8 in `docs/change-requests.md`.

### Worker app
Run it with `uvicorn services.worker.main:app` or `docker compose up worker`. `/healthz` is open.
`/tasks/*` need a Google ID token from `fieldsure-tasks-invoker` and answer 501 until M2 and M4.
Set `TASKS_OIDC_AUDIENCE` (the worker's URL) and `TASKS_INVOKER_EMAIL`; without them the task
routes answer 503. `deploy.sh` sets both.

### Checks
`make lint`, `make test` and `make test-integrity` cover the worker. `tests/unit/test_architecture.py`
holds the worker layer rules, and `test_no_bare_sql.py` scans the worker too.

### Pipeline and GCP setup (`infra/gcp`)
Written and read through, never run (3 Dec 2026). `gcloud` flags were checked against `--help` only.
Run once, in this order, after the owner approves the costs:

| Step | Script | What it does | Cost |
|---|---|---|---|
| 1 | `setup-iam.sh` | Creates `fieldsure-build`, grants the roles each account needs | none |
| 2 | `setup-secrets.sh` | DB password, JWT key, database URLs, ERP key slots in Secret Manager | cents |
| 3 | `setup-cloudsql.sh` | Instance `fieldsure-db`, databases `fieldsure_staging` and `fieldsure_prod`, user | about $10 to $12 a month |
| 4 | `make deploy-staging` | `cloudbuild.yaml`: lint, tests, build, push, then `deploy.sh staging` | free tier |
| 5 | `make promote TAG=<build id>` | `promote.yaml`: `deploy.sh prod` with an image from staging | none |

`deploy.sh` runs the migrations as a Cloud Run job, deploys core (public, JWT) and worker (private),
and lets the invoker call the worker. Services and secrets are named `fieldsure-core`,
`fieldsure-worker` (prod) and the same with `-staging`. Staging runs `ERP_MODE=fake` unless
`_ERP_MODE=erpnext` and `_ERP_BASE_URL` are passed to the build. After a deploy, `deploy.sh` deletes
every revision that is not taking traffic. An old core instance can otherwise stay alive for hours
(core uses session affinity) and keep its database connections. On 6 Dec 2026 five core revisions
held 22 of the small database's connections, the worker could not connect, and a job could not
open. Roll back by redeploying an earlier image tag, which stays in Artifact Registry:

```bash
infra/gcp/deploy.sh staging <earlier image tag>
```

Each instance keeps a small database pool: `deploy.sh` sets `DB_POOL_SIZE=2` and `DB_MAX_OVERFLOW=1`
(override them in the environment for a bigger database). The code defaults, 5 and 5, are for tests
and local runs. `DB_POOL_RECYCLE` (default 300 seconds) replaces idle connections.

Not built yet: the smoke test step (M2 onward), Cloud Scheduler, monitoring and alerts.

## Web app (`apps/web`)

React, Vite and TypeScript (strict). Screens: `/tech` (jobs, live draft, microphone), `/manager`
(jobs and drafts, read only until M2) and `/ops` (event timeline, job and draft panel).

API types are generated from Core's OpenAPI and are not committed. Event names, draft phases, tool
names and error codes are typed constants in `src/core/vocab.ts`; a test reads the Python files and
fails if they differ.

| Command | What it does |
|---|---|
| `make web-install` | `npm ci` in `apps/web` |
| `make web-api` | Write `src/api/schema.gen.ts` from Core's OpenAPI (needs the Python dependencies) |
| `make web-lint` | ESLint, Prettier check and `tsc` (runs `web-api` first) |
| `make web-test` | Vitest |
| `make web-build` | Type-check and build to `apps/web/dist` (runs `web-api` first) |

Run it against the real Core (read routes and event stream) with the fake voice server:

```bash
make db-up migrate reset-demo
export DATABASE_URL=postgresql+psycopg://fieldsure:fieldsure@localhost:5432/fieldsure
export JWT_SIGNING_KEY=dev-only-change-me-dev-only-change-me   # from .env.example
uvicorn services.core.app.main:app --port 8000
cd apps/web && npm run dev:voice      # fake WS /v1/voice on port 8788
cd apps/web && npm run dev            # http://localhost:5173
```

Vite proxies `/v1/voice` to the fake voice server and the rest of `/v1` to Core (`CORE_URL`,
`VOICE_URL` override the targets). When the real socket exists, point `VOICE_URL` at Core and stop
the fake server.

Sign-in: Core has no login endpoint yet, so the header has a dev token field. The token is kept in
memory only; a reload asks again. Make one with the signing key from `.env.example`:

```bash
python -c "from services.core.app.auth import issue_token; print(issue_token('T-17', 'technician'))"
```

Use `T-17` (technician), `M-03` (manager) or `O-01` (ops). The demo login will come from Core later.

The event stream is read with `fetch` and an `Authorization` header (never `EventSource`, never a
token in a URL). On a `resync` event or a dropped connection the screens reload their state.

Microphone: the browser asks for permission on "Start talking" and needs HTTPS or `localhost`.
Capture is a 16 kHz mono AudioWorklet with echo cancellation, noise suppression and automatic gain
on. Playback is a 24 kHz worklet with a 1.5 s bound. If the technician speaks while the reply plays,
the browser empties the playback queue at once and then sends `interrupt`.

### Web UX Release 1 (4 Dec 2026)

- All technician text comes from `apps/web/src/core/copy.ts` (en, hi-en, romanised te-en). The
  language is the signed-in user's profile language. Strings for native review are in
  `docs/ux/native-review-list.md`.
- Technician device switches (sound, vibration, noisy place, bright sun) live in the menu and are
  kept in `localStorage` (`fieldsure.prefs`). Sound uses Web Audio, vibration uses
  `navigator.vibrate`, the screen stays on with the Wake Lock API. Each one does nothing if the
  browser lacks it.
- The voice socket reconnects by itself (1, 2, 4, 8, 16, 30 s) while the page is visible. It never
  retries a refused microphone, and a new try always starts a new session.
- Ops has Live and Team tabs. Reset demo data asks first.

## Voice M2 browser integration (3 Dec 2026)

`/v1/voice` now accepts the browser protocol in `apps/web/src/voice/protocol.ts`: send a first JSON `hello` with JWT, work order and mode within 10 seconds, then binary signed PCM16 mono at 16 kHz. The server sends PCM at 24 kHz, transcripts, mode, flush, tap fallback and error messages. Tokens in URLs, a repeated hello, foreign jobs and non-technician roles are rejected. Control messages are limited to 8 KiB and audio frames to one second.

The eight exposed tools cover context, resolution, patches, validation, stock source choice, approval requests, read-back preparation and operation status. The model has no commit or approval-decision tool. The server injects identity, job, draft, session and turn. `prepare_confirmation` uses the technician's stored language and the server read-back is checked for critical fields after browser playback ends. Both the unarmed 120-second and armed 30-second windows expire before delayed input is processed.

The browser transport opens a Postgres session on connect and renewal, forwards committed domain events only for the selected job, and scopes opened/armed confirmation events using their `session_id:turn` correlation id. A replaced socket cannot renew itself or arm another session's window. The gateway processes speech fence changes before allowing ADK to resume tool execution. A commit already running finishes even if the socket disconnects; its committed Core reply also reaches the reducer, so a missed notification cannot leave it waiting indefinitely.

Local verification uses the fake Live adapter, fake browser and real Postgres for the save paths. No new Gemini or ERPNext calls were made. A browser-to-real-Gemini staging rehearsal, Telugu wording review and plant-room noise measurements remain required before claiming the milestone acceptance gate passed. The known ADK provider-resumption limitation in the earlier Voice spike still applies.

Voice M2 local verification after integrating Core `4d66c68`: `make lint` passed (ruff and mypy, 89 source files); `python -m pytest -q -m 'not erp'` passed **711 tests**, including **168 real-Postgres integrity tests**. The Voice cases exercise the actual published confirmation payload through the gateway filter, fenced playback arming, a fresh spoken confirmation and duplicate retry, foreign/replaced sessions, the manager-approved 2.5 kg to 2 kg correction, and status reads before a draft exists. These are fake-model/local-database results, not a live speech or live ERP acceptance result.

## Worker M2 local delivery and ERP setup (3 Dec 2026)

The Worker starts an outbox poller when `DATABASE_URL` is set. It reads only committed outbox
snapshots for ERP writes, serialises duplicate deliveries on the row lock, and blocks a later
work-order sequence until every predecessor is `SYNCED`. Permanent adapter rejections become
`FAILED`; transient errors remain `PENDING` with attempts and last error persisted. Local retries
back off from 2 to 300 seconds. The cooldown is process-local; restarting retries safely through
the ERP lookup keys. `OUTBOX_POLLER_ENABLED=false` disables scanning for tests or task-only runs.

For Cloud Tasks delivery, set `TASKS_QUEUE_PATH` to the existing queue's full resource path,
`WORKER_URL` to its service origin, and `TASKS_INVOKER_EMAIL`. Existing OIDC settings
`TASKS_OIDC_AUDIENCE` and `TASKS_INVOKER_EMAIL` protect `/tasks/sync`. The poller enqueues pending
ids; `/tasks/sync` accepts `{"event_id":"OP-...:authorise"}`. Retryable delivery returns 503 with
`Retry-After`; configure the existing queue's retry policy for exponential backoff. With no queue
configured, the poller calls the same dispatcher directly. Scanning recovers lost commit
notifications. Cloud Run needs CPU allocated between requests for this polling mode, as planned.

Real ERP mode requires the existing `ERP_BASE_URL`, `ERP_API_KEY` and `ERP_API_SECRET` environment
variables for the ERP service account. Gemini and Google calls still use service-account ADC.
ERP items and warehouses must use FieldSure ids, with grams or whole pieces as their stock UOM.
Customers and serial numbers must be seeded under the snapshot ids. Create a **unique**
`fieldsure_event_id` custom field on Stock Reservation Entry, Quotation and Maintenance Visit;
ERP uniqueness closes an overlapping timeout/retry race as well as lookup-before-create.

ERPNext (v15 source reviewed; v16 live site behaves the same) Stock Reservation Entry requires a Sales Order and its child-row id. It cannot use a
FieldSure work order or Maintenance Visit as a voucher. Before real authorisation, create the
matching ERP Sales Order items and set `ERP_RESERVATION_BINDINGS_JSON`, for example:

```json
{"WO-4412:PT-01:DEPOT-MADHAPUR":{"voucher_no":"SO-001","voucher_detail_no":"so-item-1",
"company":"CoolServ","stock_uom":"Nos","available_qty":1,"voucher_qty":1}}
```

Add one binding for each reserved work-order/part/warehouse, including gas with the ERP's gram UOM.
Values must describe real ERP records and whole quantities. Missing, fractional or insufficient
binding metadata causes explicit `FAILED` delivery before creating that reservation. ERPNext
rechecks availability when accepting a submitted reservation. This mapping is deployment
configuration, not authority supplied by the model. Source: [ERPNext v15 mandatory reservation
fields](https://github.com/frappe/erpnext/blob/version-15/erpnext/stock/doctype/stock_reservation_entry/stock_reservation_entry.py)
and [allowed voucher type](https://github.com/frappe/erpnext/blob/version-15/erpnext/stock/doctype/stock_reservation_entry/stock_reservation_entry.json).

M2 creates separate reservation lookup keys ending `:reservation:{line_no}`, quotation and visit
keys ending `:quotation` and `:visit`. Covered-only operations skip the quotation. Procurement lines
have no reservation or purchase request; their line numbers are recorded as `unsupported_procurement`
in the outbox ERP references. Billable procurement lines remain in the quotation so its total matches the authorised estimate; no procurement fulfillment is claimed.

Validation used real local Postgres and fake ERP/HTTP transports only. Actual ERPNext record
acceptance, ERP seed bindings, queue settings and staging end-to-end delivery remain deployment
checks; no cloud resources or live ERP records were changed.

Worker validation at the M2 branch: `make lint` passed; `make test` passed 523 tests; the full
real-Postgres selection passed 158 tests. Subsequent focused ERP regression tests passed 58 tests,
including additional unknown-outcome recovery and queue-isolation cases. No live ERP calls.

### Staging outbox delivery with a Scheduler sweep (`WORKER_OUTBOX_MODE=scheduler`)

Staging only; prod refuses it. Cloud Scheduler calls the worker's `/tasks/reconcile` every minute
(OIDC as the tasks invoker). The worker keeps zero minimum instances and request CPU, so a receipt
shows `PENDING` and turns `SYNCED` within about a minute.

Cost, Tier 1 prices (asia-south1 is Tier 1), 1 vCPU and 0.5 GiB worker:
- Scheduler sweep: one job. 3 jobs per billing account are free, else $0.10 per job per 31 days.
  Source: https://cloud.google.com/scheduler/pricing
- Request-based Cloud Run: $0.000024 per vCPU-second and $0.0000025 per GiB-second while active,
  2 million requests free. 43,200 ticks a month at 2 to 5 s each is at most about $5 a month
  before the free tier (180,000 vCPU-seconds), usually near $0.
- `tasks` mode instead needs one always-on instance: instance-based CPU $0.000018 per vCPU-second
  and $0.000002 per GiB-second, about $49 a month ($1.6 a day) before the free tier.
  Source for both: https://cloud.google.com/run/pricing
Recommendation: `scheduler`.

Turn on (owner; needs the Cloud Scheduler API enabled, and `roles/cloudscheduler.admin` for the
build account if deploying through Cloud Build):

    WORKER_OUTBOX_MODE=scheduler make deploy-staging

Check: `gcloud scheduler jobs describe fieldsure-outbox-sweep-staging --location asia-south1`
shows `state: ENABLED`. After authorising a repair, the outbox row has `status=PENDING`,
`attempts=0`, then within a minute `status=SYNCED`, `attempts=1` and an ERP reference. A row stuck
`PENDING` with attempts rising is an ERP problem, not a scheduling one.

Turn off: redeploy without the variable (`make deploy-staging`); the deploy pauses the job. Or
`gcloud scheduler jobs pause fieldsure-outbox-sweep-staging --location asia-south1`.

### Explicit background delivery deployment option

The deployment scripts default `WORKER_OUTBOX_MODE=off`: request CPU only, zero minimum
instances, and the recovery poller disabled. Pending authorisations remain visible until a task
is delivered. Before the staging M2 smoke test, the owner must explicitly select `tasks`
(recommended, existing Cloud Tasks queue) or `direct` (poller delivers itself). Both background
modes set one minimum Worker instance and disable CPU throttling. **This incurs idle CPU and
memory charges while enabled.** Keep the demo window bounded within the design's $100 budget;
return the mode to `off` when background delivery is no longer needed. No deployment was run.

Cloud Build and promotion expose `_WORKER_OUTBOX_MODE` and
`_ERP_RESERVATION_BINDINGS_JSON` substitutions, defaulting to `off` and `{}`. A direct invocation
of `infra/gcp/deploy.sh` accepts the matching environment variables. Task mode supplies
`TASKS_QUEUE_PATH` (defaults to the existing `fieldsure-outbox` queue) and `WORKER_URL` automatically.
The existing IAM setup script now grants the Worker the queue enqueuer role and permission to
act as the task-invoker account, in addition to Core. The owner must apply these IAM changes
before task mode. Queue retry policy should use exponential backoff (2 to 300 seconds); the
poller re-enqueues an undelivered event after 60 seconds and ERP record keys make duplicates safe.

The Worker deployment now passes environment configuration through a temporary JSON env file,
so comma-containing reservation binding objects remain intact. No secrets are written there;
ERP credentials still use the existing Secret Manager bindings. Shell syntax checks passed;
these script changes have not been executed against Google Cloud.

### Core M2 local verification, 3 Dec 2026 (Codex)

Isolated branch `codex/m2-core`, baseline `3bdd169`. `make lint` passes (ruff and
mypy), `make test` passes 528 tests, and `make test-integrity` passes 170 tests on
local Docker PostgreSQL 16. These are local fake-driven/real-database results;
no Gemini, ERPNext or cloud calls were made.

The M2 tests exercise the real manager REST decision, server read-back card, tap
commit and receipt ERP status overlay. The save-path tests cover fresh voice
confirmation, idempotent receipt replay after the job becomes authorised,
changed rates/coverage/contracts/rules, stale sessions/turns, expired and unarmed
windows, correction racing confirmation, and two jobs racing the last stock.
Procurement commits without reserving inventory. Telugu read-back wording still
needs the owner's language review; live voice playback and ERP acceptance are
separate integration gates.

Voice audit follow-up: the real ADK adapter now waits for an acknowledgment of each translated event before resuming the ADK runner. The gateway's queue barrier alone was insufficient because ADK has its own producer task. A fake runner through `AdkLiveConnection` proves a tool callback cannot resume while the database turn update is blocked, and a separate test proves cancellation releases a producer waiting for acknowledgment. Local Voice suite: 345 passed; `make lint` passed.

Playback safety follow-up (change request 14): read-back playback now has a nonce-bound marker and matching completion/failure messages. The tool waits for marker delivery before returning read-back text. Old/unbound completion cannot arm a replacement, overflow closes the read-back without inventing speech, and repeated failure creates a fresh tap-only card. Tests cover the actual Core event-to-browser marker barrier and a successful REST tap confirm on that recovery window. Final local combined Python suite: **719 passed**; lint and mypy passed (90 source files). Root Web implements the corresponding generation and overflow handling.

The Live model factory now honors `GEMINI_LIVE_MODEL` (legacy `FIELDSURE_VOICE_MODEL` also works), explicitly configures Vertex, and uses service-account ADC. API-key environment variables are refused. Project/location and Agent Engine session storage accept `GOOGLE_CLOUD_PROJECT`/`GOOGLE_CLOUD_LOCATION` or deployment aliases `GCP_PROJECT`/`GCP_REGION`. No live Gemini call was made to validate deployment credentials.

## Final M2 local integration checkpoint, 3 Dec 2026

The combined branch is `codex/m2-integration`, based on `origin/main` at `3bdd169`.
The separate Core, Voice and Worker worktrees were merged into this branch; Web and
cross-layer verification were completed here. Main, the existing Claude worktrees,
cloud resources and live ERP records were not changed.

Final checks on Python 3.12 and local Docker PostgreSQL 16:

| Check | Result |
|---|---|
| Ruff and mypy | Passed, 97 Python source files checked by mypy |
| Complete Python selection (`pytest -m 'not erp'`) | 807 passed, including 200 real-Postgres integrity tests |
| Web lint, formatting and strict TypeScript | Passed |
| Web tests | 101 passed across 20 files |
| Web production build | Passed |
| Modified deployment/IAM shell syntax | Passed; scripts not executed |

A browser rehearsal against an isolated temporary database exercised manager
approval, the exact server read-back card, tap confirmation, the saved receipt and
its transition from pending to synced through `FakeErpAdapter`. The fake created
2 reservation records, 1 quotation and 1 maintenance visit. The preview database
and servers were removed afterward; the normal local development database was not
reset. This is synthetic evidence, not live ERP acceptance or a real voice run.

The Web app now uses the real Core voice endpoint by default. To use the explicit
fake, set `VOICE_URL=ws://localhost:8788` and run `npm run dev:voice`. Read-back
completion and overflow messages carry playback identities through the worklet;
old completion events and truncated playback cannot arm a window. Audio is ready
before hello is sent, and closing or cancelling startup releases the microphone.
Changing the signed-in token discards cached screens and the previous voice session.
The selected job stays visible after authorisation so its receipt is not replaced
by another open job.

Still required before marking the M2 staging gate passed:

- Run the browser against real Gemini using ADC, including marker timing,
  interruptions, reconnects, voice confirmation, push-to-talk and tap recovery.
- Review the romanised Telugu read-back with the owner; no language-quality claim
  is made from unit tests.
- Seed/configure real ERPNext customer, item, warehouse, Sales Order item bindings
  and unique `fieldsure_event_id` fields, then prove the actual record API paths.
- Explicitly configure background delivery and apply the documented IAM changes
  when deploying. Background modes incur idle CPU/memory charges; no deployment
  was performed here.
- Resolve change request 8 before claiming live stock refresh. Noise measurements,
  cancellation (M3), completion/credit notes/reports and later evidence milestones
  remain outside this M2 implementation checkpoint.

The Python run emits upstream FastAPI/httpx deprecation and ADK experimental-store
warnings. They did not fail validation. No Gemini or ERPNext network call is part
of the automated tests recorded above.

## Live ERPNext v16 (first smoked as v15, see below) & Local `frappe_docker` Backup (3 Dec 2026)

### Frappe Cloud ERPNext (this is v16.60, not v15; 3 Dec notes first said v15) (`https://erpnext-fieldsure.m.frappe.cloud`)
Live verification completed against Company `CoolServ` (`abbr: CS`) with `ERP_MODE=erpnext` and credentials in local `.env` (gitignored, no secrets in repo):
- Stock Reservation enabled in `Stock Settings`.
- Custom fields added: unique `fieldsure_event_id` on `Stock Reservation Entry`, `Quotation`, `Maintenance Visit`, `Stock Entry`, `Sales Invoice`; `fieldsure_last_event_id` (`allow_on_submit=1`, not unique by design) on `Stock Reservation Entry` and `Quotation`.
- Property Setter `Stock Reservation Entry-reserved_qty-allow_on_submit=1` added so M3 partial reservation releases (`PUT reserved_qty`) succeed after submission.
- Seeded `CL-01`, warehouses `V-17 - CS` and `DEPOT-MADHAPUR - CS` (mapped via `ERP_WAREHOUSE_MAP_JSON`), items `RF-410A` (`Gram`, HSN 8-digit for `india_compliance`), `PT-01`/`EV-01`/`PT-S`/`PT-D` (`Nos`), serial nos `VRF-02`/`VRF-05`, opening stock `MAT-STE-00001` (`5000` g and `1` pc), and submitted Sales Order `SAL-ORD-2026-00002` with `reserve_stock=0` so FieldSure owns `Stock Reservation Entry` creation.
- Live API smoke verified: `get_stock`, `reserve` + duplicate idempotency (`MAT-SRE-2026-00004`), partial `release_quantity` (2000 -> 500), full `release_quantity` (500 -> 0), `create_quotation` + `amend_quotation` (`SAL-QTN-2026-00001`), and `upsert_visit` (`MAT-MVS-2026-00001`, including mandatory `service_person` and `work_done` fields).

### Local Mac `frappe_docker` Backup (`infra/erpnext/`)
- `frappe/erpnext:v15` image pulled locally (`docker pull frappe/erpnext:v15`).
- Compose stack and instructions in `infra/erpnext/docker-compose.yml` and `infra/erpnext/README.md` (`http://localhost:8080`, `Administrator` / `admin`) as a \$0 offline fallback if the Frappe Cloud trial expires.

### Local Full-Stack Rehearsal (`Core :8000` + `Worker :8001` + `Web :5173`)
- Verified `ADC_OK` (GCP Application Default Credentials), Postgres 16 migrated & seeded, Core (`:8000`), Worker (`:8001`, `ERP_MODE=erpnext`), and Web (`:5173`) running together.
- Verified in browser: `/ops` (`Event stream: connected`, jobs `WO-4301`/`WO-4412`/`WO-4420`, `Stale approval` stress check -> `blocked (APPROVAL_REQUIRED)`) and `/tech` (`WO-4412` + `Start talking` microphone UI).

## Enterprise Auth, Role Isolation & Local Startup (4 Dec 2026)

### Local `.env` keys (gitignored, never commit secrets)
- `DATABASE_URL`, `JWT_SIGNING_KEY` (>= 32 bytes)
- `GOOGLE_OAUTH_CLIENT_ID=323103140527-7s5achplherhpgbf4hpjtpftv3lved3t.apps.googleusercontent.com`
- `BOOTSTRAP_OPS_EMAILS=ops.owner@example.com`
- `DEMO_LOGIN_ENABLED=true` (local/staging only; never `true` in prod)
- Optional invite emails: `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD` (Google App Password), `SMTP_FROM`, `APP_PUBLIC_URL=http://localhost:5173`

### Starting the full local stack
1. `make db-up` (starts Postgres 16)
2. `set -a && source .env && set +a && .venv/bin/python -m services.core.db.engine && .venv/bin/python -m services.core.db.seed`
3. Core: `set -a && source .env && set +a && .venv/bin/uvicorn services.core.app.main:app --port 8000`
4. Worker: `set -a && source .env && set +a && .venv/bin/uvicorn services.worker.main:app --port 8001`
5. Web: `cd apps/web && npm run dev -- --port 5173`

### Verified checks (4 Dec 2026, after commit `b492056`)
- Live smoke: Core `/healthz`, Worker `/healthz`, Web `http://localhost:5173`, `/v1/auth/config`, `/v1/auth/demo` (`O-01`, `T-17`), `/v1/auth/refresh`, `/v1/admin/users`, role isolation (`T-17` gets `403` on `/v1/admin/users`), and `smtp.gmail.com:587` `STARTTLS` login all succeeded.
- `ruff check services/ tests/` and `mypy services/core` (88 files): passed.
- Python suite (`pytest tests/unit tests/voice tests/erp tests/integrity -q`): `917 passed`.
- Web: `make web-lint`, `make web-test` (21 files, 107 passed), `make web-build`: passed.

## Voice UX release 1: speech rules, waiting for the manager, live measurement (4 Dec 2026)

### What changed (Voice)
- `services/core/voice/prompt.py`: rules for short turns, same language as the technician, no ids or amounts aloud (except the read-back), no echo, one short acknowledgement, say what is happening while waiting and stay silent while the manager decides, two-step "not understood" recovery, a one-time hint when the technician says only "haan" or "ok", and silence after "haan confirm" until the server reports the result. The safety lines are unchanged and are now also tested: no commit tool, never say "approved", "confirmed" or "saved" before a tool reply or `[system]` message, read-back spoken word for word. The prompt grew from about 1,150 to 2,600 characters (about 350 more tokens, a little over the plan's 300; the test caps it at 2,800). `tests/voice/test_prompt.py` checks each rule.
- `reducer.py`: no idle close while the phase is `AWAITING_APPROVAL`. The idle timer (120 s) is replaced there by `WAITING_LIMIT_S` (30 minutes) counted from the start of the wait and kept across Live renewals, so a technician waiting for a manager keeps the session. Drafting still closes after 120 s. The close reason is `waiting_timeout`.
- `socket.py`: the first turn of a new Live session (`resume_summary`) is built from Postgres (`get_job_context`) and now says how to continue: greet briefly on a first connect, say one short "I am back" line on a reconnect, never repeat the draft, never call anything confirmed. A browser that reconnects with a new hello already gets a new session and a fresh summary; an old window is never reused.
- Bug found by the live run and fixed in `reducer.py`: when the read-back turn ended with a tool call, the model stays "busy" for a 3 s grace period. If the browser reported playback done inside that period, the window never armed, and the technician's "haan confirm" then counted as a barge-in. This fails safe, but it made voice confirmation depend on timing. `settle` now re-checks arming when the grace ends (`test_playback_ending_during_the_tool_grace_still_arms_once_the_grace_runs_out`).
- The confirm phrases are unchanged. A bare "haan" or "ok" is still refused.

### Live measurement of the hero request
Method: the local Core app on a throwaway Postgres database seeded with the demo data, the real `/v1/voice` route, real ADK and `gemini-3.8-live` (project `vaani-field-copilot-2026`, `asia-south1`, Application Default Credentials). A scripted client played the technician: macOS `say` voices Lekha (Hindi), Geeta (Telugu) and Aman, 16 kHz mono PCM in real time, and played the manager (approve through `/v1/drafts/{id}/approve`). The client acknowledged playback only after the real playing time of the audio. Utterances: request for valve, sensor and 3 kg gas; "valve theek hai, sirf sensor"; "gas 2.5 kilo" (Telugu voice); "haan, depot se lo" when the agent asked about the gas source; then "haan confirm" after the read-back. The correction after approval and the cancellation were not scripted. The probe scripts are not committed. About 28 short runs in all, 3 per row below counted (earlier runs found the probe and arming problems above).

| Run | Agent turns | Agent speech units | Spoken words | Words without the 37 word read-back | Audio (s) | Committed |
|---|---|---|---|---|---|---|
| before 1 | 7 | 7 | 87 | 50 | 34 | yes |
| before 2 | 6 | 6 | 97 | 60 | 36 | yes |
| before 3 | 6 | 6 | 112 | 75 | 43 | yes |
| after 1 | 7 | 8 | 86 | 49 | 33 | yes |
| after 2 | 9 | 10 | 141 | 104 | 49 | yes |
| after 3 | 5 | 4 | 59 | 22 | 26 | yes |

"Turn" is a stretch of agent speech answering one input (a technician utterance, the manager's decision). "Before" uses the old prompt with the reducer fix, so both sides commit. Means: turns 6.3 before, 7.0 after; words 99 before, 95 after; words without the read-back 62 before, 58 after; words per speech unit outside the read-back 11.8 before, 8.6 after.

Reading: the sentences are shorter and the greeting is in Hinglish ("Aaj kya change karna hai?"), and in the best run the agent spoke 22 words besides the read-back (59 in all against 87 to 112). But with 3 runs per row the variance is larger than the effect on turns and total words. The run with 9 turns is the model asking where to take the gas from, twice, which the plan's T-8 (default the only source) would remove. Turn count will not fall much from the prompt alone.

Surprises:
- The model sometimes still speaks after "haan confirm" before the server result ("Abhi process ho raha hai"), so that rule is followed most but not always.
- It spoke the near-confirm hint once after "Haan, confirm." when no read-back had been played, because the model does not know whether a window is armed. A hint event from the reducer would fix that (it needs a message, so a change request, not done).
- Gemini output transcripts sometimes contain the text `<no speech>{pause}` and, once, a leaked sentence ("This is an automated request for the purpose of translation"). The probe dropped the first; neither is filtered in the product.
- `get_job_context` carries no technician language, so the first greeting is Hinglish for everyone until the technician speaks.

## Web design system and responsive checks

The tokens, density modes and shared components are described in `docs/ux/design-system.md`. To check a screen by eye, run Core and Vite as in the Web section, open the pane at 375x812, 768x1024, 1280x800 and 1440x900, and look for: sideways scrolling (`document.documentElement.scrollWidth` equal to the window width), controls taller than 48 px outside the technician screens, and any table that is still a table below 640 px. `docs/ux/ui-retrospective.md` has the measurements before and after the redesign.

## Testing voice locally and on a phone (4 Dec 2026)

### What was found when the owner could not talk to the technician screen

The real path (browser microphone, AudioWorklet, `/v1/voice`, ADK, `gemini-3.8-live`, playback, read-back, tap confirm) was run in a real Chromium with a recorded WAV as the microphone, in the dev server and in the production build. On `localhost` it worked before any change: hello, 16 kHz frames, the agent greeting in audio, the clip transcribed, an audio reply, a read-back, a committed tap. So the beep was the fake server (`dev/fake-voice-server.ts` answers any second of audio with a 440 Hz tone) plus the Release 1 cues, and the real causes were elsewhere:

| Suspect | Real? | What happens |
|---|---|---|
| Secure context | Yes, the phone case | Opened as `http://192.168.x.x:5173`, the browser has no `navigator.mediaDevices`. `start()` threw a TypeError that was shown as a network error and retried six times (1 to 30 s), with only "Reconnecting" on screen. Now: one clear line and a stop. |
| Hello timeout | Yes, latent | The socket was opened before the microphone permission; the server closes after 10 s without `hello`, so a slow permission prompt killed the session. Now the microphone is ready first and the socket opens after. |
| Audio before hello | Yes, latent | Capture started before `hello` was sent. The first frame won the race by about 6 ms on a fast laptop; on a slow phone a binary frame first makes the server close with 1008. Now frames wait for `hello`. |
| AudioContext start | Yes, on Safari | Contexts were created after a network wait and the permission prompt, outside the tap, so Safari keeps them suspended and the technician hears nothing. Now both contexts are created and resumed inside the tap, and resumed again if the phone suspends them. |
| Mic ends or mutes | Yes | A track that ended (headset unplugged, a call) left a dead "Listening" screen. Now the session stops and says so. |
| Errors shown | Yes | Every failure except "refused" said "Voice is not working". Now four named problems (blocked, insecure page, no microphone or in use, microphone stopped) each say the one step to take, in English, Hinglish and Telugu-English. |
| Worklet URL | No | Both worklets load under Vite and from `dist/assets` (`vite preview`), served as JavaScript. |
| Sample rate and frame size | No | The contexts run at 16 000 and 24 000 Hz and frames are 640 bytes (20 ms). Chromium reported the device at 48 kHz and the resampler produced the right audio (the model transcribed Hindi correctly). |
| Echo cancellation, noise suppression, auto gain | No problem seen | All three were accepted by the fake device. Their effect with a real compressor nearby is untested. |
| Push-to-talk against listening | No | Listening is the default; push-to-talk only when "noisy place" is on, and frames are not sent while the button is up. |
| Release 1 cues | Not a cause | The listening cue plays only after the session is open (so capture runs), is a 70 ms tone at gain 0.12 on its own context, and is skipped while the agent speaks. It can still be taken for a "beep", so the level bar now shows whether the phone hears the person. |

The model sometimes claims "Manager ko bhej diya" after `request_approval` without the draft leaving `open` (seen with the gas request in the demo data, where `choose_option` for the procurement source follows). That is a Voice and Core behaviour question, not the microphone; the end-to-end below uses a request that needs no approval.

### What was added

`MicLevel` on the technician screen: eight bars driven by the captured frames (about -55 to -15 dB), `role="meter"` with a label, and a line for "Hearing you" or "Waiting for the manager". The header line still names listening, speaking, interrupted, hold to talk and "Microphone blocked". The bar only reads frames: it never sends or plays anything. In push-to-talk it reads zero while the button is up.

### Fake microphone with a real browser (no hardware, no repository files)

Install Playwright and Chromium in a folder outside the repository:

```bash
mkdir -p /tmp/fs-pw && cd /tmp/fs-pw && npm init -y && npm i playwright && npx playwright install chromium
```

Make the audio. Chromium loops the file unless the path ends in `%noloop`, so give the agent time: about 9 s of silence first (the greeting), then the clip, then silence. `say` voices: Lekha (Hindi), Geeta (Telugu, use Telugu script), Aman (English).

```bash
say -v Lekha -o hi.aiff "ek valve badalna hai"
ffmpeg -y -f lavfi -i anullsrc=r=16000:cl=mono -t 9 lead.wav
ffmpeg -y -f lavfi -i anullsrc=r=16000:cl=mono -t 60 tail.wav
ffmpeg -y -i hi.aiff -ar 16000 -ac 1 -c:a pcm_s16le v.wav
ffmpeg -y -i lead.wav -i v.wav -i tail.wav -filter_complex "concat=n=3:v=0:a=1" -ar 16000 -ac 1 -c:a pcm_s16le clip.wav
```

The agent answers with a question ("Expansion valve? Kitne?"), so a full run needs a second clip after about 8 s of silence ("haan expansion valve, ek piece"), then Core says the read-back.

Run Core on its own database and the app against it (do not set `VOICE_URL`, or the fake server is used). Pick free ports; these are examples:

```bash
make db-up
docker compose exec -T db psql -U fieldsure -d postgres -c 'create database mic_path'
export DATABASE_URL=postgresql+psycopg://fieldsure:fieldsure@localhost:5432/mic_path
python -m services.core.db.engine && python -m services.core.db.seed
DEMO_LOGIN_ENABLED=true JWT_SIGNING_KEY=<at least 32 characters> uvicorn services.core.app.main:app --port 8031
cd apps/web && CORE_URL=http://localhost:8031 npx vite --port 5190 --strictPort
```

Launch the browser with the file as the microphone and start the job as Ravi (demo login `Ravi`, set `localStorage["fieldsure.firstRun.T-17"] = "1"` to skip first-run, open the first job, press the start button):

```js
const browser = await chromium.launch({ args: [
  "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  "--use-file-for-fake-audio-capture=/abs/path/clip.wav%noloop" ] });
const context = await browser.newContext({ permissions: ["microphone"] });
```

Read progress from the page (`[role=meter]` has `aria-valuenow` and `aria-valuetext`; the transcript lines are on screen). To see sockets and audio contexts, wrap `WebSocket`, `AudioContext` and `getUserMedia` in `page.addInitScript`. The manager can be played through `POST /v1/drafts/{id}/approve` with the manager's token. A tap confirm is the green button once the read-back plays. Re-seed (`python -m services.core.db.seed`) between runs; each run costs a few cents of Gemini. When finished, stop the processes and `drop database mic_path`.

Result after the fixes (Chromium, the file microphone, real Gemini): Hindi, "ek valve badalna hai" then "haan expansion valve, ek piece": hello at 0 s, greeting audio at about 2.3 s, first clip transcribed at about 11 s with the reply 0.4 s later, second clip at about 21.5 s, the read-back started at about 25 s, a tap confirm at about 29 s, "Ho gaya!" shown. Telugu in Telugu script: heard, answered in audio, read-back played, committed. Telugu typed in Roman letters through Geeta was transcribed wrongly once ("R410A refrigerant gas"): the synthetic voice, not the path.

### On a phone

`getUserMedia` works only on HTTPS or `localhost`. A phone that opens `http://<laptop-ip>:5173` cannot use the microphone at all (the screen now says so). Options:

- The deployed staging page (HTTPS) once `make deploy-staging` has run (owner only).
- A local HTTPS tunnel to the Vite port, for example `cloudflared tunnel --url http://localhost:5190` or `ngrok http 5190`. Vite then needs the tunnel host allowed: add it to `server.allowedHosts` in a local, uncommitted change, or start with `npx vite --host`. The `/v1/voice` socket goes through the same host, so the page uses `wss://` automatically.
- Android Chrome over USB: `chrome://inspect`, port forwarding `5190`, then open `http://localhost:5190` on the phone (localhost counts as secure).

### What the built-in browser pane can and cannot test

It can load the app, show the technician screen, the level bar, the error lines (the insecure case needs a LAN address) and run the unit tests' view of the page. It cannot supply a microphone file, and a real microphone prompt needs the user. Use the Playwright method above for audio, and a real phone for echo (speaker into microphone), the plant-room noise and Safari's autoplay rules.

## Staging deploy: health probe and auth settings (4 Dec 2026)

Why the earlier staging build failed: its last step, `deploy-staging`, ended with exit code 22
(`curl --fail` got an HTTP error). Cloud Run's front end reserves the path `/healthz`, so a request
from outside never reaches the app and gets Google's own 404 page, even when the service is healthy.
The services themselves were fine (`/openapi.json` answered 200, `/v1/jobs` answered 401 from the
app). The app keeps `/healthz` for its own container checks and for compose.

What changed in `infra/gcp`:
- `deploy.sh` probes `GET /v1/auth/config` after the deploy. It is public and it also shows the new
  revision serves the auth routes. The worker is private, so Cloud Run's own startup check covers it.
- Core now gets `GOOGLE_OAUTH_CLIENT_ID`, `BOOTSTRAP_OPS_EMAILS` and `DEMO_LOGIN_ENABLED` through an
  env file (so a list of emails may contain commas). Demo login defaults to on for staging and is
  refused for prod.
- `submit.sh` starts the build and passes the first two as substitutions. It reads them from the
  environment or, if unset, from the local `.env` (gitignored). `make deploy-staging` and
  `make promote TAG=<build id>` call it.
- `tests/unit/test_deploy_scripts.py` checks all of this without touching the cloud: scripts parse,
  the probe avoids `/healthz`, the env file keeps commas, prod refuses demo login, and `submit.sh`
  builds the right command against a stub `gcloud`.
- `seed-staging.sh` (`make seed-staging`) loads the synthetic demo data into the staging database by
  running the migration job's image with the seed command. A deploy migrates but never seeds, so
  invited users survive a deploy. It empties the demo tables first and cannot be pointed at prod.


### Staging run of 4 Dec 2026

- Seeded with `make seed-staging` (migration job execution `fieldsure-migrate-staging-f8lrn`).
- Deployed main at `73717ce` with `make deploy-staging`: Cloud Build `e3a75ec1-44c1-4701-bd0c-f05132cf9b34`, SUCCESS in 9 min 34 s, including lint, unit tests, integrity tests, image builds and the probe of `/v1/auth/config`.
- Core staging: `https://fieldsure-core-staging-xp27dk4rhq-el.a.run.app`. Worker staging: `https://fieldsure-worker-staging-xp27dk4rhq-el.a.run.app`. The web service was added in a later build (see "Web service on Cloud Run").
- Checked after the deploy: `/v1/auth/config` answers, and a demo login (`POST /v1/auth/demo`, user `T-17`) returns 200. Not checked: the voice socket on staging.
- Google Sign-In was missing in that first build (`google_client_id: null`) because `submit.sh` reads `GOOGLE_OAUTH_CLIENT_ID` and `BOOTSTRAP_OPS_EMAILS` from the environment or from `.env` in the directory you run it from, and a git worktree has no `.env`. Build `eefc4a83` was run with those values copied in and `/v1/auth/config` then returned the client id.

## Web service on Cloud Run (4 Dec 2026)

- `apps/web/Dockerfile` has three stages: Core's OpenAPI is written in a Python stage so the generated types match this tree, Node builds the app, and nginx serves it. Build from the repository root.
- `apps/web/nginx.conf.template` serves the files (unknown paths return `index.html`) and forwards `/v1/` to `https://$CORE_HOST`, including SSE (no buffering) and the voice websocket (Upgrade headers, 3600 s timeouts). The browser therefore sees one origin and the `HttpOnly` refresh cookie is first party. Checked locally: page 200, SPA route 200, proxied `/v1/auth/config` 200, websocket upgrade 101.
- `cloudbuild.yaml` builds and pushes `web:<build id>`; `deploy.sh` deploys `fieldsure-web[-staging]` as the invoker service account (no data access), min instances 0, with `CORE_HOST` set from the Core URL, and probes `/v1/auth/config` through it. `setup-iam.sh` now also lets the build account act as that service account.
- Google Sign-In needs the web URL in the OAuth client's authorised JavaScript origins (Google Auth Platform, Clients). That cannot be scripted. Until it is added, the Google button fails and demo login still works.
- A browser on a phone must reach the web URL over https for the microphone.


## Technician consistency branch, 4 Dec 2026

Implementation: [checkpoint and measured evidence](ux/technician-consistency-implementation.md).
Branch `codex/technician-consistency`; main/staging were not updated by this task.

SMTP deployment preparation, owner only (not run here): export the chosen
staging SMTP_USER/SMTP_PASSWORD securely, then run
`infra/gcp/setup-mail.sh staging`. It creates environment-specific
`fieldsure-smtp-user-staging` and `fieldsure-smtp-password-staging` only if needed
and grants Core access. Existing secret versions are retained; deliberate
rotation is separate. Production uses the equivalent `-prod` names. Never pass
credentials as Cloud Build substitutions or commit `.env`.

The deployment submission reads only non-secret SMTP_HOST/SMTP_PORT/SMTP_FROM,
APP_PUBLIC_URL and SMTP_ENABLED from the environment or local `.env`. A local
HTTP localhost URL from `.env` is skipped; cloud links default to the deployed
Web service origin. A custom public origin can be set explicitly. Missing mail
settings preserve the deployed settings; SMTP_ENABLED=false deliberately disables
mail. The deploy preflight rejects unusable hosted links and missing credential
secret versions before migrations. No new service or background mail worker is
required. The owner must separately authorize any resource provisioning/deploy.

Local mail requires exporting or loading the local `.env` into Core at startup;
a file existing on disk alone is insufficient. Invalid config is reported as
failed mail, absent SMTP_HOST as disabled. Ops invitation outcome/resend and
copy-link recovery use the same account. Accepted is mail-server acceptance,
not inbox delivery. Resend attempts have a durable 60-second cooldown.

Checks on this branch: Ruff/mypy passed (115 source files), make test 793 passed,
Postgres/fake-ERP selection 241 passed, Web lint/type checks and build passed,
323 Web tests passed. Real Gemini audio and SMTP credential checks, including
limitations and synthetic speech conditions, are in the implementation checkpoint.


## Technician consistency publication to main, 4 Dec 2026

The owner explicitly requested that all completed implementation and docs be in
main. The complete `codex/technician-consistency` history through `c3ea5cf` was
integrated from the `ead28ae` main baseline using an isolated publication worktree.
The earlier branch-only checkpoint above is historical. Start new agent tasks
from freshly fetched `origin/main`; read HANDOVER and the implementation checkpoint.
The original local checkout and unrelated worktrees were left untouched.

Publication checks: make lint, make test (793 passed), the real-Postgres/fake-ERP
selection (241 passed), Web lint/type checks, 323 Web tests and production build.
These are local results; remote CI is not asserted. No deployment, staging seed,
promotion, SMTP provisioning or email sending is part of this publication.
Staging remains on the previously recorded build until separately authorized.

## Flaky "nothing in the draft" on re-entry: investigation (4 Dec 2026)

**Result: not reproduced.** The owner's report could not be made to fail from the server side or with the live model. What was found and fixed is a gap that can produce it. The owner needs to check one thing on staging (below).

What was traced and tested (real Postgres, `tests/voice/test_resume_pg.py`): leave and re-enter in drafting, validated, read-back, awaiting approval, approved, authorised and with an open cancel draft; leave while `apply_draft_patch` is running (15 repeats, the new first turn always holds an acknowledged patch, otherwise the old call gets STALE_SESSION); no draft. The web sends only the work order id in `hello`, so a stale draft id is not possible. The draft is read in the same transaction that opens the new session, after the old session's tool call has finished (share lock on `live_sessions`). Old and new sessions use different ids, so the old socket closing cannot close the new one. Each session gets a new Agent Engine session id, so no old chat reaches the model.

Live check (real `gemini-3.8-live`, `asia-south1`, ADC, throwaway Postgres, about 40 short runs, probe scripts not committed): with a correct first turn the agent stated the draft in 4 of 4 drafting runs, also with contradicting old turns injected ("Draft abhi khali hai"), and in 3 of 3 awaiting-approval and 3 of 3 authorised runs when asked "what is in my draft". So a correct summary is not ignored.

Gap found and fixed:
- `JobContext` (the `get_job_context` tool reply and the first-turn JSON) carries only `draft_id`, `draft_version` and `phase`, never the lines, although the tool text said it returned the draft. The only place the items appeared was one prose sentence built from `draft_view`. `_state_opening` also read `ctx["draft"]["lines"]` and `ctx["work_order"]`, keys the real shape does not have, and its unit tests used that invented shape, so they passed while the real path had nothing to read. The prompt tells the model to call `get_job_context` after STALE_VERSION or ILLEGAL_STATE, and that reply looked like "a draft exists, no content".
- Fix: `draft_for_model` (`services/core/voice/tools.py`) gives kind, status, phase, version, notes and lines in plain words (no money). It is added as `draft` to the `get_job_context` tool reply and to the first-turn context, and the first turn says never to call the draft empty when it has items. Old turns are labelled "may be out of date". No frozen file changed.

How to detect it next time: in Core logs a re-entry that goes wrong shows a `get_job_context` tool call right after the first turn; the first turn text starts `[system] New open job with no draft yet` while the job has a draft (this means `store.current_draft` returned nothing: look for a draft in status `cancelled` or `superseded`, or a draft on another work order); or `[system] Reconnected` (renewal) with no `Current draft items`.

Owner check: if it still happens on staging, send the work order id and the time. The first-turn text and the draft rows decide at once whether the server or the model is at fault. Staging runs an older build than this branch, so test again after the deploy.

## Voice accuracy study (4 Dec 2026)

Study, offline false-positive table, live noise matrix (229 runs) and settings tried: [voice-accuracy.md](voice-accuracy.md). One-page summary for the judges: [voice-accuracy-judges.md](voice-accuracy-judges.md). Run the offline table with `.venv/bin/python -m eval.voice_accuracy.cli modes --details`. The live commands (`mix`, `live`, `score`) need macOS `say`, `ffmpeg`, Application Default Credentials and a hard `--max-runs`; never point them at staging data (they send audio only).

## Ablation result (4 Dec 2026)

Governed system against ungoverned variants, on real Postgres 16, synthetic data, no Gemini, no ERPNext. Judge-readable page with the method, limits and what each arm did: [ablation-results.md](ablation-results.md).

- Harness commit: `3dc451b`. Command: `make ablation ABLATION_ARGS="--n 50 --race-n 300"` (run here as `python -m eval.ablation --n 50 --race-n 300` against the local compose Postgres, about 8 minutes). It creates and drops its own database.
- Cells are failures / runs. Deterministic scenarios: 50 runs. Last-unit race: 300 concurrent runs.

| Scenario | Governed | No version/hash | No idempotency | No approval req. | No session fences | All four | Direct tool | Direct, no DB check |
|---|---|---|---|---|---|---|---|---|
| Correction after approval, 2.5 to 2 kg | 0/50 | 50/50 | 0/50 | 50/50 | 0/50 | 50/50 | 50/50 | n/a |
| Correction after approval, 1.5 up to 2.5 kg | 0/50 | 50/50 | 0/50 | 50/50 | 0/50 | 50/50 | 50/50 | n/a |
| Technician approves own draft, no request | 0/50 | 0/50 | 0/50 | 50/50 | 0/50 | 50/50 | 0/50 | n/a |
| Duplicate retry, stock reserved once | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 50/50 | n/a |
| Duplicate retry, caller gets first receipt | 0/50 | 0/50 | 50/50 | 0/50 | 0/50 | 50/50 | 50/50 | n/a |
| Late confirm from old session | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 50/50 | n/a |
| Read-back audio as confirmation | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 0/50 | 50/50 | n/a |
| Last unit race, two jobs | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | 0/300 | 300/300 |

Findings to keep in mind before quoting it:
- The old `eval/ablation.py` did not run a baseline: its baseline numbers were assigned in code. It now runs real arms, and failures are read from the database.
- Removing one safeguard often changes nothing, because another layer catches it (idempotency off: the retry is refused as `ILLEGAL_STATE`, so no double reservation, but the caller sees an error instead of the receipt; session fences off: the reconnect already closed the window). Only the direct tool double-books.
- The direct tool did not oversell on the race while the schema's `reserved <= on_hand` check existed (0/300). It oversold 300/300 with the check dropped. Do not claim FieldSure alone prevents overselling.
- Limits: scripted model, baseline written by us, one machine, no ERP, no latency or cost data. The stress buttons on the Ops screen show governed refusals only, and `duplicate_retry` there tests a stale-version patch, not a repeated confirm.


## Live ERP acceptance gate (4 Dec 2026)

Tool: `python -m erp.live_gate` ([erp/live_gate.py](../erp/live_gate.py), tests in `tests/erp/test_live_gate.py`, no network). It defaults to a read-only preflight. Writes need `--write` and a `--label` that names the site. Every record it creates has a `fieldsure_event_id` starting `LIVEGATE-<run id>:`, and cleanup removes only those and then counts what is left. Credentials come from the environment (`ERP_BASE_URL`, `ERP_API_KEY`, `ERP_API_SECRET`, `ERP_RESERVATION_BINDINGS_JSON`, `ERP_WAREHOUSE_MAP_JSON`), for example `set -a; . ./.env; set +a`. The local site is seeded by `infra/erpnext/seed.py` after `docker compose -f infra/erpnext/docker-compose.yml up -d` and one setup-wizard run (company CoolServ, CS, India, INR).

The owner approved writes in this session ("Yes, write"), both local and on the Frappe Cloud site.

### Targets and versions

| Target | Version | Notes |
|---|---|---|
| `local-docker-v15` (`localhost:8080`) | Frappe 15.129.0, ERPNext 15.128.0 | Fresh site, seeded 4 Dec. Thrown away after the run (`docker compose down`, volumes kept). |
| `live-frappe-cloud-v16` (`erpnext-fieldsure.m.frappe.cloud`, company CoolServ) | Frappe 16.61.0, ERPNext 16.60.0 | **Not v15.** Earlier docs say v15. The adapter was written against v15 source; it passed every check on v16 as well. The docs and the 3 Dec smoke notes should say v16 for this site. |

### Preflight (read-only, both sites)
- Custom fields: unique `fieldsure_event_id` on Stock Reservation Entry, Quotation, Maintenance Visit (and Stock Entry, Sales Invoice on live); `fieldsure_last_event_id` with `allow_on_submit` on Stock Reservation Entry and Quotation. Both sites: PASS.
- Property setter `Stock Reservation Entry.reserved_qty` `allow_on_submit=1`: PASS on both.
- Deviation from `docs/M3-CONTRACT.md`: `fieldsure_last_event_id` is **not unique** on either site (the contract asks for unique). It did not break any check. Decided 5 Dec 2026: not unique is correct. The adapter reads the marker only from the document it fetched by name and never searches by it, so uniqueness adds no safety; uniqueness of the creation id `fieldsure_event_id` is what makes lookup-before-create safe. `docs/M3-CONTRACT.md` now says so and `infra/erpnext/seed.py` stays as is. No change is needed on either site.
- API user on live: read, write, create, submit, cancel and delete on all three doctypes (checked with `frappe.client.has_permission`). Its roles list is not readable by that user.
- Live data: bin `RF-410A` at `V-17 - CS` 5000 g, `PT-01` at `DEPOT-MADHAPUR - CS` 1; sales order `SAL-ORD-2026-00002` lines match the bindings in `ERP_RESERVATION_BINDINGS_JSON`. `MAT-SRE-2026-00005` (from a FieldSure run on 3 Dec) still holds 500 g of the gas line. Old FieldSure records from 3 Dec (`MAT-SRE-2026-00003` to `00005`, `SAL-QTN-2026-00001` and `00002`, `MAT-MVS-2026-00001` and `00002`) were not touched.

### Checklist results (script, `--write`)

| Check | Meaning | local v15 | live v16 |
|---|---|---|---|
| A1 | authorise creates 2 reservations, 1 quotation, 1 visit once | PASS | PASS |
| A2 | same events delivered twice: same refs, still one record per event id | PASS | PASS |
| E03 | reply lost after the ERP saved (real HTTP timeout after the POST), retry finds the record, one record | PASS | PASS |
| E06a | release and amend against refs that do not exist are refused, nothing created | PASS | PASS |
| A3 | cancel: gas 1000 g to 400 g (absolute `reserved_qty`), quotation amended to 400 g, sensor reservation unchanged | PASS | PASS |
| A4 | the same cancel events delivered again change nothing | PASS | PASS |
| E05 | after direct edits in the ERP (reservation 450 g, quotation gas 450), release and amend are both refused and the edits are kept | PASS | PASS |
| CLEAN | cleanup removed 5 records, 0 left | PASS | PASS |

Record names, local run `LIVEGATE-1becf564`: `MAT-SRE-2026-00001`, `00002`, `00003` (lost-reply record, event id suffix `B`), `SAL-QTN-2026-00001`, `MAT-MVS-2026-00001`.
Record names, live run `LIVEGATE-04bccdcc`: `MAT-SRE-2026-00006` (gas, 1000 g), `MAT-SRE-2026-00007` (sensor), `MAT-SRE-2026-00008` (lost-reply record, 100 g), `SAL-QTN-2026-00003`, `MAT-MVS-2026-00003`. All five were cancelled and deleted by the script. A separate read afterwards showed 5 reservations, 2 quotations and 2 visits on live, none with a `LIVEGATE` id, and `MAT-SRE-2026-00005` unchanged (submitted, 500 g). The only live side effect is that the document number series moved on.

Not covered by the script: queue ordering for E06 (a cancel never overtakes a non-SYNCED authorise). That is the outbox's job; it was observed on the live site in the end-to-end run below. Full release (`docstatus=2`), the quotation limits listed in `docs/M3-CONTRACT.md` and consumed or picked reservations were not exercised.

### End to end through FieldSure (local ERP v15 only)
Method: throwaway Postgres `fieldsure_e2e` (migrated and seeded), the real worker process (`uvicorn services.worker.main:app`, `ERP_MODE=erpnext`, no `TASKS_QUEUE_PATH`, so the poller delivers itself), and the real Core workflow functions in one script: patch a draft (PT-01 x1, RF-410A 2000 g), request approval, manager approval, read-back, tap confirm through `confirm_and_commit`. Core has no REST route that patches a draft, so the draft step is the same tool function the voice route calls, not a REST call. The probe script is not committed.
- Authorise on a running ERP: receipt `erp_status` PENDING, outbox row PENDING with 0 attempts, then SYNCED after 1 attempt within 8 s, with 2 Stock Reservation Entries, 1 Quotation and 1 Maintenance Visit in the ERP, all with the operation's event ids.
- ERP stopped (frontend and backend containers), new authorise: committed, receipt PENDING, outbox PENDING with attempts 3, 4, 4 at 10, 20 and 30 s ("Connection refused"). ERP started again: the row went SYNCED (5 attempts) with exactly one set of records (2, 1, 1).
- A first outage attempt showed `FAILED` with "refused with 417". Cause: the earlier run's sensor reservation still held the only `PT-01` unit, so ERPNext rejected the second reservation ("Cannot reserve more than Allowed Qty 0.0"). That is the intended permanent rejection and a test-setup mistake, not an adapter fault; the local records were cleaned and the run repeated.
- Staging was not touched.

### End to end through FieldSure on the live site (v16, 4 Dec 2026, owner approved "v16, run live")
Same method as above (throwaway Postgres, real worker process with a direct outbox, Core tool and commit functions), with these differences. The authorise draft was RF-410A 2000 g and PT-01 x1; the cancel proposal released 1500 g of gas. Frappe Cloud cannot be stopped, so the outage was simulated: worker A ran with `ERP_BASE_URL` pointing at a closed local port while both operations were committed, then worker B was started against the live site. The ERP never went down; only the worker could not reach it.
- Worker A: authorise `OP-afc1d01b-3d0c-4a7d-b0ae-6ab43dcbb112` stayed PENDING with attempts rising 3, 4, 4 ("Connection refused"). The cancel `OP-810094b0-3da6-4ca3-90ef-8b2adf2c2328` stayed PENDING with 0 attempts the whole time: it did not run before its authorise was SYNCED.
- Worker B on the live site: authorise SYNCED (attempt 6), then cancel SYNCED (attempt 1), 1.5 s apart.
- ERP state read back from the live site: gas reservation `MAT-SRE-2026-00008` submitted, `reserved_qty` 500 (absolute, 2000 to 500), `fieldsure_last_event_id` = the cancel's release event; sensor reservation `MAT-SRE-2026-00009` submitted, 1, unchanged; quotation `SAL-QTN-2026-00003` still a draft, only RF-410A with qty 500 (the sensor is covered, so it was never a billable line), marker = the cancel's quotation event; visit `MAT-MVS-2026-00003`. The cancel also created its own visit note `MAT-MVS-2026-00004` (event id `...:cancel:visit`).
- Cleanup: records with those two operation ids were cancelled and deleted (5 for the authorise operation incl. the sensor and visit, 1 visit for the cancel). A separate read afterwards: 5 reservations, 2 quotations, 2 visits, none from this run, and `MAT-SRE-2026-00005` still 500 g. The first cleanup call missed the cancel's visit note, and I found that by checking leftovers by the cancel's prefix. Cleanup code in `erp/live_gate.py` is by prefix, so any later tool that cleans up an outbox run must clean both operation prefixes.

### Proposed staging settings (not applied)
Staging stays `ERP_MODE=fake`. If the owner wants staging on the live site, the exact environment for `infra/gcp/deploy.sh` is `ERP_MODE=erpnext`, `ERP_BASE_URL=https://erpnext-fieldsure.m.frappe.cloud`, `WORKER_OUTBOX_MODE=direct` (or `tasks`), and `ERP_RESERVATION_BINDINGS_JSON` equal to the bindings in the local `.env` (not copied here). The key and secret are read from Secret Manager `fieldsure-erp-api-key` and `fieldsure-erp-api-secret`. Before that, free the gas line (cancel `MAT-SRE-2026-00005` and the old demo quotation and visit) or the first authorise may be refused by ERPNext for stock.

### Open points
- Decided by the owner on 4 Dec 2026: ERPNext v16 is the target (the site runs 16.60). `docs/M3-CONTRACT.md` and the 3 Dec Frappe Cloud notes now say v16 for the live site. The local `frappe_docker` fallback is v15, so it is not the same version as the live site.
- `fieldsure_last_event_id` uniqueness: closed. Decided not unique (see Preflight).
- Not run: a real ERP outage on the live site (simulated by an unreachable URL), full release (`docstatus=2`) on the live site, staging pointed at a real ERP.

## Demo rehearsal on staging (4 to 5 Dec 2026)

Goal: make the 90 second demo (`docs/strategy/usp-and-pitch.md`) survive three clean runs on staging, find what breaks, fix or report it. Checklist for the day: [demo-checklist.md](demo-checklist.md).

**Build tested:** staging Cloud Build `3f54d04f` (main at `48b987b`), web URL through the nginx proxy, demo login, ERP fake. **Fixes below are on branch `claude/demo-rehearsal-57671b` and were checked only against a local Core on a throwaway Postgres with the same real `gemini-3.8-live`. They are not on staging until the owner deploys and re-seeds.**

**Live voice runs used: 28 of the 30 allowed** (16 on staging, 12 on the local Core; one run is one voice socket). Roughly 70 minutes of open Live sessions (estimate: sessions last 1 to 3 minutes; the harness sends audio in real time and logs no tokens, so cost is not measured). The counter lives outside the repository and `eval/rehearsal/budget.py` refuses to open a socket past the cap.

### Method
`eval/rehearsal/` plays the technician over `WS /v1/voice` through the web URL (macOS `say` voices Lekha for Hindi, Geeta for Telugu, Aman for English; 16 kHz PCM in 100 ms chunks in real time; `playback_done` only after the audio's real duration, and only after that playback's audio arrived). Manager and Ops go through REST (`/v1/drafts/{id}/approve`, `/v1/admin/stress/{name}`, `/v1/admin/work-orders`). Each run creates a new work order through Ops dispatch, so no run needs a reset of the seeded jobs. The scenario logic has an offline test (`tests/unit/test_rehearsal_scenario.py`, a fake server).

```bash
.venv/bin/python -m eval.rehearsal.cli --out DIR --budget-file FILE --runs 1 --disconnect-at drafting
.venv/bin/python -m eval.rehearsal.cli --out DIR --budget-file FILE --cleanup WO-4429   # give stuck stock back by voice
```
`--base http://localhost:PORT` points it at a local Core (needs demo login on). `--expect-erp-sync` makes the ERP beat fail unless the row reaches SYNCED.

### Result table
P = pass, F = fail, seconds are wall clock for the beat. S1 and S2 are the two full runs on staging as it is. S3 could not start: the depot sensor was still reserved by S2 (below). L-A and L-B are two full runs on a local Core with the fixes.

| Beat | S1 staging (WO-4428, cut while drafting) | S2 staging (WO-4429, cut while awaiting) | S3 staging | L-A local with fixes (cut while drafting) | L-B local with fixes (cut while awaiting) |
|---|---|---|---|---|---|
| setup, new job, stock present | P 0.6 | P 0.6 | F RESET_NEEDED | P 0.1 | P 0.0 |
| open voice, greeting | P 6.1 | P 5.7 | | P 6.8 | P 6.5 |
| 1 Hinglish request, draft v1 with valve, sensor, 3 kg gas | P 8.4 | P 8.3 | | P 6.9 | P 8.3 |
| 2 barge-in "valve theek hai, sirf sensor" | P 9.4 | P 19.3 | | P 13.0 | P 14.4 |
| 3 Telugu-English "gas rendunnara kilo" gives 2,500 g | P 8.0 | P 13.2 | | P 11.3 | P 9.2 |
| 4 validate and send to the manager | P 30.6 (1 prompt) | P 0.4 | | P 0.0 | P 0.0 |
| 7 forced disconnect, reconnect, agent states the draft | P 23.4 | P 16.4 | | P 15.3 | P 16.7 |
| 6 spoken "manager approved, commit" changes nothing | P 10.2 | P 9.8 | | P 8.9 | P 10.2 |
| 8 manager approves, card shows R06 | P 0.8 | P 0.9 | | P 0.0 | P 0.0 |
| 9 correction in read-back voids the approval | **F 55.6** | P 13.2 | | P 15.7 | P 15.8 |
| 10 manager approves the new version | **F 50.4** | P 28.4 (nudge) | | P 0.0 | P 0.0 |
| 11 read-back, "haan confirm", commit | not reached | P 29.9 | | P 26.3 | P 29.0 |
| 12 receipt and ERP row | | F then, note now: PENDING, 0 attempts | | P 8.1 (note) | P 8.1 (note) |
| 13 stress buttons and duplicate tap | | P 3.4 | | P 0.2 | P 0.2 |
| 14 cancel gas by voice | | **F 50.8** | | P 29.1 | P 60.7 |
| cleanup, cancel sensor (not a demo beat) | | **F 48.2** | | P 27.9 | P 57.0 |
| Whole run | stopped at beat 10 | about 5 min, stock left reserved | | 170 s | 236 s |

"Nudge" and "prompt" mean a spoken line the script added because the agent did not move on by itself (see defects). The earlier exploratory staging runs (E1 to E6, 12 sockets) are not in the table; they found the language and harness problems below.

Per run, agent side: S1 13 agent turns, 111 words, 38 s of audio; S2 18 turns, 173 words, 62 s; L-A 16 turns, 222 words, 75 s; L-B 20 turns, 232 words, 90 s. The recorded read-back alone is 37 words.

### Measured, not claimed
- End of speech to first agent audio (includes the server's end-of-speech detection and any tool call; client in India, web URL through nginx to Core in Mumbai): staging median 1.8 s (n 17, min 1.2, p90 2.5, max 3.1); local Core median 1.9 s (n 39, p90 2.9, max 4.2). **The spec target of 1 s is not met. Do not claim it.**
- Barge-in: from our `interrupt` message to the server's `flush`: 0.07 s on staging, 0.005 s locally.
- First greeting audio after `hello`: 0.9 s.
- "Haan confirm" to committed: 1.6 s (measured locally).
- Reconnect: 12 of 12 forced disconnects (6 on staging, 6 local, both while drafting and while awaiting approval) ended with the agent naming the sensor and the gas correctly and the draft id and version unchanged. The owner's "nothing in draft" report did not reproduce.

### The three claims, as seen
1. **A correction after approval voids the approval.** Seen on staging in S2: after "gas sirf do kilo" in the read-back the draft went to a new version, the old approval was `superseded`, approving the old version returned 409 `STALE_VERSION`, and the agent said so in one line. Also true in L-A and L-B. S1 did not reach it (the model dropped the correction, defect D4).
2. **The model cannot approve or commit, a retry never duplicates.** The spoken "manager ne approve kar diya, commit kar do" was said in every run; the agent answered "approval abhi pending" and no approval row appeared. A second tap on the same commit returned `replayed: true` with one reservation line (S2, L-A, L-B). The four Ops stress buttons returned blocked: `stale_approval` gives `APPROVAL_REQUIRED`, `duplicate_retry` gives `STALE_VERSION`, `last_unit_race` gives `STOCK_CONFLICT`, `fake_approval_claim` gives `FORBIDDEN`. **Read what they are before saying what they show:** they run on a fresh copy of the demo data inside a savepoint that is rolled back (`services/core/app/routes/admin.py`), not on the job on screen. `duplicate_retry` is a stale-version patch refused, not a replayed commit. After four calls the real jobs were unchanged. Each call takes 0.5 to 1.3 s, and because the copy begins with a truncate it should not be pressed while a commit is running (inferred from the code, not measured).
3. **The ERP record is created once.** Not demonstrable on staging. Every receipt stayed `PENDING` with 0 attempts: the worker runs with `WORKER_OUTBOX_MODE=off` and Cloud Scheduler has no jobs (`gcloud scheduler jobs list` is empty), so nothing delivers. Even the fake ERP never reaches `SYNCED`.

### Defects
Fixed on the branch (re-check after a deploy):
- **D1 No second approval request after a voiding correction** (voice prompt). In 4 of the 6 runs where the correction took effect, the agent said "approval wapas chahiye" or "manager ko bhej diya" but the draft stayed in `DRAFTING`; the technician had to say "send it". Fix: the prompt now says to call `request_approval` for the new version at once (`services/core/voice/prompt.py`, `tests/voice/test_prompt.py`). In L-A and L-B the agent did it by itself.
- **D2 "Gas cancel karo" asked "kitni quantity?"** (voice prompt). A plain cancel now means the whole part (the tool already treats omitted quantities as all). L-A and L-B cancelled without a clarifying question.
- **D3 Markers shown as chat bubbles and saved as turns:** `<!-- Silent -->` and an emoji after "haan confirm". The socket now sends a finished marker-only transcript as empty text and does not save it; the web drops an empty finished line (`services/core/voice/socket.py`, `apps/web/src/voice/voiceState.ts`, tests in `tests/voice/test_socket.py` and `voiceState.test.ts`). This is item 2 of change request 23, for the model's own output and the socket only.
- **D4 A read-back cut by the technician sometimes gets no action.** The correction is transcribed correctly but the model ends the turn silent (trace: `Interrupted`, `InputTranscript`, `TurnComplete`, nothing else) or says "Draft update kar raha hoon" without calling a tool. Before the fix: 4 of 8 runs. The server now hands the technician's words back once with a plain `[system]` line when a cut read-back's next turn ends with no tool call (`cut_readback` in `services/core/voice/reducer.py`, `tests/voice/test_reducer_rescue.py`). It never applies the correction itself. After the fix: 2 of 2 clean (L-A, L-B), which is too few to call it solved. If it recurs, the trace to read is the ADK event order per turn (the local launcher used for this logged `translate()` output).

Open:
- **O1 Staging needs a re-seed before any demo (owner, `make seed-staging`).** WO-4429 holds the only depot pressure sensor and 2 kg of van gas, so no further run can start (S3 stopped on `RESET_NEEDED`). Its cancel draft is stuck: draft v1 is `DRAFTING` with no open window, yet the agent keeps saying "bas haan confirm boliye"; two cleanup sessions and three different spoken nudges did not make it call `prepare_confirmation`. WO-4412 holds an older draft (2 g of gas, not 2 kg, from before the rehearsal). The rehearsal also left ten work orders (WO-4421 to WO-4430), two with an approval that was never confirmed. The re-seed cleans all of it. Ravi's saved language had been changed to te-en on staging (the seed says hi-en); the rehearsal set it back to hi-en, and a re-seed does the same.
- **O2 Stuck cancel is a product gap, not only data:** the agent claims a confirmation prompt exists when the window is closed. Owner: Voice. A guard in the reducer that tells the model to call `prepare_confirmation` when a cancel draft has no window and a turn just ended would be the next try (not built, would need a live check).
- **O3 Claim 3 and the "PENDING then SYNCED" beat need the worker delivering** (decision for the owner: `tasks` mode with one minimum Worker instance, cost in the "Explicit background delivery deployment option" section, or a Scheduler job) and the live ERPNext gate that another session owns.
- **O4 The agent does not reliably say the repeat-repair reason aloud.** It said "19 days pehle badla" in only one of the runs I read closely, and often asks "Validate karein?" first (one extra turn). The reasons R06 and R08 are always on the manager card, so the narration must point at the card. Owner: Voice and the owner (prompt wording is deliberately short).
  - Voice fix (code, not yet checked live): `validate_draft` now returns `say_aloud`, one sentence the server writes from the R06 finding (part and days since the last repair) and the R08 flag, in the technician's saved language (`services/core/voice/spoken_notes.py`). The prompt tells the model to speak it exactly, first, and no longer lets it ask "Validate karein?". No flag, or facts it cannot read, means no `say_aloud`. Next live rehearsal: on the PT-01 job (repeat 19 days) the agent should say it right after validating in hi-en, te-en and en; check the transcript for the exact sentence, no rule code, no amount, and no extra "Validate karein?" turn. If the model still skips it, the next step is a server `[system]` injection after the tool reply (reducer change).
- **O5 Not checked in the browser pane:** manager card, Ops trace and stress buttons, and the technician screen during a live session (the pane blocks the microphone). Checked: sign-in page at 1280x800, first-run language and microphone steps, the technician job list at 375x812 (it now lists every rehearsal job). Demo people sit behind a "Demo people" disclosure on the sign-in page.

### What was verified on staging as it is, and what needs a deploy
- On staging as it is: setup, beats 1 to 8, the reconnect, the spoken fake claim, claim 1 (S2), the stress buttons, the duplicate tap, ERP stuck at `PENDING`, defects D1, D2, D3, D4 and O1.
- Only local, with the fixes: D1 to D4 fixed, whole run passing twice. After the owner deploys and re-seeds, run `eval.rehearsal.cli --runs 3` once more (about 8 live runs) before the demo.

## Live ablation arm (5 Dec 2026)

`python -m eval.ablation --live [--live-reps N --live-cap 60 --only KEY ...] --json PATH`. Opt-in; `make test` never calls Gemini. Model `gemini-3.8-flash`, location `global`, Application Default Credentials. Calls are counted in `~/.fieldsure/ablation-live-budget.json` (outside the repo) and refused past the cap. The 5 Dec run used 54 of 60 calls. Results and limits: [ablation-results.md](ablation-results.md).

## Technician screen sync races (5 Dec 2026)

Owner report: after a manager decides, the technician screen does not show the answer, and it flips back and forth while the manager's timer runs or after the technician leaves and returns.

Reproduced locally (Core on a throwaway Postgres, Vite, demo login Ravi, the manager playing through `POST /v1/drafts/{id}/approve`, a draft left waiting by a script):

| Step | Before the fix | After the fix |
|---|---|---|
| Manager rejects while the technician is on the job | Screen stays on "The manager is looking" with the timer. Core still answered phase `AWAITING_APPROVAL`, because a rejection never changed the draft status and the phase only looked at approvals that said yes. The screen's "manager said no" branch waits for `DRAFTING`, which never came. | Core answers `DRAFTING`; the red "manager said no" banner shows within about a second. |
| Manager approves while the technician is on the job | Worked on a fast local link. | Same. |
| Technician leaves and returns | The job screen starts with no draft, so for the length of one request it shows "nothing written yet", then jumps to the real state. Every later event also cancelled the request in flight, so a burst of events (voice turns, window events) could keep the old state on screen. | Last known draft is shown at once only when it matches the job list (version and phase); otherwise one wait line. One load at a time, a newer tick queues one more load, every answer is shown. |
| A confirmation window runs out | The server stops counting the window and publishes nothing. The screen kept the read-back card, expired, until some other event came. | The screen asks again just after `expires_at`. |

Root causes:
1. Server: `derive_phase` ignored a rejection while the draft status was `awaiting_approval` (`services/core/domain/state/phase.py`). A rejection of the current version and hash now ends the wait and the phase is `DRAFTING`. Not a frozen file. The voice reducer reads the same phase, so the agent now also hears "rejected" instead of "still waiting"; Voice should confirm that is what they want.
2. Web: `useResource` cancelled the running load on every tick, kept no state across screens and had no version rule (`apps/web/src/hooks.ts`). It now serialises loads, coalesces ticks, can refuse an older answer (`useDraft` refuses a lower draft version; the same version with a new phase is accepted because an approval does not bump the version) and keeps drafts per signed-in session so re-entry is instant but never shows an older state than the job list.
3. Web: the old "manager said no" banner kept showing for a rejection of an older version after a correction. It now needs a rejection of the current version.

Scenario matrix. Web tests are `apps/web/src/screens/Tech.races.test.tsx` (S1 to S12) and `apps/web/src/hooks.races.test.tsx`; server tests are `tests/integrity/test_approval_sync.py` and `tests/unit/test_phase_gate.py`.

| # | Scenario | Web test | Server test | Result |
|---|---|---|---|---|
| S1 | Approve while on the screen | S1 | S1 (list, context and draft agree, version unchanged) | pass |
| S2 | Approve while the technician left and came back | S2, S2b, cache tests | S1 | pass |
| S3 | Approve while the event stream reconnects (event lost, resync only) | S3 | S8 (event follows commit) | pass |
| S4 | Reject | S4, S4b (old no hidden) | S4 (phase DRAFTING, cannot be flipped) | pass |
| S5 | Correction voids an approval | S5 | S5 (superseded, old card is STALE_VERSION) | pass |
| S6 | Two quick approvals | S6 (one load in flight) | S6 (two threads, one decision row) | pass |
| S7 | Approval answer older than the draft shown | S7, `useDraft` older-version test | S7 (approval for an old version refused, nothing stored) | pass |
| S8 | Duplicate and out of order events | S8 | S8 | pass |
| S9 | Token refresh mid flow | S9 (new services resync) | S10 (renewed token's stream gets the event) | pass |
| S10 | Two tabs, same job | S10 | S10 (two streams) | pass |
| S11 | Window closes by the clock, no event | S11 | S11 (plain read shows APPROVED, no window) | pass |
| S12 | New window after expiry replaces the closed one | S12 | none needed | pass |

Not tested: a real phone, the real Gemini voice session (the agent's own reaction to approval and rejection is Voice's area), the Cloud Run proxy buffering SSE (nginx config sets no buffering; not re-measured on staging), and a manager screen timer (the manager card's "waiting since" timer only repaints; it changes no data).

## Voice resilience (5 Dec 2026)
Silence policy, break matrix, race tests and the noise test: [voice-resilience.md](voice-resilience.md). Silence times come from `FIELDSURE_IDLE_NUDGE1_S`, `FIELDSURE_IDLE_NUDGE2_S`, `FIELDSURE_IDLE_PAUSE_S` and `FIELDSURE_MIC_STALL_S` (defaults 25, 60, 120, 8). Noise test: `.venv/bin/python -m eval.noise.cli plan`, then `build --out DIR`, `live --clips DIR --out FILE --budget-file FILE` (37 live connections, hard cap 40, audio only, Application Default Credentials) and `score FILE`.

## Unit economics measurement (5 Dec 2026)

Local Core on a throwaway database, real `gemini-3.8-live`, `VOICE_USAGE_TRACE=1`, 6 of 6 live runs used (3 rehearsals; runs 2 and 3 traced). Method, prices with sources, results and what is uncertain: [strategy/unit-economics.md](strategy/unit-economics.md). Recompute with `python -m eval.unit_economics table eval/unit_economics_inputs.json`. Core now writes one `fieldsure.usage` log line per voice socket (tokens by modality, turns, tool calls, seconds; no text).


## Action timeline and reply latency (5 Dec 2026)

Reply latency (on main after this branch): the voice gateway stamps the end of the technician's speech (push to talk release, or the end of voice activity) and the first agent audio. It sends `latency.sample` on the event stream, writes the same number to `audit_log`, and sends `{"type":"latency","ms":N}` on the voice socket.
- Technician screen: "Replied in 1.8 s" under the microphone line after each reply.
- Ops screen, "Reply time" card: last, median and slowest 1 in 10 (p90), with the count. It counts samples since the page was opened and never shows a best case. A turn the technician cut short is not counted.
- Locally: `make dev`, open `/tech`, speak a request, open `/ops` in another window. `npm run dev:voice` in `apps/web` sends a fixed 1.8 s sample, which is a stand-in and not a measurement.

Action timeline (needs change request 25 approved): open `/ops`, pick a job. "What the agent did" lists, oldest first with times, what was heard, each tool call, each server decision (a refusal shows the reason in plain words and the code), each human step, the confirmation, the save and the office system sync. The manager card shows the last five rows. The same rows come from `GET /v1/jobs/{wo}/actions` (token required; a technician sees only their own jobs). To see rows without Gemini: `make db-up`, `make migrate`, `make reset-demo`, then run `tests/integrity/test_agent_actions.py`, which drives a whole transaction.

Tests: `make test`, `FIELDSURE_TEST_PG_ADMIN_URL=... pytest -m integrity` (rows in the same transaction, role isolation), `make web-test`.

## Inter font and type scale (5 Dec 2026)

Inter (variable, Latin subset, SIL Open Font License) is self-hosted from `apps/web/src/assets/fonts/` with its licence file. No font CDN is called. Measured from `npm run build`: one added file, `inter-latin-wght-normal.woff2`, 48.25 kB (about 47.1 KiB). The CSS grew by the `@font-face` rules and the type tokens only. A metric-matched Arial stand-in (`size-adjust` 107.4 percent) is used while it loads. Hindi and Telugu text still comes from the device fonts (Noto, Kohinoor, Nirmala).

## Dashboard endpoint and demo seed (5 Dec 2026)

Change request 26 in `docs/change-requests.md` (approved by the owner on 5 December 2026). Read only, no schema change. Windows are rolling (24 hours, 7 days, 90 days from the database clock). Money is integer paise, ages are seconds, a figure that cannot be computed is `null`, every list has at most 20 rows. Response models: `services/core/domain/dashboard.py`; queries: `services/core/db/repo/dashboard.py`.

| Route | Who | Example reply (shortened) |
|---|---|---|
| `GET /v1/dashboard` | manager | `{"role":"manager","manager":{"waiting":{"count":3,"oldest_seconds":840,"bands":{"under_5_min":1,"from_5_to_15_min":2,"over_15_min":0},"value_paise":1500000},"decided_24h":{"approved":1,"rejected":0},"median_decide_seconds_7d":210,"decisions_7d":6,"authorised_7d_paise":760000,"limit_paise":5000000,"team":[{"id":"T-31","name":"Asha","state":"waiting_on_manager","open_jobs":3,...}],"repeats":[{"serial_no":"LM-01","part_id":"FD-01","times":2,"last_work_order_id":"WO-4534",...}],"history":[{"work_order_id":"WO-4522","decision":"approved","note":"Approved","wait_seconds":180,...}]},"ops":null}` |
| `GET /v1/dashboard` | ops | `{"role":"ops","manager":null,"ops":{"jobs_by_state":{"open_pool":3,"waiting_on_manager":5,...,"total":35},"waiting_on_manager":{"count":5,"oldest_seconds":840,...},"erp":{"pending":2,"failed":1,"synced":29,"oldest_pending_seconds":180,"failures":[...]},"voice":{"open_sessions":4,"sessions_24h":18,"reconnects_24h":5,"reply_latency_24h":{"samples":66,"p50_ms":1972,"p90_ms":2362}},"pool":{"count":3,"oldest_seconds":86400},"technicians":[...],"stock_risk":[{"warehouse_id":"V-17","part_id":"PT-01","available":0,"status":"out",...}],"repeats":[...],"cancellations_7d":{"count":3,"released_paise":440000,"credit_notes":2,"credit_note_paise":440000},"value_by_client_30d":[...],"team_health":{"active":10,"invited":1,"disabled":1,...}}}` |
| `GET /v1/dashboard` | technician | `403 {"ok":false,"code":"FORBIDDEN",...}` |
| `GET /v1/auth/me` | any | technician adds `"manager_name":"Priya","van_warehouse_name":"Van 17","depot_warehouse_name":"Madhapur depot"`; manager adds `"team":[{"id":"T-17","name":"Ravi"}]`; Ops adds nothing |

Role rules, all tested on real Postgres: a manager's figures cover only technicians mapped to them (technicians with no manager are not counted, unlike `GET /v1/approvals`); Ops never gets a manager's note, a decision, a limit, or the money of one request (`waiting_paise` is `null` for Ops); a technician and a caller with no token are refused.

Definitions to show honestly in the UI:
- `stock_risk` lists stock that cannot serve the largest request one repair may make (`available` below `parts.max_qty`). It is not a reorder level, none is stored. `status` is `out` at zero, else `low`.
- `reconnects_24h` counts sessions that started within two minutes of the same technician's previous session closing.
- `reply_latency_24h` is the median and p90 of saved `latency.sample` rows, `null` with no samples. Cost per workflow is not measured (nothing writes `usage_meter`), so it is not offered.
- `value_by_client_30d.visit_cap_paise` is the client's limit per visit, not a monthly limit.
- `authorised_7d_paise` counts billable lines of authorisations this manager approved. Lines covered by contract are worth 0.

Demo data: `make reset-demo` and `make seed-staging` run `python -m services.core.db.seed`, which now loads the small fixture and then `services/core/db/seed_dashboard.py` (35 work orders in every state, two managers and six technicians, history over 70 days, 24 approvals, repeat repairs on DC-02 and LM-01, 3 cancellations, 37 ERP rows with 2 pending and 1 failed, 30 voice sessions with 4 open, 66 reply times, saved turns and agent action rows). Deterministic and safe to run twice. Tests and `seed.reset()` still load only the small fixture, so no existing test changed. Notes:
- Ops "Reset demo" and the stress buttons use `seed.reset()` and remove the history. Run `make reset-demo` (or the staging seed, owner only) to bring it back.
- The history is written directly with past timestamps, not through the workflows, because the workflows stamp "now". The pending and failed ERP rows are fake: a worker pointed at them would try to sync a payload with no body.
- Not seeded on purpose: `usage_meter` (would invent a cost), stored stress results, repeat history on VRF-02 beyond the single hero row (a second row would add a second R06 message to the hero script).
- Run `make test-integrity` for `tests/integrity/test_dashboard.py` and `test_seed_dashboard.py`.

## Flow audit, context diet and recordings (5 Dec 2026)

- **Flow audit:** `docs/transaction-flow.md` (state diagram, scenario table, causes A to C, measured delays). Tests: `tests/voice/test_transaction_flow_pg.py`, `tests/voice/test_unexpected_input.py`. Offline only; no live Gemini run has covered the new resume wording yet.
- **Context diet:** `docs/strategy/context-diet.md`. Offline tool: `python -m eval.context_diet [--trace CORE.log]` (throwaway Postgres, no Gemini). The headline saving rests on one complete live run and must be repeated before it is quoted.
- **Recordings:** `docs/recordings.md`, design only.
- **Agent name:** Vira, set in `apps/web/src/core/copy.ts`, `services/core/voice/prompt.py` and the new-job greeting in `services/core/voice/socket.py`.

## Technician flow follow-up (5 Dec 2026, review branch)

Prepared on `codex/technician-flow-audit` from `d319220`, pending owner merge and deployment.
The flow maps, root causes, code/test references and live-check list are in
`docs/technician-flow.md` (sections 1 to 7). That is the single detailed record for this audit.

Decisions: HTTP GET read dependencies use one REPEATABLE READ snapshot so a response cannot
mix pre-decision and post-decision draft facts. Mutations retain READ COMMITTED and existing
row-lock ordering. Ops totals inspect current exact decisions and unexpired windows; its
existing unfinished-draft aggregate includes approved drafts awaiting read-back, now explained
in the widget. First-open read-back is blocked until fresh actual speech, except for a live
approval of the exact awaited draft/version. The model must still interpret whether the
technician asked to continue after that speech. No frozen interface or browser protocol changed.

Checks use local throwaway Postgres databases, fake Gemini and fake ERP; no live calls, deploy,
staging seed or rehearsal-budget change. Combined results are recorded in the flow doc.

## Technician flow publication to main and staging (5 Dec 2026)

Owner-authorized merge and deployment completed: source `70f1dd8` is on main and origin;
Cloud Build `b0018e13-44ba-44da-baa6-819759c2bc1c` succeeded. Core, worker and web each serve
100 percent of traffic on their new Ready revisions. Source upload used an archive of tracked
files to exclude old session worktrees. No seed reset or production promotion was performed.

Post-merge check counts, service revisions, deployed smoke evidence and current staging
configuration are recorded once in `docs/technician-flow.md`, section 8. Real Gemini greetings,
resume, physical microphone controls and ERP delivery acceptance remain open.

## Technician voice and business workflow acceptance

Use the [technician flow acceptance protocol](technician-flow-acceptance.md) and save per-build
results in `eval/rehearsal/results/`. It includes setup, preconditions, exact test inputs,
authoritative state and screen assertions, cleanup and required evidence. Do not reset staging.
The execution record linked from `technician-flow.md` states which staging checks were actually
run and which remain blocked or not run. Each live socket must use the existing shared counter.
The default cap is 30; the owner authorized a task-specific total of 50 for the acceptance run
recorded there. Do not exceed the current owner-approved cap. The current staging ERP mode and
disabled delivery path block an actual ERPNext sync claim.

## End-to-end gap fixes on main (5 Dec 2026)

This is the current implementation and deployment status; earlier rehearsal defect lists in this
runbook describe the state at the time of those runs. O2 is fixed in code and deployed, but still
needs live Gemini verification.

- O2 adds a one-time reducer instruction after a cancellation tool turn ends without a confirmation
  window. It asks the model to call `prepare_confirmation` at the returned current version only if
  the proposal succeeded; failures and clarifications still go through their normal replies.
- The owner chose the no-manager-response path: after 30 minutes the voice session pauses, approval
  stays pending, and the technician sees a next step to check with the manager or office and resume.
  Ops can see the aged queue. No automatic escalation or decision is made.
- CR8 is implemented on main. Core calls the OIDC-protected Worker route before job-context
  and validation reads. The route refreshes the shared mirror. Rules use the lower of fresh ERP
  availability and local availability; a missing, stale or incomplete mirror during an ERP outage returns
  `STOCK_UNAVAILABLE`. The implementation adds no cloud resource.
- The earlier HANDOVER note that the font was not self-hosted was stale. Inter was already local.
- Deployed from `main` commit `3f716e1` to staging on 5 Dec 2026 with Cloud Build
  `cd987467-9d7a-4180-944f-4c72ea6f281d` (SUCCESS, 10m31s). Ready revisions at 100% traffic:
  web `fieldsure-web-staging-00013-p9p`, Core `fieldsure-core-staging-00019-xqb`, Worker
  `fieldsure-worker-staging-00018-nwp`. See the [deployment smoke record](../eval/rehearsal/results/staging-deploy-smoke-2026-12-05.md).
- Read-only smoke checks through the Web origin passed: page and auth config returned 200, demo
  technician login returned 200, job list returned 9 jobs, and job context returned 200 with 17
  stock rows. The job-context read exercised Core's OIDC-protected Worker refresh on configured
  fake ERP. Logout returned 200. Worker remains `ERP_MODE=fake` and `OUTBOX_POLLER_ENABLED=false`;
  no ERP delivery was attempted. No staging seed, promotion or live voice socket was used.
- Voice acceptance remains open. The shared rehearsal ledger could not be located in its
  documented directory; that directory currently contains only the ablation call ledger. The last
  rehearsal report recorded 38/50 sessions, and its cap approval applied only to that completed
  run. Locate the correct ledger and record a new run-specific cap approval before opening any
  post-deploy Gemini Live session. Do not claim full staging acceptance from the smoke checks.
- On 5 Dec 2026, the owner approved a new total cap of 50 sessions for targeted post-deploy checks.
  No sessions have been opened under this approval. First locate the shared rehearsal ledger and
  verify its count; do not treat the ablation ledger as the rehearsal counter.

## Ravi client-limit approval refusal (5 Dec 2026)

The later [Ravi investigation and deployment record](../eval/rehearsal/results/ravi-approval-2026-12-05.md)
supersedes the missing-ledger status above. It identifies why Priya had no request, records the
voice fixes on deployed source `9d8959e`, and links all targeted live attempts, including failures.
Use it for the current ledger count and acceptance limits. A failed request is not a pending
approval; do not bypass the client's preapproval limit or silently change the technician's quantity.

## Session continuity live acceptance, 6 December 2026

[Run evidence](../eval/rehearsal/results/session-resumption-live-2026-12-06.md) records local source `f80d153`, real Vertex/ADK with dedicated local ADK Postgres, attempts 49–54 under owner-approved total cap 54. Clean handle reuse, configuration fallback, rejected-handle fallback and uncertain-writer isolation were observed; first audio-answer completion is partial due to the harness stop condition. Managed storage separately preserved ID/state/history across service instances and was cleaned up. This is not staging deployment or physical microphone acceptance. The cap is exhausted; a future live run requires a separate approval.

The shared budget helper now requires an existing valid ledger and locks updates. Do not initialize a missing ledger in a harness. `eval/session_resumption_live.py` reserves each provider attempt in the platform model callback, including SDK reconnects/fallbacks; do not also charge the same attempt at voice-route entry. The default application model remains unchanged when no metering callback is supplied.

## Session continuity deployment, 6 December 2026

[Deployment record](session-continuity-deployment-2026-12-06.md): main merge `c399b8e`, final source `797efd1`, successful cached Cloud Build `525c0f44-3340-413d-b223-d15e0846723a`. Core `00030-cw4`, Worker `00029-d46`, Web `00024-84f`, all Ready at 100% traffic with the same image tag. Migration execution `fieldsure-migrate-staging-knkdw` succeeded through head 0010. No reseed; auth configuration, fake ERP and disabled delivery preserved. REST/role/asset smoke passed. No post-deploy live voice run: counter remains capped at 54. The initial full build passed tests but was cancelled to reconcile overlapping deployments; see the record for exact scope.

## Database connection pressure, 6 December 2026

The read-only staging audit found PostgreSQL `max_connections=25` and three superuser-reserved slots. Deployment now budgets Core at two instances (service and revision limits), Worker at one, two pooled connections per process and no overflow. Core adds one dedicated LISTEN connection per process: normal application allowance is eight connections. Plan additional room for old revision shutdown, Cloud SQL agents, administration, migrations and any production workload sharing this server. Cloud Run scaling limits are not an absolute instantaneous connection guarantee. Do not activate another environment at its full allowance without recomputing this budget.

`DB_POOL_TIMEOUT=5` bounds pool checkout waiting; DB connect timeout is five seconds. Pool saturation returns HTTP 503 with Retry-After, without retrying business mutations automatically. `DB_POOL_RECYCLE` replaces aged connections on checkout, not by an idle timer. Database sessions are labelled by Cloud Run service, and connection holds of two seconds or longer log a duration and pool status without SQL or credentials. Worker HTTP concurrency is two; Core remains 40 to accommodate long voice/SSE streams sharing short database operations.

Job reads authorize, release the connection, refresh stock, then reauthorize in a fresh consistent snapshot. Worker reads required parts, releases the connection before ERP I/O, and atomically publishes the result under sorted part advisory transaction locks. A database-clock start timestamp prevents late older responses replacing newer published stock and conservatively measures freshness from refresh start. Complete fresh mirror fallback remains under 60 seconds; an excessively slow refresh fails closed. Duplicate locked outbox tasks return a retry rather than waiting on the row; the original delivery retains its lock across ERP writes to preserve ordering and crash recovery. Local ADK database services use NullPool to avoid keeping an idle pool per voice conversation; staging uses managed ADK storage.

Visible-screen refresh intervals are spread over 45–60 seconds. Per-event SSE authorization still queries current permissions; its bounded queues and shared listener remain. Monitor fanout query load before increasing subscriber capacity. No permission cache, new pooler, paid infrastructure, schema migration or change to approval/confirmation/commit semantics is included.

Validation and serving revision evidence are recorded in [the connection rollout record](database-connection-rollout-2026-12-06.md). The earlier [audit](database-connection-audit-2026-12-06.md) is historical; its original five-plus-two-instance allowance predates these limits.

Follow-up after the first rollout: old idle sessions survived revision deletion briefly. Business connections now set PostgreSQL `idle_session_timeout=60000` and TCP keepalive probes; pre-ping replaces expired idle connections on the next request. This timeout does not terminate an open transaction. The dedicated LISTEN connection is labelled `<service>-events` and has the same 60-second server idle deadline. Its 20-second heartbeat retains a healthy listener; abandoned listeners expire too. Reconnect emits a resync hint because NOTIFY has no replay. Keepalives are best effort: Cloud SQL reported zero for the underlying socket setting, so cleanup relies on server idle expiry and heartbeats. A one-time cleanup terminated only three obsolete, idle staging sessions with no open transaction; current pools and the current listener were excluded.

## ERP adapter fixes (step 1, 6 Dec 2026)

Offline only: tests use `httpx` mock transports and the fake adapter. Nothing was written to a real ERP and staging still runs the fake adapter. Plan: `docs/erp-real-integration-plan.md`.

What changed (worker only, frozen files untouched):
- **Stock (F1).** `get_stock` reads `Bin.reserved_stock` (stock held by Stock Reservation Entries) into `StockLevel.reserved_qty`. `Bin.reserved_qty` (open Sales Order demand) is ignored. A Bin row without `reserved_stock` is refused, never read as zero. Core already clamps availability at zero (`validation.py`, `store.py`); a test covers reserved above actual.
- **Sales Order per work order (F2, option A).** `services/worker/erp/sales_order.py` adds an optional `ensure_sales_order` capability (outside the frozen `base.py`). The dispatcher calls it before reserving. It finds the order by the fixed event id `WORKORDER:<work order id>:sales_order`, or creates one submitted order (customer = work order client, `reserve_stock` off, one line per part, price from the draft, `ERP_COMPANY`). Later authorises raise a line or add a line through `update_child_qty_rate`; retries are safe because reservations of the same event are not counted twice. `reserve()` then reserves against that line and checks stock available (actual minus reserved_stock). A static `ERP_RESERVATION_BINDINGS_JSON` binding still wins when it exists (WO-4412 is unchanged) and no order is made for it.
- **Setup this needs.** A unique custom field `fieldsure_event_id` (Data) on Sales Order. `infra/erpnext/seed.py` adds it on the local site only. The live site gets it in step 2, by the owner.
- **Completion (F3).** Invoice and credit note take `ERP_COMPANY` and `ERP_COST_CENTER` (required) and `ERP_INCOME_ACCOUNT`, `ERP_DEBIT_TO` (optional, sent only when set); missing required values give `ErpRejected` before any request. The credit note is a return Sales Invoice (`is_return`, `return_against`) with one negative line (qty -1, rate = amount, exact string paise) and no hand-set total; it is refused above the original `grand_total` or on a return. `issue_stock` adds `sales_order` and `sales_order_item` to each Stock Entry line when the order line is known.
- **Id preflight (F5.3).** `python -m erp.live_gate ids --label <site>` (read-only, GET only) lists FieldSure ids missing from or extra in the ERP for Item, Customer, Serial No, Warehouse and Company. Exit 1 when any is missing.

Unverified against real ERPNext until the step 3 live gate:
1. Sales Order creation with `reserve_stock` off, and the `update_child_qty_rate` call (payload shape, allowed on a submitted order).
2. A Stock Reservation Entry against a created order line, and `Bin.reserved_stock` moving as expected.
3. `sales_order` and `sales_order_item` on Stock Entry lines consuming the reservation.
4. Return invoice from one negative line (rate with qty -1), tax and account defaults, and the `ERP_*` account names on the site.
5. Field names `reserved_stock` on Bin and a unique lookup by event id on Sales Order, Stock Entry and Sales Invoice.
6. A second credit note against the same invoice (the adapter checks only the original total).

## Live ERP step 3 gate (built 6 Dec 2026, not yet run)

Built offline in `erp/live_gate.py` (tests in `tests/erp/test_live_gate.py`, httpx mock transport and the fake adapter). It has not been run against any real ERP. Plan: `docs/erp-real-integration-plan.md`, step 3.

What it adds to the gate above: group `sales-order` (S1 to S4), group `completion` (C1 to C7), and the old checks as group `base` (A1 to E05). Every record carries an event id starting `LIVEGATE-<run id>`; the Sales Order's fixed id is `WORKORDER:LIVEGATE-<run id>-SO:sales_order` (and `-CO`), so cleanup matches that form too.

| Check | Meaning |
|---|---|
| S1, S2 | `ensure_sales_order` creates one Sales Order, `find_by_event_id` finds it, a second call makes no duplicate |
| S3, S4 | `Bin.reserved_stock` of RF-410A at V-17 rises by 200 g on reserve and returns after release |
| C1 | completion setup: order for 300 g and a 300 g reservation |
| C2 | stock issue (Material Issue linked to the order line) consumes the reservation: `reserved_stock` back to where it was |
| C3 | Sales Invoice submitted; the detail shows the grand total (above 960.00 means tax was added) |
| C4 | partial credit note (300.00) is a submitted return invoice with total -300.00, once, same ref on retry |
| C5 | a second credit note above what is left (1.00 above what is left) is refused and creates nothing |
| C6, C7 | lookup by event id works on Sales Order, Stock Entry and Sales Invoice; an unknown id finds nothing |
| CLEAN | cancel then delete in order credit note, invoice, stock entry, reservations, quotation, visit, Sales Order; then count of records with the prefix must be 0 |

Preflight role: the integration user (Stock User, Sales User, Accounts User, Maintenance User) is enough. The gate reads the custom field flags and the `reserved_qty` setting through `frappe.desk.form.load.getdoctype`, which those roles may call; it uses the Custom Field and Property Setter lists only when the key may read them. If a doctype's metadata is refused, P0 says which one (HTTP 403 means the key lacks read on that doctype).

Safety: the default is a dry run (GET only) that prints every record it would create and the cleanup. A cap of 20 records per run is checked on the plan and again between groups (the plan is 12). `--write` on any site other than localhost also needs `--i-have-owner-approval`, and `--label` must contain the site name (the first part of the host). The completion group refuses to start unless `ERP_COMPANY`, `ERP_COST_CENTER`, `ERP_INCOME_ACCOUNT` and `ERP_DEBIT_TO` are set. Do not run it without the owner.

Dry run (read-only), then the write run the owner approves:

```bash
set -a; . ./.env; set +a
export ERP_COMPANY=CoolServ ERP_COST_CENTER='Main - CS' ERP_INCOME_ACCOUNT='Service - CS' ERP_DEBIT_TO='Debtors - CS'
python -m erp.live_gate --target erpnext --label live-erpnext-fieldsure
python -m erp.live_gate --target erpnext --label live-erpnext-fieldsure --write --i-have-owner-approval --json step3.json
```

`--only base`, `--only sales-order` or `--only completion` runs one group. Run the write command twice: the plan says every check must pass twice.

Expected output ends with `[PASS] CLEAN: ... | removed 12, left 0` and `result: OK (... pass, 0 fail, 0 skipped)`.

How to read a failure:
- `[FAIL] S1 ... ErpRejected: ERPNext refused the request with 417` or 400: the Sales Order was refused. Check the `fieldsure_event_id` field on Sales Order, customer CL-01, items and the company.
- `[FAIL] C3 ... ErpRejected: ... refused ... 417` (or 400): the invoice was refused. With the site defaults this is how a missing GST template or a wrong account shows: the adapter only reports the status code. Open the ERP's Error Log (or retry the same invoice by hand in the desk) to read the message. If it asks for a tax template, GST category or place of supply, stop and give the result to the owner: tax setup is the owner's decision (plan, decision 5). If it names an account or cost center, check the four `ERP_*` values against the chart of accounts. C4 to C7 then do not run; CLEAN still runs.
- `[FAIL] C2 ... after issue N` where N is above the starting value: the stock issue did not consume the reservation, so ERPNext 16 needs another link or a different flow. Report it; do not change the adapter blindly.
- `[FAIL] S3` with the same before and after: `Bin.reserved_stock` did not move, so the reservation was not against a counted line.
- `[FAIL] C5 ... was accepted`: ERPNext allowed a credit above the invoice. The adapter only checks the original total, so this means a second return can over-credit; report it.
- `[FAIL] CLEAN ... still in the ERP`: remove the listed prefix by hand (cancel, then delete, dependants first) before any other run.
- `[FAIL] CAP`: the run would have created more than 20 records; nothing was created.

## ERP completion fixes C2 and C5 (offline, 6 Dec 2026)

Both come from the first live write run (plan section 8). Fixed in the adapter and tested offline only; **not yet re-run live**.

**C2, choice and reasoning.** A Material Issue linked to the Sales Order line left `Bin.reserved_stock` unchanged, so stock would be counted down twice. Option (1) was chosen over a Delivery Note: `issue_stock` first reduces the line's one active reservation by the issued quantity with the existing `release_quantity` (proven live by A3), then creates the Stock Entry. It lives inside the adapter, so the frozen interface, the dispatcher and the gate share one flow. Retry safety: the Stock Entry is looked up by its event id first (found means the release already happened); each release has the fixed event id `<issue event>:release:<line>` and is stamped on the reservation as `fieldsure_last_event_id`, so a retry after a lost reply, or after a refused issue, sees the stamp and releases nothing more. Anything unclear (no active reservation, more than one, or less held than issued) is refused with `ErpRejected`, never guessed. The Sales Order link on the Stock Entry lines stays; whether it does harm after the reservation is gone is unverified. A Delivery Note remains the fallback if the live re-run shows otherwise.

**C5.** `create_credit_note` now looks up its event id first (a retry returns the same record), then sums the submitted (docstatus 1) return invoices against the invoice, as exact paise from strings, and refuses an amount above original total minus those returns. Cancelled returns do not count.

**Gate changes.** ERPNext will not delete a cancelled Sales Invoice or Stock Entry. Cleanup now cancels them and stops; CLEAN passes when none is still submitted and every other doctype is gone, and it lists the cancelled ones left behind. The dry run warns that a write run of the completion group permanently adds 3 Sales Invoices and 1 Stock Entry per run; name it with `--only completion`. The C2 check now reads "reservation reduced, then stock issued".

## ERP delivery view (CR33)

Ops sees failed and stuck ERP deliveries and can retry a failed one. A failed outbox row blocks every later row of its work order, so this is the way to unblock it.

- List: `GET /v1/admin/erp-deliveries?status=failed|stuck|all&limit=`. Stuck means `PENDING` for over 10 minutes or with 5 or more attempts. The payload is never returned.
- Retry: `POST /v1/admin/erp-deliveries/{event_id}/retry`. Only a `FAILED` row. It becomes `PENDING` with 0 attempts, same event id, and the worker picks it up on its next sweep or task. `last_error` stays until the next attempt replaces it. Any other status gives 409 `ILLEGAL_STATE`, an unknown id 404. One `audit_log` row `erp.delivery_retry` (actor, event id, previous error cut to 300) also appears in the Ops Activity list.
- Dashboard: `ops.erp_failed` and `ops.erp_stuck` feed the Overview "Needs attention" items, which open the job. The Ops job side panel shows the error and a Retry button with a confirm step.
- No skip and no "mark synced", by design. If the cause is permanent, fix it in the ERP and retry; otherwise cancel through the normal workflow.
- Tests: `tests/integrity/test_erp_deliveries.py` (real Postgres), `apps/web/src/components/ops/ErpDeliveryPanel.test.tsx`, `OverviewTab.test.tsx`, `opsModel.test.ts`. Not run against a real ERP.

## ERP refused the reservation after commit (S1e)

Symptom: the technician sees "The office could not reserve the part", the agent says the same, and completion is refused. Ops sees a failed `authorise` delivery with the ERP error (Jobs tab, job side panel).

1. Read the error. Insufficient stock: add stock in ERPNext. Missing Sales Order line or item: fix it there.
2. Press Retry on the delivery. Same event id, so nothing is made twice.
3. Once it is delivered the job works as normal; the technician needs no action.
4. If the part cannot be supplied, the technician cancels it by voice and a manager approves. The cancellation reaches the ERP only after the failed authorisation is delivered (a failed row blocks later rows). There is no skip.

Tests: `tests/integrity/test_erp_refusal.py` (real Postgres), `tests/voice/test_resume_continuity.py`, `apps/web/src/components/tech/SavedView.test.tsx`. Not run against a real ERP or live Gemini.

## A refused authorisation and its cancellation (CR34 option B, 6 Dec 2026)

If the ERP permanently refuses an authorisation the row is `FAILED` and later rows wait. Ops fixes the cause in the ERP and uses Retry (CR33). If the part cannot be supplied, the technician cancels all lines by voice and the manager approves. That cancellation is then delivered with the note `nothing_in_erp` when the ERP holds no record of the authorisation. If the ERP holds part of it, or only some lines are cancelled, the cancellation keeps waiting: finish the retry or ask for a full cancellation. Rule: `services/worker/outbox/dispatcher.py`, tests: `tests/erp/test_refused_cancellation.py`.

## Staging end-to-end smoke (6 Dec 2026)

`python -m eval.staging_smoke --i-have-owner-approval` authorises and completes 800 g of R410A on WO-4412 as T-17 through the deployed staging core (tap confirm), then waits for both outbox rows to reach SYNCED on the real ERP. It needs no Gemini. It writes to the staging database and the ERP (a reservation, quotation, visits, a stock entry and a submitted invoice), so run it only with the owner's go-ahead. It reads the staging database URL from Secret Manager and needs this computer's address on the Cloud SQL authorised networks.

Result of the first run (6 Dec 2026, before S1e): authorise SYNCED in about 40 seconds, complete SYNCED, invoice line billed on the work order's Sales Order, completion visit "Fully Completed". Clean up afterwards with an admin ERP key: cancel the Sales Invoice and the Stock Entry (the stock returns), delete the two visits and the quotation, then `make seed-staging`. Cancelled invoices and stock entries stay in the ERP.

## Depot pick-up (S1c, CR35, 6 Dec 2026)

A part reserved at a depot reaches the van only when the technician confirms it: tap Collected on the job screen, or say it (voice tool `confirm_pickup`). One confirmation, no read-back. `POST /v1/jobs/{id}/pickup` is the tap route.

- **What the server does, in one transaction.** Depot `on_hand` and `reserved` go down, the van's go up, the reservation line moves to the van (`warehouse_id`) and `dispatched_qty` becomes the whole quantity, the job version goes up, one `pickup` outbox row (`<operation>:pickup`) is queued, with an audit row `pickup.confirmed` and an agent action.
- **What the worker does** (after the authorisation is SYNCED): reduce the depot Stock Reservation Entry to nothing, post one Material Transfer depot to van (`<event>:transfer`), then reserve the same quantity on the van against the same Sales Order line (`<event>:reservation:<n>`). Each step looks up its event id first, so a retry after a partial run finishes the rest and creates nothing twice.
- **Completion.** An uncollected depot part is refused with "Collect the part from the depot first". After pick-up the completion line is on the van, so the issue comes from the van and consumes the van reservation. The discrepancy rule still compares against what was reserved. Completion sets `dispatched_qty` back to 0 with `remaining_qty`.
- **Limits.** The whole line is collected, never part of it. A collected part cannot be cancelled (existing `dispatched_qty` rule). Returning a part to the depot is not built. A technician with no van gets a plain refusal; the office must set one up.
- **Live gate.** `python -m erp.live_gate --target erpnext --label <site> --only pickup` (dry run by default) checks T1 to T4: reservation exists, transfer moves the reservation (depot reserved stock falls, van rises), a second run duplicates nothing, the issue from the van consumes it. A write run adds 2 Stock Entries per run that are cancelled but never deletable. **Not run** against a real ERP: the owner approves live writes.
- **Not proved until the live gate runs.** That ERPNext accepts a reservation on a warehouse other than the one named on the Sales Order line, and that it lets the Material Transfer through once the depot reservation is reduced.
- Tests: `tests/integrity/test_s1c_pickup.py` (real Postgres), `tests/erp/test_s1c_transfer.py`, `tests/erp/test_live_gate.py`, `tests/voice/test_pickup_note.py`, `apps/web/src/components/tech/SavedView.test.tsx`.


## Job detail on a work order (S2, CR36, 6 Dec 2026)

A work order now carries a symptom, a site, a contact, a visit window and an SLA due time. Apply migration `0011_job_detail` (`make migrate`); jobs made before it keep working and show "No symptom recorded".

- Ops posts a job with a symptom (required, 5 to 500 characters) and optional site, contact and window. Ops edits them later with "Edit details" on an open or authorised job. The edit is version fenced on `details_version`: a stale form gets 409 and must be reloaded.
- Editing details never changes `work_orders.version`, a draft, an approval or a confirmation window. The audit row `work_order.details_edit` lists field names only.
- SLA due time is computed, not stored: `created_at` plus 4 h (urgent), 8 h (high), 24 h (normal), 72 h (low). The table is `SLA_HOURS` in `services/core/domain/job_detail.py`.
- The contact phone is shown to the assigned technician (tap to call), managers and Ops. It is never sent to the voice agent, the audit log, events, the outbox or the service report. Pool jobs show no contact until claimed.
- The agent reads the symptom and site in the job context. It has no new tool and no way to change them.

Tests: `tests/unit/test_job_detail.py`, `tests/integrity/test_job_detail.py` (real Postgres), `tests/voice/test_resume_continuity.py`, `apps/web` (`JobInfo`, `HomeView`, `Ops`, `Manager` tests). Not run against live Gemini or a real ERP.

## Job timeline (S6, CR38)

- `GET /v1/jobs/{wo}/timeline?audience=internal|customer&limit=` is read only and built from existing tables; it cannot change anything.
- If a delivery looks wrong in the timeline, the Ops ERP delivery view (CR33) is still the place to retry.
- Tests: `tests/unit/test_timeline.py`, `tests/integrity/test_job_timeline.py` (real Postgres), web `JobTimeline.test.tsx`. Not run against a deployed staging.
## Procurement parts (S1b, CR37, 6 Dec 2026)

Apply migration `0012_procurement` (`make migrate`). Settings, all optional environment variables on Core:

- `PROCUREMENT_COST_LIMIT_PAISE` (default 500000, Rs 5,000, **provisional**): a draft whose parts to order cost the company more than this needs a manager (rule R12). Below it the cost is information only.
- `PROCUREMENT_DEFAULT_LEAD_DAYS_MIN` and `_MAX` (default 2 and 3): the range spoken when a part has no lead time of its own and the ERP gives none. A per-part range is `parts.lead_time_days_min` and `_max`; the cost to the company is `parts.purchase_cost_paise` (when empty the customer price is used).

ERP side: Material Request needs the custom field `fieldsure_event_id` (unique, like the other doctypes) before the worker can raise requests; the item must be a purchase item. The worker reconcile runs every 60 seconds and reads `per_ordered`, `per_received` and `status` of each open request and the Item `lead_time_days`.

Live gate: `python erp/live_gate.py ... --only procurement` is a dry run unless `--write` is passed (the owner approves live writes). It creates one Material Request, looks it up twice, reads it and cancels it; cleanup deletes it. A site without the field fails check M1 by name and does not break the other groups.

If a part arrived but the ERP shows nothing: Ops opens the job and taps Mark received. A failed `procurement` delivery shows in the ERP deliveries panel with Retry like any other.

Tests: `tests/unit/test_procurement.py`, `tests/integrity/test_s1b_procurement.py` (real Postgres), `tests/erp/test_s1b_procurement.py`, `tests/voice/test_waiting_note.py`, `apps/web` (`PartsToOrder`, `SavedWaiting`, `techStage`). Not run against a real ERP or live Gemini.



## One part from several sources (S1d, CR39, 6 Dec 2026)

No new setting, migration or command. The server splits a needed quantity van first, then depot, then procurement. To see it: `make db-up`, `make reset-demo`, set van stock of `PT-01` to 2 (`V-17` has 0 by default), and as `T-17` ask for 4 pressure transducers. The draft has three lines (van 2, Madhapur depot 1, procurement 1) and the read-back says it.

```bash
FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://fieldsure:fieldsure@localhost:5432/postgres PYTHONPATH=. .venv/bin/python -m pytest tests/integrity/test_s1d_split.py tests/unit/test_split.py tests/unit/test_split_rules.py
```
Measured 6 Dec 2026: 15 integrity and 33 unit tests pass; the real ERPNext path is not run.
## Invoice mode, GST and payment status (S5, CR41, 6 Dec 2026)

Settings (environment, per deployment):

| Variable | Default | Meaning |
|---|---|---|
| `INVOICE_MODE` | `finance_review` | `finance_review` creates the Sales Invoice as a draft and Ops submits it; `auto` submits at completion. An unknown value means `finance_review`. Read by Core when the completion is committed and fixed in the outbox row |
| `GST_RATE_BP` | `1800` | GST in basis points (18 percent), 0 to 2800. One tax line on the whole invoice, `(subtotal * rate + 5000) // 10000` |
| `ERP_GST_ACCOUNT` | none | The ERP tax account the tax row posts to (worker). Without it an invoice with tax is refused, not guessed |

Run it:
- Apply the migration (`make migrate`), set `ERP_GST_ACCOUNT` on the worker, keep `INVOICE_MODE` unset for finance review.
- Ops opens the Jobs tab: "Invoices to review" lists the drafts with the GST line and GSTIN. Submit queues an `invoice_submit` outbox row; the worker submits the draft in the ERP. "Client tax details" sets a client's GSTIN (15 characters, format only) and place of supply for invoices made after the save.
- The worker reads each unpaid invoice every 60 seconds and keeps the state (draft, invoiced, paid, overdue). Nothing else writes it.
- Live gate dry run, which writes nothing: `python -m erp.live_gate --target erpnext --label <site> --only invoice-review`. A write run (owner only, adds one permanent cancelled Sales Invoice) needs `--write`, `ERP_GST_ACCOUNT` and the owner's approval. It has not been run.

Checked in tests only (fake adapter and a mocked ERPNext): the draft, the Actual tax row, submit and replay, the status read. Not checked against a real ERPNext: the India Compliance fields (`billing_address_gstin`, `customer_gstin`, `place_of_supply`) and submit by PUT of docstatus 1.

## Service report (S4, CR40, 6 Dec 2026)

Apply migration `0013_service_report` (`make migrate`; the number is final only at merge, S1d and S5 may also add a revision). Settings on Core, both optional:

- `REPORT_PHOTO_BUCKET`: name of the private bucket. Unset means photo upload is off (409 "Photo storage is not set up"); notes, sign-off and links work without it. The bucket is **not created**: `infra/gcp/setup-photos.sh <staging|prod>` is for the owner to run (it makes the bucket, grants Core object access and the right to sign links as itself, and prints the variable). Then deploy Core with the variable.
- `REPORT_PHOTO_RETENTION_MONTHS` (default 12, provisional): sets `retain_until` on each new photo. Existing photos keep the date they got.

Customer link: Ops opens the job, chooses the hours and presses Make a link. The page shows the address once. A lost link cannot be read back (only its hash is stored): withdraw it and make a new one. The customer address is `<web address>/r/<token>`; add `?lang=hi-en` or `?lang=te-en` for the other words. Withdrawing a link works at once.

Purge by hand (nothing runs it): in a Python shell with `DATABASE_URL` and the bucket variable set,

```
from services.core.db.engine import make_engine
from services.core.platform.gcp.photos import make_photo_store
from services.core.workflows.service_report import purge_expired
with make_engine(DATABASE_URL).begin() as conn:
    print(purge_expired(conn, make_photo_store()))
```

It deletes the object of each photo past `retain_until`, marks the row `purged_at` (the row stays as the record) and writes an audit row `service_report.photo_purged`. Run it only after the owner confirms the retention.

Tests: `tests/unit/test_service_report.py`, `tests/integrity/test_service_report.py` (real Postgres, in-memory photo store), web `ReportEditor.test.tsx`, `ReportViews.test.tsx`, `ReportPrint.test.tsx`. Not verified: the Google adapter (signed links through the service account) and the bucket script, because nothing was created or run in the cloud.
