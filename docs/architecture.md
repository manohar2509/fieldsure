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

**Reconnect.** New epoch, open windows closed. The new Live session starts with a short server summary built from the draft and receipt in Postgres. Chat history is not replayed.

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
| `request_approval` | DRAFTING |
| `prepare_confirmation` | DRAFTING (no approval needed) or APPROVED |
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
| ADK session state dictionary | Agent Engine Sessions | Read-only identity context (actor, job, tenant) set at creation |
| Reducer working state | Memory | Rebuilt from Postgres on reconnect |

Instances stay stateless. Cloud Run session affinity is best effort, so a reconnect can land anywhere. One active Live session per technician is enforced in Postgres by a partial unique index. Lock order everywhere: live session, work order, draft, inventory, confirmation.

## 8. Agent session store

- One empty Agent Engine instance: `fieldsure-sessions`, id `6461513177090752512`, project `vaani-field-copilot-2026`, asia-south1. It holds only synthetic test sessions today.
- The store is chosen by one environment variable: unset means in-memory (tests, local runs, the noise harness); an Agent Engine id means the managed store; a database URL means ADK `DatabaseSessionService` on Postgres (tested alternative, not built).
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

- JWT with roles technician, manager, ops. Demo sign-in uses seeded users and short-lived tokens from a flagged endpoint. Google sign-in is optional later.
- Service accounts only: `fieldsure-core`, `fieldsure-worker`, `fieldsure-tasks-invoker`. Gemini through Application Default Credentials. No API keys, no secrets in the repo, synthetic data only.
- The worker accepts only Cloud Tasks OIDC tokens.
- JWT uses PyJWT. Signing keys under 32 bytes are refused. Browsers send the token in the Authorization header, so the web app reads SSE with `fetch`, not `EventSource`.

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
