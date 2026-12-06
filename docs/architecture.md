# FieldSure: final architecture and implementation decisions

Status: final for the build, 3 Dec 2026. Read this after `docs/HANDOVER.md`. Where this file and `docs/design.md` differ on stack or implementation, this file wins. The spec still wins on safety and data. Frozen interfaces are untouched by everything here.

## 1. Decisions at a glance

| Area | Decision |
|---|---|
| Voice agent | Google ADK, one `LlmAgent` in `run_live`, model `gemini-3.8-live` in asia-south1 |
| Versions | `google-adk==2.15.1`, `google-genai==2.34.0`, pinned together |
| Flow control | Domain state machine in Postgres. No ADK graph, sub-agents or `transfer_to_agent` on the voice path |
| Tool safety | `before_tool_callback` gates every call by state, injects context, checks fences |
| Agent state (history, transcripts) | Agent Engine Sessions, wrapped in a fail-open `BufferedSessionService` |
| Business and safety state | Postgres only (drafts, versions, hashes, approvals, windows, epoch, inventory, receipts, outbox, audit) |
| Hosting | Cloud Run (core, worker, web), Cloud SQL, Cloud Tasks, Cloud Build. Not Agent Engine runtime |
| ERP | Outbox, then worker, then `erp/base.py` adapter over ERPNext REST. No MCP on the write path |
| Screens | React and Vite, SSE from `events.py`. AG-UI is an optional adapter |
| Extra agents | Report Writer (ADK `SequentialAgent`, exposed over A2A) is optional, after M3 |
| Tests | Reducer tests with a fake Live source, real Postgres for the save path, audio replay harness, smoke test |

Why one agent and a server state machine: the spec needs fences checked at the mutation boundary, corrections after approval, approvals from a different person, and reconnects that close open windows. A model-driven flow cannot guarantee that, and an ADK graph would keep a second copy of the state. The model handles language. The server handles the process.

## 2. System view

```
Browser (/tech)                 fieldsure-core (Cloud Run)                      Google
 mic -> AudioWorklet --WS--> [Voice gateway] --run_live--> ADK Runner --WSS--> Gemini Live
 speaker <- playback <--WS--      |  ^  reducer + fences        |  tools
                                  v  |                          v
 /manager /ops  <--SSE-- [Event bus: LISTEN/NOTIFY]       [Tool wrappers] -> [Domain: state machine,
                                  ^                              |            rules R01-R11, hash, commit]
                                  |                              v
                                  +------------------------ Postgres (Cloud SQL)
                                                             |  outbox row in the commit transaction
                                                             v
                                         Cloud Tasks -> fieldsure-worker -> ERP adapter -> ERPNext
 ADK session log: Agent Engine Sessions (asia-south1), written in the background
```

## 3. Components

| Component | Where | Job |
|---|---|---|
| Voice gateway | `services/core/voice` | One Live session per technician. Relays audio, runs the session reducer, injects server events, enforces fences |
| Live adapter | `services/core/voice` | Thin `LiveModelAdapter` interface. One implementation: ADK |
| Tool wrappers | `services/core/voice` | Eleven functions from `contracts.py`. The model supplies only domain arguments and `expected_version` |
| Domain | `services/core/domain` | Pure logic: phase and gate, rules (patching, pricing, part matching), canonical hash, contracts. No database, web or Google imports |
| Understanding | `services/core/understanding` | Number words, digits, fractions, unit aliases, part aliases, embedding suggestions |
| Workflows | `services/core/workflows` | The use cases and the tools: job context, resolve part, patch draft, read views (M2 adds approval, confirmation, commit) |
| Event bus | `services/core/db/repo/bus.py` | Postgres NOTIFY on commit and the LISTEN loop for SSE and for the gateway |
| Worker | `services/worker` | Outbox dispatch, ERP sync, reports, reconciliation |
| Web | `apps/web` | `/tech`, `/manager`, `/ops` |

### 3a. Code layout and rules (built, Core M1)

```
services/core/
  app/         HTTP only: main, lifespan, deps, auth, events_sse, routes/ (one module per resource)
  workflows/   use cases: jobs, parts, drafts, views, and tools (the one import for the voice layer)
  db/          engine, tables.py, seed, Alembic migrations, schema.sql (frozen v1 baseline)
    repo/      SQL repositories: store (reads, locks), sessions (live sessions, fences), audit, bus
  domain/      pure logic, no database, web or Google imports
    contracts.py events.py     frozen interfaces
    vocab.py results.py        enums and result models
    state/                     phase, gate (which tool is legal when), fences
    rules/                     patching, pricing, part matching (R01 to R11 grow here)
  voice/ understanding/        Voice agent
tests/
  unit/        no database, no network
  integrity/   real Postgres: one file per feature, shared helpers.py and conftest.py
```

Rules the code follows, each checked by a test:
1. Dependencies point down: `app` calls `workflows`; `workflows` use `db` and `domain`; `db` uses `domain`; `domain` imports nothing from the others. `tests/unit/test_architecture.py` reads the imports.
2. No bare SQL. Queries are SQLAlchemy Core against `db/tables.py`, with row locks and `returning`. Raw SQL is allowed only in migrations and the seed's TRUNCATE. `tests/unit/test_no_bare_sql.py` scans for it, and `tests/integrity/test_tables_match_database.py` keeps `tables.py` equal to the migrated database.
3. Routes are read only and thin. A change to a draft goes through a tool, never through REST. `tests/unit/test_routes_match_api_doc.py` keeps the routes and `docs/api.md` equal.
4. Statuses and roles are enums in `vocab`, not loose strings.
5. Every rejection is a `ToolError` with a code from `ErrorCode`. A call is rejected, never fixed up.
6. Every pure function has unit tests. Every business rule has a positive and a negative test, and the save path runs on real Postgres.
7. `make lint` runs ruff (errors, import order, likely bugs, simpler code) and mypy. CI runs both.

## 4. Voice gateway

**Per technician connection, four async tasks:**
1. Browser socket in: PCM into `LiveRequestQueue.send_realtime`. Control messages: `ptt_start` and `ptt_stop` map to `send_activity_start` and `send_activity_end`; `playback_done` goes to the confirmation service; `tap_confirm` calls the confirm endpoint; `interrupt` triggers a flush.
2. Reader: loops over `run_live` events. Audio goes to the browser. `voice_activity` start and `interrupted` advance the turn generation first, then the browser is told to flush playback. Transcripts go to the confirmation matcher.
3. Event pump: listens for domain events and injects short `[system] ...` text turns with `send_content`. It waits until the model's turn is complete, so it never talks over the technician.
4. Watchdog: silence timeout (2 minutes), daily cost cap, `go_away` handling.

**Session reducer.** The gateway core is one pure function, `on_event(state, event) -> (state, actions)`. Events are ADK events, browser messages, domain events and timers. Actions are send audio, flush, inject text, arm or close a window, reject a tool call. A thin executor applies the actions. This is what makes the many edge cases testable without Gemini.

**ADK configuration:**
- `run_live(user_id=..., session_id=..., live_request_queue=..., run_config=...)`. The `session=` form is deprecated.
- `RunConfig`: audio responses, input and output transcription on, session resumption on, context window compression on.
- Push-to-talk: `realtime_input_config` with automatic activity detection disabled. This is set when the Live session starts, so switching between always-listening and push-to-talk is treated as a new session epoch (assumption, to test).
- Start the Live connection and `create_session` in parallel. `create_session` on Agent Engine took about 1.6 s.

**Live connection limits.** A connection lasts about 10 minutes. The gateway renews it only at safe moments (after a turn completes, never during read-back or confirmation) so a renewal cannot close a confirmation window. A `go_away` notice during confirmation is handled by finishing the window first when time allows, and otherwise failing closed to tap.

**Reconnect (CR32).** New safety epoch, open windows closed, persistent job conversation retained. A healthy drained connection reuses its ADK session ID and compatible provider handle. Uncertain old writers get a linked separate ADK generation. Without a usable handle, the runner receives only a bounded labelled text view of ADK history, never historical tools, media or confirmation input. A compact current business checkpoint repairs state uncertainty; Postgres remains authority. See [implementation and evidence](session-registry-implementation.md).

## 5. Tool layer and gating

- Tools are thin functions that call `domain/`. Context (actor, tenant, job, session epoch, turn generation) is added by `before_tool_callback` from server state. The model never supplies it.
- The callback asks `domain.gate(state, tool)` whether the tool is legal now. If not, it returns `STALE_*` or a state error and the tool does not run. The model reads the error and recovers. The server never fixes up a stale call.
- The domain function re-checks the fences inside its transaction, so a call that started under an older generation is rejected at the mutation.
- Every tool reply includes the legal next actions, so the model does not have to remember the process.

Initial gate table (Core owns it, the tests define the final version):

| Tool | Allowed in states |
|---|---|
| `get_job_context`, `get_operation_status` | any |
| `validate_draft`, `choose_option` | DRAFTING |
| `resolve_part` | IDLE, DRAFTING, AWAITING_APPROVAL, APPROVED, READING_BACK, AWAITING_CONFIRMATION |
| `apply_draft_patch` | IDLE (creates a draft), DRAFTING, AWAITING_APPROVAL, APPROVED, READING_BACK, AWAITING_CONFIRMATION (a material patch supersedes approvals and windows) |
| `request_approval` | DRAFTING, AWAITING_APPROVAL (a repeat is idempotent) |
| `prepare_confirmation` | DRAFTING (no approval needed), APPROVED, READING_BACK or AWAITING_CONFIRMATION (a new window replaces the old one: the read-back retry) |
| `propose_cancellation`, `propose_completion`, `propose_credit_note` | IDLE, or after COMMITTED (each starts a new draft of its own kind) |

Phases: IDLE, DRAFTING, AWAITING_APPROVAL, APPROVED, READING_BACK, AWAITING_CONFIRMATION, COMMITTED, CLOSED. The phase is derived from the draft, its approvals and its confirmations (`domain/phase.py`), not stored. Validation is a recompute, so it has no phase of its own. Commit holds the row locks, so there is no stored COMMITTING phase. There is no commit tool. The built version of this table is `domain/gate.py`.

## 5a. Money and the hash

The server prices every draft line when it is patched: coverage (covered, excluded or unknown), who pays, rate and amount, all from the database. Anything the model sends for those fields is overwritten. A part the contract does not list counts as unknown and is charged until a rule escalates it. An expired contract covers nothing. The canonical hash covers the parts, quantities, source, coverage, rate and amount of every line, the contract id and the rules version. A rate or contract change after approval therefore changes the hash, and the approval stops matching (spec test T19). Amounts are integer paise.

## 6. Confirmation flow

1. `prepare_confirmation` checks approvals and creates an unarmed window bound to (draft, version, hash, actor, session epoch, turn generation, nonce). The server writes the read-back text.
2. The model speaks the read-back. The browser reports `playback_done`. The gateway checks the critical fields (SKU names, quantities, amounts, operation) in the output transcript. If playback was interrupted or a field is wrong, the window does not arm. One retry, then tap.
3. The window arms for 30 s at the next fresh utterance. One complete input transcript matching an approved phrase ("haan confirm", "avunu confirm", "yes confirm") with no negation is accepted. Number words and digits are both accepted, because transcripts turn "teen" into "3".
4. The server writes the confirmation and commits. The confirmation is consumed inside the commit transaction. Push-to-talk and tap are the fallbacks.

## 7. State ownership

| State | Where | Authority |
|---|---|---|
| Drafts, versions, hash, approvals, confirmation windows, session epoch, inventory, reservations, receipts, outbox, audit | Postgres | Only source of truth. Checked at commit under the lock order |
| Live session, epoch and turn generation | Postgres table `live_sessions`, checked with a shared row lock at every mutation | Fence |
| Transcripts, tool calls, voice activity timing, usage | Agent Engine Sessions | Log only |
| ADK session state dictionary | Agent Engine Sessions or dedicated local ADK Postgres | Server-owned identity and current business projection; never transaction authority |
| Reducer working state | Memory | Rebuilt from Postgres on reconnect |

Instances stay stateless. Cloud Run session affinity is best effort, so a reconnect can land anywhere. One active Live session per technician is enforced in Postgres by a partial unique index. Lock order everywhere: live session, work order, draft, inventory, confirmation.

## 8. Agent session store

- One empty Agent Engine instance: `fieldsure-sessions`, id `6461513177090752512`, project `vaani-field-copilot-2026`, asia-south1. It holds only synthetic test sessions today.
- `FIELDSURE_AGENT_ENGINE_ID` chooses the managed store; `FIELDSURE_ADK_DATABASE_URL` chooses DatabaseSessionService on a dedicated Postgres database. They are mutually exclusive. Neither means event-loop-local disposable memory, shared across reconnects in that process only.
- Always wrap the managed store in `BufferedSessionService`. Measured from a laptop: unwrapped it delayed the barge-in `interrupted` event from 0.17 s to 0.67 s; wrapped it is 0.17 s.
- Add our own thin class around the buffered service that catches `SessionPersistenceError`, logs it and carries on, so a failed log write never ends a voice turn. Call `flush_session` when a session ends. Test it with a fake store that fails.
- Events we append ourselves (for example injected server events) must set `invocation_id`, which Agent Engine requires.
- Cost: about one cent for the weekend (about 44k event writes at $0.085 per million, about 22 MB at $0.30 per GiB-month). Quotas: 500 session writes and 1,000 event appends per minute per region.

## 9. ERP and worker

- The commit writes an outbox row in the same transaction. Delivery is by Cloud Tasks to `/tasks/sync` with OIDC, through a `JobQueue` interface (Cloud Tasks implementation, poller fallback).
- The worker calls `erp/base.py`. Each create looks up by `fieldsure_event_id` first. ERPNext is reached through `httpx`. A fake adapter is used in all unit tests.
- No MCP on the write path. The model never reaches an ERP write. Community ERPNext MCP servers are not used. A read-only MCP server over `get_stock` and `find_by_event_id` is optional, for ops tooling only, and never given to the voice agent.
- Report Writer (optional, after M3): built from the saved receipt with `gemini-3.8-flash` through the `global` location, as an ADK `SequentialAgent`, exposed with `to_a2a`. It lives inside the existing worker, so it adds no service and no cost.

## 10. Screens and events

- React and Vite with AudioWorklet. Microphone constraints: `noiseSuppression`, `echoCancellation` and `autoGainControl` on. A small client-side voice detector flushes playback at once on barge-in.
- Screens read SSE from `GET /v1/events` using the names in `events.py`. Manager approval is a plain authenticated `POST /v1/drafts/{id}/approve` bound to (version, hash). No AG-UI interrupt or model message can approve anything.
- AG-UI is an optional adapter that projects the same events for React. Build it only after M2.

## 11. Security and identity

- **Enterprise Invite + Google Sign-In**: no open self-signup. Ops provisions accounts (`name`, `email`, `role`, `phone`, role profile) with `status='invited'`. On first Google Sign-In (`POST /v1/auth/google`), Core verifies the Google ID token (`aud` + `email_verified=true`) via an auth adapter under `services/core/platform/gcp/`, matches normalized `lower(email)`, binds `google_sub` in `auth_identities`, and flips `status` to `'active'`. Unknown or `'disabled'` emails receive `403`.
- **Bootstrap & Demo**: `BOOTSTRAP_OPS_EMAILS` (e.g. `ops.owner@example.com`) provisions initial `ops` accounts on first Google Sign-In. `POST /v1/auth/demo` is gated behind `DEMO_LOGIN_ENABLED=true` (local/demo only, never enabled in prod).
- **Schema structure**:
  - `organizations` (`id`, `name`, `slug`, `allowed_domains`, `status`, `created_at`; seeded with `ORG-DEFAULT` / `CoolServ`).
  - `users` (core actor table keeping existing FK references: `id`, `org_id`, `email` unique lower, `name`, `phone`, `role`, `status`, `language`, `invited_by`, `created_at`, `last_login_at`).
  - `auth_identities` (`id`, `user_id`, `provider` `google|demo`, `provider_sub`, `email_verified`, `created_at`; unique on `(provider, provider_sub)`).
  - `refresh_sessions` (`id`, `user_id`, `token_hash` SHA-256, `expires_at`, `revoked_at`, `created_at`).
  - `technician_profiles` (`user_id` PK, `van_warehouse_id`, `depot_warehouse_id`, `preferred_language`, `default_tech_cap_paise`, `employee_code`, `territory`).
  - `manager_profiles` (`user_id` PK, `approval_limit_paise`, `region`, `notify_email`).
- **Session persistence & JWT**: PyJWT HS256 (signing keys under 32 bytes refused). Browsers keep a 15-minute access JWT in memory (sent in `Authorization` header; web SSE uses `fetch`, not `EventSource`) plus an `HttpOnly; SameSite=Lax` refresh cookie (`POST /v1/auth/refresh`, `POST /v1/auth/logout`). Disabling a user revokes all their `refresh_sessions` rows.
- **Strict Segregation of Duties**: `technician` only accesses `/tech` and `PATCH /v1/me/preferences` (`preferred_language`/`language`, `phone`); `manager` only accesses `/manager`; `ops` only accesses `/ops` (user management, work-order assignment, stock, reports, demo reset) and never views `/manager` or approves repairs.
- **Account lifecycle guardrails**: while `invited`, Ops can edit the email or delete the invite; once `active`, email cannot be swapped to preserve `audit_log` history (Ops disables the user and invites a replacement).
- Service accounts only: `fieldsure-core`, `fieldsure-worker`, `fieldsure-tasks-invoker`. Gemini through Application Default Credentials. No API keys, no secrets in the repo, synthetic data only.
- The worker accepts only Cloud Tasks OIDC tokens.

## 11a. Work order dispatch, self-claim and manager mapping

- **Keep dispatch in `fieldsure-core`** (`services/core/workflows/dispatch.py` and `services/core/app/routes/dispatch.py`) so work orders, drafts, confirmation windows and technician profiles lock in one Postgres transaction.
- **Hybrid assignment**: Ops posts work orders (`POST /v1/admin/work-orders` with `idempotency_key`) either directly to a technician or to the **open dispatch pool** (`assigned_to IS NULL`). Unclaimed jobs are read-only previews (`GET /v1/jobs/available`); a technician must atomically claim one (`POST /v1/jobs/{wo}/claim`) before opening a voice session or draft.
- **Version-fenced reassignment**: `POST /v1/admin/work-orders/{wo}/assign` requires `expected_version`, refuses `completed`/`cancelled`/`authorised`/`completion_review` work orders, and refuses active drafts unless `supersede_draft=true` (which atomically supersedes the open draft, closes confirmation windows and emits `work_order.assigned`).
- **Manager-to-technician hierarchy**: `technician_profiles.manager_id` routes `GET /v1/approvals` and `POST /v1/drafts/{id}/approve` to that technician's reporting manager (with `NULL` fallback for unmapped technicians) and enforces `manager_profiles.approval_limit_paise`. `GET /v1/approvals` is restricted to `Role.MANAGER`.
- **Voice continuity & state-aware opening**: `work_order_turns` (migration `0007`) persists finished `InputTranscript` / `OutputTranscript` turns per work order (fail-open). `resume_summary` branches on `work_order.status` and `phase`, supplies language-specific examples (fixing `te-en` Hindi drift), and injects the last 8 saved turns. `GET /v1/jobs/{wo}/turns` exposes recent turns to `/tech`.

## 12. Scale and limits

| Limit | Value | Our need |
|---|---|---|
| Gemini Live concurrent sessions | 1,000 per project on pay-as-you-go (documented for Vertex; newest Live model not confirmed, check the project quota page) | about 10 |
| Cloud Run WebSocket timeout | up to 60 minutes | Live renewals every 10 minutes |
| Agent Engine Sessions | 500 writes and 1,000 appends per minute per region | far below |
| Cloud SQL connections | small on the micro tier | one pool per instance, one LISTEN connection per instance, not per browser |
| Gemini cost per session | estimate $0.08 to $0.10 | measured by the cost meter from `usage_metadata` |

To show scale to judges: run about 20 concurrent fake-audio sessions on staging under a cost cap and report sessions per instance, p95 decision time and cost per request.

## 13. Testing

1. Unit: the session reducer driven by scripted event sequences, the normaliser, rules, hash, read-back, the gate table. No Gemini, no network.
2. Fake Live source: replays barge-in, late transcript, `go_away`, duplicate injection, disconnect during commit.
3. Integrity: T01 to T28 on real Postgres, no mocked locks.
4. Replay harness: synthetic clips committed to the repo (the `say` command is not available on Linux CI), plus real recordings and the noise matrix for evidence. The harness uses the in-memory session store.
5. Smoke: scripted hero flow on staging, ends with ERPNext records.

## 14. Evidence so far (3 Dec 2026, laptop to Mumbai, TTS voices)

- Hindi and Telugu input transcribed and answered. Telugu "2 1/2 kg" captured.
- Barge-in: `interrupted` about 0.17 s after the correction began; the correction was applied.
- Push-to-talk with manual activity worked.
- A stale tool call was blocked by the callback and the model retried with the current version.
- A server text turn got a spoken reply.
- Not yet checked: Python 3.12 (tests ran on 3.13), real accents and noise, forced reconnect, Cloud Run latency, Cloud SQL.

## 15. Build order

1. Voice, first task: re-run the probe on Python 3.12, then the remaining checks (reconnect, mode switch, `voice_activity` boundary).
2. Core (M1): migrations and seed, state machine and gate table, `get_job_context`, `resolve_part`, `apply_draft_patch`, SSE.
3. Worker (M1): fake ERP, ERPNext `get_stock`, stock mirror, Cloud Build.
4. Web (M1): `/tech` with mic and live draft, `/ops` trace.
5. M2 and M3 as in `docs/milestones.md`.
6. Optional, after M3: Report Writer over A2A, AG-UI adapter, read-only MCP.

Scope tiers: must is M1 to M3, should is M4, could is the optional items above.

## 16. What this replaces

- Frontend: React and Vite, not the spec's Next.js.
- Downstream system: ERPNext, not the spec's mock FSM.
- Services: `services/core` and `services/worker`, not `services/gateway`.
- SSE names: `events.py`, not the spec's `voice.patch` and `sync.state`.
- Tools: eleven, not nine (`propose_completion` and `propose_credit_note` added).
- Live SDK: ADK on top of `google-genai`, not `google-genai` alone.

## 17. Still needed from the owner

- Confirm the submission deadline and the judging rubric on the hackathon page.
- Start the Frappe Cloud ERPNext trial.
- Record Hindi and Telugu clips from 1 to 3 people.
- Approve creating Cloud SQL when M1 needs it (about $8 to $10 a month while running).

## 18. M2 contract: approval, confirmation and commit

Status: written before the rule code (Core M2, 3 Dec 2026), so Voice, Worker and Web can build against it. Owner approved change requests 11, 12 and 13 on 3 Dec 2026; the REST routes, FORBIDDEN code and migration 0003 now implement them. Where this section and the code differ later, fix the section in the same commit.

Words used below: the **envelope** is what every event already carries (`event`, `work_order_id`, `draft_id`, `version`, `correlation_id`, `ts`). **Data** fields are merged flat next to the envelope by `bus.publish`, so no data field may reuse an envelope name. An event is sent when its transaction commits, so a rolled-back change sends nothing. Every payload stays under the 7,500 byte limit: ids and short strings, never bodies.

### 18.1 Event payloads

| Event | Data fields |
|---|---|
| `rules.evaluated` | `stage` (`validate` or `commit`), `ok` (no blocking finding), `needs_manager`, `hash`, `total_paise`, `findings` (list of `{rule, severity, code, message, options}`, the `Finding` model), `caps` (`{tech_cap_paise, client_cap_paise, committed_paise}`; `committed_paise` is the customer charge already committed for this visit) |
| `approval.requested` | `hash`, `total_paise`, `technician_id`, `reasons` (the `warn` findings that need a manager: `{rule, code, message}`) |
| `approval.decided` | `decision` (`approved` or `rejected`), `reason` (the manager's note, empty if none), `manager_id`, `hash` |
| `approval.superseded` | `count` (already built) |
| `confirmation.window` | `state` is `opened`, `armed`, `closed` or `accepted`, plus the fields below |
| `commit.done` | `receipt_id`, `outcome`, `sync`, `total_paise` |
| `commit.rejected` | `code` (an `ErrorCode`), `message`, `source` (`voice`, `tap` or `push_to_talk`) |

`confirmation.window` by state:

| State | Extra fields | When |
|---|---|---|
| `opened` | `nonce`, `critical`, `readback_text`, `expires_at`, `hash` | `prepare_confirmation` created an unarmed window |
| `armed` | `nonce`, `expires_at` | Voice reported playback done and a matching read-back; the 30 s starts now |
| `closed` | `nonce`, `reason` | `superseded` (draft patched), `session_replaced`, `session_closed`, `barge_in`, `expired`, `replaced` (a newer `prepare_confirmation`), `readback_mismatch` |
| `accepted` | `nonce`, `channel` | the confirmation was consumed in the commit transaction; sent with `commit.done`, never alone |

`critical` is a list of strings the spoken read-back must contain. A `|` inside one string means any of. The reducer puts both sides in canonical form first (`understanding/phrases.canonical_text`: lower case, digits, `kg` and `g`), so the strings are written in plain lower case. Example: `["authorise|authorize", "r410a refrigerant gas|gas|410 gas|r410|r410a", "3 kg|3000 g", "pressure transducer|transducer", "1", "6400"]`. How it is derived is in 18.4.

`sync` in `commit.done` is the outbox status at commit, always `PENDING`. `outcome` is `REPAIR_AUTHORISED` for an `authorise` draft (spelled as the repo spells it; the spec has the American form). `erp.sync` is the Worker's: `state` is `synced` or `failed` (lower case, what the reducer reads), with `operation_id`.

`receipt_id` is the operation id. There is one id for a commit: `OP-` plus the draft id. Voice need not read it aloud.

`confirmation.accepted` stays in `events.py` but M2 does not send it: `confirmation.window` with state `accepted` says the same, once. `nonce` is not a credential: acceptance also checks the actor, the session and the turn, so showing it on the manager and ops screens is safe.

Existing sends change in two ways: `confirmation.window` `closed` now always carries `nonce` and `reason` (today the patch path sends neither), and the unused `data.reason` values are the list above.

### 18.2 REST additions

Written as a change request against `docs/api.md` (change request 11). Summary, with the HTTP status for each code:

| Status | Code | Meaning |
|---|---|---|
| 401 | none | no or bad token (as today) |
| 403 | `FORBIDDEN` | wrong role (new code, change request 12) |
| 404 | `NOT_ASSIGNED` | no such draft, operation or window for you, same body for both |
| 409 | `STALE_VERSION` | `version` is not the current one; `current_version` in the body |
| 409 | `APPROVAL_MISMATCH` | version matches, hash does not |
| 409 | `ILLEGAL_STATE` | the draft is not in a phase that takes this call |
| 409 | `APPROVAL_REQUIRED`, `CONFIRMATION_REQUIRED`, `CONFIRMATION_EXPIRED`, `OPERATION_CONFLICT`, `STOCK_CONFLICT`, `INSUFFICIENT_STOCK`, `TECH_CAP_EXCEEDED`, `CLIENT_CAP_EXCEEDED` | commit and approval refusals, named in the table below |
| 422 | none | body failed validation (FastAPI default) |

Bodies use `hash` for the canonical hash, as the voice socket does (`tap_confirm`). Views use `canonical_hash`, as today.

- `GET /v1/approvals` (manager, ops; a technician gets 403). The pending approvals: drafts whose current version waits for a manager and has no decision. Reply `{ok: true, items: [...]}`, oldest request first. Each item: `draft_id`, `work_order_id`, `version`, `canonical_hash`, `technician_id`, `client_name`, `serial_no`, `requested_at`, `reasons` (findings that need a manager), `lines` (as in `DraftView`), `total_paise`, `caps` (as in `rules.evaluated`). A patch ends the wait, so a superseded version never appears.
- `POST /v1/drafts/{id}/approve` (manager only). Body `{version, hash, decision, note}`; `decision` is `approved` or `rejected`; `note` is optional, at most 200 characters. The server checks the draft is waiting, the version is current and the hash equals the current hash, and for `approved` that no rule blocks the draft. It then writes one approval row bound to (draft id, version, hash). Reply `{ok: true, draft_id, version, canonical_hash, decision, phase, allowed_tools}`. Errors: 403, 404, `STALE_VERSION` (T04), `APPROVAL_MISMATCH`, `ILLEGAL_STATE` (nothing was requested, already decided, already committed), or the blocking rule's code (`CLIENT_CAP_EXCEEDED`, `INSUFFICIENT_STOCK`, ...). The same decision sent again for the same version and hash returns the same reply and writes nothing. A rejected version cannot be requested again: the technician changes the draft.
- `POST /v1/drafts/{id}/confirm` (technician, tap). Body `{version, hash}`. The server finds the one open window of this draft and requires it to be bound to this technician, this version and this hash and not expired. A tap is accepted on an unarmed or an armed window, because the card on screen shows the read-back text (spec 9.2: tap is the fallback when the voice path fails). It then runs the commit (18.3). Reply `{ok: true, replayed, outcome, receipt}` where `receipt` is the `Receipt` model and `replayed` is true when the operation was already committed (R11). Errors: 403 (not a technician), 404, `STALE_VERSION`, `APPROVAL_MISMATCH`, `CONFIRMATION_REQUIRED` (no open window), `CONFIRMATION_EXPIRED` (T07), and every commit refusal in 18.3.
- `GET /v1/receipts/{operation_id}` (any role that can see the job). Reply `{ok: true, work_order_id, draft_id, outcome, committed_at, receipt, erp}`. `erp` is `{status, event_id, erp_ref, attempts, last_error, synced_at}` read live from the outbox row, and `receipt.erp_status` is the same status. The stored receipt keeps `PENDING` as written at commit; the live status is overlaid on read. 404 `NOT_ASSIGNED` for an unknown or foreign id.

Tools that change a draft are still not REST. The tap route and the approve route are the only writes through REST, and each is bound to version and hash.

### 18.3 Commit

Inputs, from Voice (`SubmitConfirmation`) or the tap route: draft id, version, nonce (voice) or hash (tap), channel (`voice`, `tap`, `push_to_talk`) and turn (voice). Core entry point: `workflows.commit.confirm_and_commit`. It owns its transaction, retries a deadlock or serialisation failure a bounded number of times with full revalidation, and publishes its events only after COMMIT.

One transaction, in this order, each step a `ToolError` on failure and a full rollback:

1. Live session, shared lock (`PgFences`): the actor's active session is the window's session (voice), and the turn is current and newer than the window's turn.
2. Work order, `FOR UPDATE`: the actor is the assigned technician (R01) and the work order is `open`.
3. Draft, `FOR UPDATE`. Then R11: if `operations` has `OP-<draft id>`, the request hash must equal the committed draft's hash, and the same receipt is returned (`replayed: true`, no second write, no second event); a different hash is `OPERATION_CONFLICT` (T20).
4. Policy and version guard: the draft version equals the requested one, else `STALE_VERSION`.
5. Inventory rows for the draft's lines, `FOR UPDATE`, sorted by (warehouse, part).
6. Confirmation window, `FOR UPDATE`. Then re-price the draft from the database, revalidate R01 to R09 on the locked stock, and require the new hash to equal the confirmed hash (a changed rate or contract changes the hash, T19). Enforce the cumulative caps. Verify the approval (R10) when a rule needs a manager: an unsuperseded `approved` row for exactly this draft id, version and hash. Verify the window: not closed, not accepted, not expired, same nonce, version, hash and actor. Then consume it once: `accepted_at`, `method`, `closed`.
7. Mutations: `reserved += qty` per line that has a stocked source (a line that fails the check against the locked row gets `STOCK_CONFLICT`, T09); `operations`, `operation_lines`, the receipt, an `audit_log` row, the `outbox` row (18.5); draft `committed`, work order `authorised`.

Refusal codes: `STALE_SESSION`, `STALE_TURN`, `NOT_ASSIGNED`, `ILLEGAL_STATE`, `STALE_VERSION`, `OPERATION_CONFLICT`, `STOCK_CONFLICT`, `CLIENT_CAP_EXCEEDED`, `TECH_CAP_EXCEEDED` (only when no valid approval covers it), `APPROVAL_REQUIRED`, `APPROVAL_MISMATCH`, `CONFIRMATION_REQUIRED`, `CONFIRMATION_EXPIRED`, `UNKNOWN_PART`, `QTY_OUT_OF_RANGE`. After a refusal the transaction is rolled back, so `commit.rejected` is published from a second small transaction. A refusal leaves the confirmation window unconsumed unless the code is `CONFIRMATION_EXPIRED`, which closes it. Success is reported only after COMMIT.

Stock sources: warehouses of kind `van` and `depot` have inventory rows and are reserved. The `procurement` source has none, so a line sourced from it reserves nothing; it is carried to the ERP with `reserve: false` (open question 1 below).

### 18.4 Read-back text and `critical`

The server writes `readback_text` from the draft after the rules ran, using `users.language`: `en`, romanized `hi-en` or romanized `te-en`. Missing or unsupported languages fall back to English. Templates live in pure `domain/readback.py`; quantities and money use digits and part names remain English. Telugu wording requires owner review. English example:

```
Final: authorise repair. {line}. {line}. Customer charge ₹6,400. The repair is not complete yet. Say "haan confirm" to confirm.
```

A line is `{quantity} {part name}, {coverage}, from {warehouse name}`. Quantity: a part counted in pieces is the integer (`1`); gas and other grams are shown as `2 kg` when 1,000 g or more (up to three decimals, trailing zeros dropped, so `2.5 kg`, `3 kg`) and as `300 g` below that. Coverage is `covered` or `charged`. The charge is `Customer charge ₹X.` (whole rupees with Indian-style grouping, or with two decimals when the paise are not whole) or `No customer charge.` when the total is zero. The same text goes on the screen's read-back card and into `ConfirmationPrompt.readback_text`.

`critical` has these entries, in this order, without duplicates:

1. the operation from the selected template: English `authorise|authorize`, Hinglish `repair ki manzoori`, Telugu-English `repair anumathi`;
2. for each line: the part names, then the quantity;
   - part names: the part's full name and every alias of that part that names no other part anywhere in the catalogue, joined with `|`, lower case. "Pressure sensor" names three parts, so it is never accepted for any of them; "gas" and "r410a" are accepted for RF-410A;
   - quantity: pieces as the integer, for example `1`; grams as `{kg} kg|{grams} g` when 1,000 g or more, else `{grams} g`;
3. the total as whole rupees without a grouping comma (`6400`), only when the charge is above zero.

The stock source is not critical: spec 9.2 names parts, quantities, amounts and the operation, and each extra field makes the tap fallback more likely. The source is still in the hash, so a wrong source can never be committed, only misread aloud. A single-digit quantity matches any `1` in the speech, which is weak. The spec leaves the tolerance to be measured (Gate 0).

### 18.5 Outbox row

One row per committed operation, written in the commit transaction, status `PENDING`.

| Column | Value |
|---|---|
| `event_id` | `{operation_id}:{kind}`, for example `OP-3f2a...:authorise`. Unique. This becomes `fieldsure_event_id` on the first ERP record; the Worker appends `:reservation`, `:quotation` and `:visit` for the others, so every record has its own lookup key |
| `work_order_id` | the work order |
| `seq` | per work order, starting at 1: `coalesce(max(seq), 0) + 1` for that work order, read while the work order row is locked, so two commits cannot take the same number. The Worker sends rows of one work order in `seq` order and does not send `n + 1` before `n` is `SYNCED`. Change request 13 adds a unique index as a safety net |
| `kind` | the draft kind: `authorise` in M2 |
| `status`, `attempts`, `erp_ref`, `last_error`, `synced_at` | the Worker's, as in the schema |

`payload` (schema version 1; money is paise, quantities are base units, never floats):

```json
{
  "schema": 1,
  "event_id": "OP-...:authorise",
  "operation_id": "OP-...",
  "receipt_id": "OP-...",
  "kind": "authorise",
  "outcome": "REPAIR_AUTHORISED",
  "seq": 1,
  "committed_at": "2026-12-03T10:15:00+00:00",
  "work_order": {"id": "WO-4412", "client_id": "CL-01", "serial_no": "VRF-02",
                 "contract_id": "C7", "assigned_to": "T-17"},
  "draft": {"id": "<uuid>", "version": 5, "canonical_hash": "<sha-256>"},
  "lines": [
    {"line_no": 1, "part_id": "PT-01", "unit": "pc", "qty": 1,
     "warehouse_id": "DEPOT-MADHAPUR", "source_kind": "depot", "reserve": true,
     "coverage": "covered", "billable": false, "rate_paise": 420000, "amount_paise": 0},
    {"line_no": 2, "part_id": "RF-410A", "unit": "g", "qty": 2000,
     "warehouse_id": "V-17", "source_kind": "van", "reserve": true,
     "coverage": "excluded", "billable": true, "rate_paise": 320, "amount_paise": 640000}
  ],
  "total_paise": 640000,
  "approval": {"manager_id": "M-03", "decided_at": "2026-12-03T10:14:00+00:00"},
  "confirmation": {"channel": "voice", "accepted_at": "2026-12-03T10:15:00+00:00"},
  "notes": ""
}
```

`rate_paise` is per base unit (per gram, per piece). `approval` is `null` when no rule needed a manager. `reserve` is false for a `procurement` source. The Worker reserves `qty` of `part_id` in `warehouse_id` only when `reserve` is true, creates the quotation from the billable lines (`amount_paise` summed, `total_paise`), and the maintenance visit for the work order. Everything the Worker needs is in the payload; it never reads Core's tables.

`operation_lines` get one row per line: `line_no` from 1 in draft order, `unit_price_paise` is the rate, `billable` as priced. Cumulative caps read these rows: the customer charge of a line is `qty * unit_price_paise` when billable.

### 18.6 Rules and findings

Rules are pure functions over one snapshot, run in `rules.evaluate`; `validate_draft` runs them and so does commit, on the locked rows. The code lives in `domain/rules/`, one module per concern.

| Rule | Finding | Needs manager |
|---|---|---|
| R01 | reject with `NOT_ASSIGNED` (not a finding) | n/a |
| R02 | `block` `UNKNOWN_PART`: the part is not fitted to this equipment | no |
| R03 | `block` `QTY_OUT_OF_RANGE` | no |
| R04 | `info`: covered (charge 0) or excluded (charged) | no |
| R05 | `warn` `NOT_COVERED`: the contract does not list the part, or none is valid; charged until a manager decides | yes |
| R06 | `warn` `REPEAT_REPAIR`: same asset and part in a committed operation inside 90 days, another work order; the message names the work order and the days | yes |
| R07 | `block` `INSUFFICIENT_STOCK` when the source is unset or short, with `options`; `info` with `options` when it is fine and there is another source | no |
| R08 | `warn` `TECH_CAP_EXCEEDED`: committed charge for this visit plus this draft is above the technician cap | yes |
| R09 | `block` `CLIENT_CAP_EXCEEDED`: the same sum is above the client's cap (equal passes) | no |
| R10 | approval and confirmation bound to draft id, version and hash (approve and commit, not in `validate_draft`) | n/a |
| R11 | one operation per draft id and hash (commit) | n/a |

`needs_manager` is true when any `warn` finding exists. `ok` is true when no `block` finding exists. The caps and the review window are constants and columns we already have: `work_orders.tech_cap_paise`, `clients.preapproval_cap_paise`, `REVIEW_WINDOW_DAYS = 90`. R07 options are strings `"{part_id}@{warehouse_id}"`, one per source that can supply the line (on hand minus reserved is at least the quantity, or the procurement source), and `choose_option` takes the two halves. "Visit" means the work order.

### 18.7 Tool signatures

The model supplies only what is shown. The server injects actor, work order, session, turn and draft id (`before_tool_callback`). Every reply, success or error, carries `phase` and `allowed_tools`: the Core result types below include both, so the voice wrapper does not have to patch them in. The reply types extend the frozen models in `results.py` (`ValidateReply(ValidateResult)`, `ConfirmationReply(ConfirmationPrompt)`); the frozen fields are unchanged.

| Tool | Model supplies | Returns on success | Refusals (code) |
|---|---|---|---|
| `validate_draft` | `expected_version` | `ValidateReply`: `ok`, `version`, `canonical_hash`, `findings`, `total_paise`, `needs_manager`, `phase`, `allowed_tools` | `STALE_VERSION`, gate `ILLEGAL_STATE` |
| `choose_option` | `expected_version`, `part_id`, `warehouse_id` | `PatchResult` (as `apply_draft_patch`: `changed`, new `version` and `canonical_hash` when the source changed) | `STALE_VERSION`, `UNKNOWN_LINE`, `UNKNOWN_WAREHOUSE`, `INSUFFICIENT_STOCK` (the server does not offer that source now), gate |
| `request_approval` | `expected_version` | `ApprovalReply`: `ok`, `version`, `canonical_hash`, `reasons`, `already_requested`, `phase` (`AWAITING_APPROVAL`), `allowed_tools` | `STALE_VERSION`, the blocking finding's code, `ILLEGAL_STATE` (no rule needs a manager, or this version was rejected), gate |
| `prepare_confirmation` | `expected_version` | `ConfirmationReply`: `ok`, `version`, `canonical_hash`, `readback_text`, `phase` (`READING_BACK`), `allowed_tools` | `STALE_VERSION`, `APPROVAL_REQUIRED`, the blocking finding's code, gate |
| `get_operation_status` | `operation_id`, optional (omitted means this job's operation) | `OperationStatus`: `ok`, `operation_id`, `draft_id`, `version`, `phase`, `approval` (`none`, `pending`, `approved`, `rejected`), `window` (`null` or `{state, expires_at}`), `receipt` (`Receipt` or `null`), `outcome`, `erp_status`, `allowed_tools` | `NOT_ASSIGNED` for an id that is not this job's |

Notes:
- `request_approval` is idempotent. It is legal in `DRAFTING` and `AWAITING_APPROVAL`; a repeat for the same version returns the same reply with `already_requested: true` and sends no second event.
- `prepare_confirmation` is legal in `DRAFTING`, `APPROVED`, `READING_BACK` and `AWAITING_CONFIRMATION`. In the last two it closes the old window (`replaced`) and opens a new one with a new nonce: this is the one retry the reducer asks for after a failed read-back. It re-runs the rules and refuses a blocked draft. It returns no nonce and no `critical`; they travel only in the `confirmation.window` event.
- `validate_draft` and `choose_option` stay `DRAFTING` only. After `request_approval` the draft cannot be re-validated until a patch or the decision.
- `get_operation_status` is legal in any phase. `operation_id` is `OP-` plus the draft id (`domain.operations.operation_id_for`); the voice wrapper fills it from the injected draft id when the model leaves it out.
- There is no commit tool and no tool that sets a confirmation or an approval. A model claim of "confirmed" or "approved" calls nothing (T06).

Core calls that Voice makes besides the tools (plain Python in `services.core.workflows`, each in the caller's transaction except the commit):

| Call | Used for |
|---|---|
| `confirmation.arm_window(conn, actor_id, nonce, turn, fences)` | playback finished and the critical fields matched. Requires the turn to be the window's turn (no speech since it opened). Sends `armed`. Sets `expires_at` to 30 s ahead |
| `confirmation.close_window(conn, actor_id, nonce, reason)` | barge-in, read-back mismatch, a competing utterance. Sends `closed` |
| `commit.confirm_and_commit(begin, actor_id, request, fences)` | acceptance and commit in one (18.3). `request` holds the draft id, version, nonce or hash, channel and turn. The tap route calls the same function with the channel `tap` and no turn |

An unarmed window expires 120 s after `prepare_confirmation` and an armed one 30 s after arming; both use `confirmations.expires_at`. An expired window counts as closed for the phase, so a draft never stays in `READING_BACK` for ever.

### 18.8 Open questions for the owner

1. **Procurement source, approved.** It has no inventory rows, so a line commits with `reserve: false`. The frozen ERP adapter has no purchase-request method. Worker creates no stock reservation or purchase request for procurement lines and records the limitation. Billable procurement lines remain quoted so the ERP quotation total matches the authorised estimate; no fulfillment is claimed. A future adapter extension is needed to fulfill procurement.
2. **Read-back language, approved.** Localized server templates for `en`, `hi-en`, `te-en` follow users.language. Critical operation phrases are derived from the same template. Telugu wording is awaiting owner review.
3. **One id per commit.** `receipt_id` equals `operation_id`; there is no short label like `R-4412-1`. A label can be derived from the work order and the commit count if the screens want one.
4. **Approval notes** are kept in the audit log and sent in `approval.decided`, not in a column. A screen that loads late shows the decision but not the note.

### Worker M2 record keys clarification (3 Dec 2026)

A reservation is one ERP record per reserved line. Its lookup key is
`{event_id}:reservation:{line_no}`, preserving two distinct reservations when an operation
contains both a sensor and gas. Quotation and visit use `{event_id}:quotation` and
`{event_id}:visit`. The operation's outbox event id remains unchanged. An operation with no
billable lines creates no quotation. Procurement lines (`reserve: false`) are recorded under
`unsupported_procurement` in `erp_ref`; M2 does not create a purchase request.

### 18.9 Implemented view and gateway details (3 Dec 2026)

`DraftView.lines` and `JobContext.stock` include `name` and `unit` (`g` or `pc`),
view-only fields excluded from canonical hashes (approved change request 10).
`DraftView.confirmation` is null or `{state, readback_text, expires_at, version,
canonical_hash}` for the current open unexpired window. `state` is `opened` or
`armed`. This lets the technician see the exact server read-back for tap fallback
and after reconnect. It exposes no nonce in REST writes.

The internal `ConfirmRequest` in `domain/results.py` carries `draft_id`, `version`,
`hash` (tap) or `nonce` (voice), `channel`, and for voice `session_id` and `turn`.
The commit uses its own PostgreSQL fences in its owned transaction; callers cannot
supply an in-memory authority. `begin` is the engine.begin callable. The optional
fences parameter is retained for gateway call compatibility, not used for authority.
Opened and armed confirmation events use `session_id:turn` as correlation_id,
so an older gateway does not arm another session's window.

Operation status is a read: it checks session and turn fences but does not require
expected_version. With no draft and no operation id it returns IDLE with null
operation_id, draft_id and version. Unknown or foreign operation ids are NOT_ASSIGNED.
Pending approval amounts and lines always show the stored version/hash snapshot;
approval re-prices and refuses a changed policy instead of approving unseen money.

### 18.10 Playback generation and tap recovery (change request 14)

Before returning `prepare_confirmation` to ADK, Voice waits for the committed `confirmation.window opened` event to be processed. The gateway flushes browser playback and sends `{type: "playback", id: nonce}`; only after that send completes does the tool return `readback_text`. Preparations are serialized per voice session. A 10-second setup timeout fails closed and leaves the visible card as the confirmation fallback.

Browser playback completion is `{type: "playback_done", id: string | null}`. Failure is `{type: "playback_failed", id: string | null, reason: "overflow"}`. Generic speech uses null. A missing id is invalid; null and stale ids cannot acknowledge an active read-back. The worklet carries the generation through asynchronous playback events, and overflow discards buffered and subsequent tail audio until a new playback marker. A matching overflow closes the read-back, flushes output and requests one retry. It does not advance the user turn or leave speech open.

After the second failed read-back, `show_tap` creates a fresh window through Core `prepare_confirmation`, using the current actor, session, turn and draft version. Core revalidates rules and approval. Voice tags this recovery window tap-only locally, clears previous read-back text and failure counts, and never arms it from audio. The authoritative draft read-back card exposes the new unarmed binding for the existing REST tap-confirm route. No voice confirmation can consume an unarmed window.
