# Voice sessions, draft persistence and resumption

Analysis dated 5 Dec 2026 against main `8a20ef2`, ADK 2.15.1 and google-genai 2.34.0. Preferred lifecycle updated in [one-job resumption design](job-session-resumption-design.md): retain one job conversation across ordinary disconnects; change the safety epoch, not the ADK identity. That follow-up supersedes lifecycle emphasis here; the observed-code audit remains applicable.
Drafts already survive voice disconnects in Postgres; conversation continuity is more limited.
Recommendation: keep Postgres authoritative, add a server-owned ADK state projection, and distinguish a conversation from its voice connections.
Use a durable ADK database service locally and the existing managed session service on Google Cloud.
This is a proposal only. No application code, schema, configuration or deployment was changed; no live voice sessions or tests were run for this analysis.

## 1. Answer to the request

Yes, ADK has `Session.state`, and a session is identified by `app_name`, `user_id` and `session_id`. We can store a reference to the current draft and a compact server-generated snapshot there. A persistent `SessionService` can retrieve that state later. However, simply enabling it will not make a new conversation inherit an old session, make the streaming model notice every update, or make draft changes transactional across both stores.

The intended behaviour should be:

1. A genuinely new conversation gets a new conversation ID and a new ADK session.
2. A connection restart within that conversation gets a new safety epoch; it can keep the conversation ID.
3. Returning to an existing work order loads its current draft from Postgres, even when starting a new conversation.
4. The agent receives the latest authorised job/draft snapshot before continuing. Its remembered draft never overrides the database.
5. A Gemini Live resumption handle is an optional continuity mechanism. Recovery must also work without one.

These extend the current architecture. They are not approved implementation changes. In particular, the current rule that application reconnects create a fresh ADK session and replay no ADK history remains in force until a reviewed change replaces it.

## 2. What the code does today

| Area | Observed implementation | Consequence |
|---|---|---|
| Business draft | `workflows/drafts.py` writes `drafts` and `draft_versions`; versions carry the canonical hash and body | An accepted patch is durable after its database transaction commits. Audio/session history is not the draft store. |
| Approval and commit | Separate Postgres approval, confirmation, operation, reservation and outbox records | A conversational memory of approval cannot authorise a repair. |
| Safety session | `db/repo/sessions.py` creates a UUID, increments the user's epoch and closes prior sessions/windows | Only one active safety session per technician; old calls are fenced. |
| Initial/restarted voice | `SocketPorts.new_live_session` loads current job, phase, draft lines, fitted parts, profile language and recent turns | Draft continuity already works independently of ADK history persistence. |
| Recent conversation | Finished turns are stored in `work_order_turns`, scoped to work order | This is not a conversation registry. Rows have no conversation ID or voice-session ID. |
| Opening summary | Up to 8 recent turns, reduced to 2 when draft items are summarised, with a 600-character history budget | It is deliberately bounded context, not complete conversation replay. |
| ADK identity | `APP_NAME = fieldsure`; `user_id` is the authenticated actor; ADK session ID is the current safety-session UUID | Conversation identity and connection/safety identity are currently coupled. |
| ADK creation | `AdkLiveAdapter.open` always calls `create_session`, then `Runner.run_live` | Application restart does not fetch/reuse the previous ADK session. |
| Actual ADK state | Adapter supports a `session_state` callback, but production `make_adapter` does not pass one; its default is `dict` | ADK sessions are initially created with `{}` state. User identity still exists in session metadata. No draft-version state projection is wired. |
| Local service | `create_session_store` selects `InMemorySessionService` without an engine ID; the factory is called for each browser voice adapter | Local ADK history is not durable across a process restart, and a later browser socket receives a different in-memory store. The business draft remains in Postgres. |
| Cloud service | Engine ID selects `FailOpenSessionService(BufferedSessionService(DeferredCreateSessionService(VertexAiSessionService)))` | Managed creation and event writes run in the background. Persistence failure can degrade history while voice continues. |
| Provider connection | Run config enables session resumption and sliding-window context compression | ADK can reconnect its provider connection inside an ongoing live run. |
| Application renewal | Gateway closes the old live run and asks for a new safety session and summary; reducer requests this after 480 seconds, with a 525-second hard renewal threshold | This is a fresh model session using current Postgres context, not application-managed handle resumption. |
| Shutdown | Connection closes the queue and immediately cancels its pump; no application call to the custom `flush_session` is wired | Pending history writes have no explicit application shutdown drain guarantee. This does not roll back committed drafts. |

Staging was read-only checked during this analysis: Core `fieldsure-core-staging-00023-vrl` has `FIELDSURE_AGENT_ENGINE_ID=6461513177090752512`, project `vaani-field-copilot-2026`, region `asia-south1`. Thus each application voice opening attempts to create a managed ADK session. Configuration and code do not establish that every background create/append succeeded; that needs a separate persistence acceptance check.

### Documentation discrepancies to carry into implementation

- Architecture section 7 describes ADK state containing identity context; the production callback currently supplies no such state.
- Architecture section 8 mentions a database-URL alternative. The actual factory only supports engine-ID or in-memory selection; database selection is not implemented. Do not interpret a database URL as `FIELDSURE_AGENT_ENGINE_ID`.
- Session-store comments say to flush at the end. The wrapper and tests implement flushing, but production shutdown does not call it.
- `record_server_text` is not called by production. This alone is not missing-log evidence: the inspected ADK live flow persists non-partial text submitted through `LiveRequestQueue.send_content` itself.

## 3. The different meanings of session

| Identifier or state | Lifetime and owner | Must not be confused with |
|---|---|---|
| Browser authentication session | Access token/refresh cookie; auth service | Conversation history or approval authority |
| Work order ID | Durable business job | A microphone connection |
| Draft ID, version, canonical hash | Durable proposed transaction and revision | A mutable chat scratchpad |
| Conversation ID, proposed | One user conversation concerning one assigned job | A new draft on every Start |
| ADK `(app_name, user_id, session_id)` | Conversation event/state record | Gemini Live's opaque resumption handle |
| FieldSure live-session ID and epoch | Active connection generation; Postgres fencing | A reusable conversation ID |
| Turn generation | Fresh speech/tool execution generation | A transcript timestamp alone |
| Gemini Live handle | Provider-side streaming-context checkpoint | An everlasting session ID or a durable receipt |

Proposed example: conversation `C1` uses ADK session `C1` for user `T-17` in app `fieldsure`. Its first connection is safety session `L1`, epoch 41. A reconnect uses `L2`, epoch 42, while remaining in `C1`. Both refer to the same server-selected draft, currently version 7. A new conversation `C2` can load that same version 7 when returning to the same job; it does not create another business draft automatically.

Keep app names stable and environments isolated. The inspected Vertex service uses the configured engine as its resource namespace; changing the friendly `app_name` is not a sufficient environment or tenant boundary. Use appropriate engine/database isolation and server-side ownership checks.

## 4. State ownership and what to save

### A. Authoritative business state: existing Postgres

Keep drafts and version history, version/hash-bound approvals, stock/reservations, current policy, confirmation windows, receipts and ERP outbox in their existing tables. Keep safety epochs and turns in `live_sessions`. These records decide what may happen now.

The technician, manager and Ops screens must continue reading their authorised REST/SSE projections from this business state. They should not load the transaction from ADK history or wait for a model to reconstruct the screen. Quantities remain integer grams/pieces, money remains server-computed integer paise, and session snapshots retain those units.

Do not migrate these into ADK state. ADK writes are a separate persistence operation and can fail after a business transaction commits. Managed history is explicitly fail-open today. No ADK storage lock substitutes for FieldSure's commit lock order or idempotency.

### B. Conversation registry: proposed durable application mapping

To support conversation reuse across workers/restarts, an application mapping would need at least:

- Conversation ID; app/environment; authenticated user ID; work order ID.
- Session backend and backend session/resource ID; verify the returned managed ID rather than assume it equals the requested one.
- Creation, activity and closure timestamps; lifecycle status and closure reason.
- Current/last safety-session ID and epoch association, without making a stale mapping authority.
- Last projected draft ID/version/hash and projection schema version.
- Model/configuration fingerprint and persistence-health status where operationally useful.

Some fields may belong in connection records rather than the conversation row. Decide the relational shape before writing a migration. Existing `live_sessions` has no work-order/conversation linkage, and existing turns have no conversation linkage, so these are real data-model changes, not just three extra arguments to `create_session`.

The browser may retain an opaque conversation ID to request a resume. The server must authenticate and recheck user, assignment, job and conversation ownership before loading it. Never accept arbitrary actor IDs, engine resource paths or draft IDs from that request as authority.

### C. ADK state: server-owned projection and conversational hints

Suggested unprefixed session-scoped structure, illustrative only:

```json
{
  "context_schema_version": 1,
  "conversation_id": "C1",
  "identity": {"actor_id": "T-17", "work_order_id": "WO-example"},
  "job_snapshot": {
    "draft_id": "draft-example",
    "draft_version": 7,
    "canonical_hash": "server-generated-digest",
    "draft_kind": "authorise",
    "phase": "DRAFTING",
    "lines": [{"part_id": "PT-S", "qty": 1, "unit": "pc", "warehouse_id": "PROCUREMENT"}],
    "profile_language": "te-en",
    "snapshot_at": "server timestamp"
  },
  "dialogue": {"pending_question": null}
}
```

This is a cached view, not a second transaction database. Null/no-draft values and empty lists must be explicit so earlier draft lines or fitted parts cannot survive by omission. Include the current fitted-parts catalogue and server findings as bounded context when needed; refresh stock/policy rather than remembering them indefinitely.

Separate stored state from the allowlisted model-facing view. The model needs valid part/source identifiers, quantities, current version, phase, permitted tools and server explanations. It need not receive every internal hash/identity field. Do not expose hidden money fields, credentials or confirmation tokens through a blanket instruction template.

A pending question can retain its kind, candidate part IDs, job/equipment, issue time, expiry and bound draft version. It helps interpret “suction” or “from the van”. It is only a hint: resolve against current fitment and reject stale scope. A new conversation should discard old pending questions by default. Do not turn a remembered “yes” into fresh confirmation.

### D. State scopes

| ADK scope | Appropriate FieldSure use | Excluded use |
|---|---|---|
| Unprefixed session keys | One conversation's snapshot, pending clarification | Treating the snapshot as approval authority |
| `user:` | Optional non-authoritative preference mirror | Current job/draft, active approval, nonce; these can leak between a user's jobs |
| `app:` | Carefully chosen non-sensitive static metadata | Per-user/job details or tenant authorisation |
| `temp:` | Disposable invocation scratch values | Required resume context or saved draft versions |

Use the existing account/profile database as the language source. Do not rely on `user:` sharing behaving identically across backends: the pinned Vertex implementation forwards state deltas and does not provide standalone `get_user_state`; it is not the database service's independently stored user-state model.

## 5. Updating state without creating two truths

1. Authenticate and execute the existing version/session/turn-gated workflow in Postgres.
2. Only after its transaction commits, read/build the accepted revision's projection.
3. Apply the projection through a supported ADK event/context mechanism. Never save an attempted patch as if it succeeded.
4. Deliver concise current context to the live model through the supported tool reply or server event path.
5. On a refused/stale call, report that refusal; refresh context separately. Never change the call's `expected_version` and retry silently.
6. Rehydrate from Postgres on every opening and before any operation that requires current business facts. A failed projection write cannot undo a saved repair or invent an approval.

Approved and rejected manager decisions, draft supersession, cancellation/completion, policy/stock changes and reassignment happen outside the model too. Refresh/invalidate their projections. Version comparison must include draft ID and kind; versions from different drafts cannot be numerically compared. The same draft version can change approval/phase without a material patch, so draft version alone is not a complete projection ordering token. Use a suitable server event/snapshot revision or rebuild from current truth, and ensure a delayed update cannot overwrite a newer one.

There is no atomic transaction spanning Postgres business writes and Agent Engine. Treat ADK projection persistence as best effort with observable failures and reconciliation. If stronger history delivery is required later, design a dedicated durable projection-delivery mechanism; do not reuse or change ERP outbox semantics casually.

### Pinned SDK mechanisms and the streaming caveat

The installed ADK supports `EventActions.state_delta` with `append_event`, and context-mediated state updates. It also has `LiveRequest.state_delta` with `LiveRequestQueue.send(...)`; `send_content(...)` itself has no state-delta parameter in this version. Its live flow applies a delta even on a content-less request. These details must be covered by adapter tests before use.

Assigning directly to a fetched `session.state` dictionary is not the persistence contract. More importantly, changing the dictionary does not by itself resend the open Live connection's system instructions. State available to callbacks and state actually seen by the model are different things. Supply the new facts through a tool response or a carefully scheduled server message; avoid creating a second unsolicited spoken turn merely to persist metadata. Reconnect instructions can be built from the latest server projection. [ADK state documentation](https://adk.dev/sessions/state/).

Do not persist reducer timers, active playback, speech bursts, unfinished confirmation transcripts or tool tasks as resumable business state. Their freshness belongs to the active connection. A restart resets them safely and reloads durable outcomes.

## 6. Local and cloud session services

| Environment | Recommended service | Meaning |
|---|---|---|
| Unit tests / disposable harness | Existing in-memory service and fakes | Fast, no network; no claim of restart persistence |
| Local durable development | ADK `DatabaseSessionService` on local Postgres | Sessions/state/events can survive app restarts and exercise durable retrieval |
| Optional single-process prototype | SQLite with an async driver and persistent local file | Useful convenience, less representative of multiple Cloud Run instances |
| Current staging/cloud | Existing `VertexAiSessionService` wrapper | Keep the managed choice; add verified lifecycle, state projection and recovery before relying on it |

The local database service would be a new explicit factory option, for example `FIELDSURE_ADK_SESSION_BACKEND=database` and a separate `FIELDSURE_ADK_SESSION_DATABASE_URL`. Names are proposals, not accepted environment variables. A memory backend must be explicit in persistent deployments; a missing managed/database configuration should not silently masquerade as durable storage.

Use a separate logical database or an explicitly validated schema on the existing local Postgres instance for ADK-owned tables. Avoid collisions with FieldSure tables and migrations. The inspected SDK creates/checks its own schema; determine migrations, version compatibility and least-privilege ownership during implementation. Do not point its automatic schema creation at an unreviewed business database.

ADK's database service uses SQLAlchemy async engines. Configure/test the appropriate async driver, dependencies and URL, such as `postgresql+asyncpg://...` or `sqlite+aiosqlite:///...`; do not hand it FieldSure's synchronous engine. Construct the service/pool at an appropriate application/event-loop lifetime, size pools for all workers, and close it at shutdown. Buffered services are event-loop scoped and not thread-safe. Keep agent/runtime callbacks isolated per connection: the current tools close over `SessionRuntime`, so sharing that whole agent across users would be unsafe without redesign.

ADK database row locks protect its session records. They do not protect the business draft in a separate transaction. Local persistent-session behaviour needs dedicated tests; the current factory does not provide it. [ADK session-service documentation](https://adk.dev/sessions/session/).

## 7. Gemini Live resumption is a separate layer

The run config already enables it. The inspected SDK keeps the latest handle in the active invocation context and reconnects its provider stream. FieldSure's translator does not expose handle updates to the reducer, and application renewal starts a new run with an empty resumption config. There is no application mapping that deliberately retrieves and supplies a previous handle after process loss.

An ADK-internal provider reconnect does not call `SocketPorts.new_live_session`, so it does not itself create a new FieldSure epoch. Browser reconnect/application renewal does. Test those cases separately, especially around in-flight tools and confirmation playback; the word reconnect must not hide different freshness guarantees.

Important nuance: ADK also emits handle-update control events, and its runner can save those events in session history. Therefore “no handle can ever be persisted” would be incorrect. Stored event history is not proof that FieldSure restores a handle or can safely resume a different process. That restore path is not wired here.

The inspected SDK also logs the handle-update payload at INFO level. If that logger is enabled, a handle may reach application logs. Review filtering, access and retention for both SDK logs and managed control events before using handles as a deliberate recovery credential.

Google's managed Live documentation describes reconnecting using the handle and cached context, with up-to-24-hour retention/resumption language. The same page also describes a finite reconnect window of typically about 10 minutes. Do not promise a 24-hour application recovery SLA from those statements; confirm the exact model/backend behaviour and fall back on rejected/expired handles. [Google Live session management](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/start-manage-session).

Optional future cross-process handle recovery requires:

- Latest usable handle, issue time/eligibility, compatible model/configuration fingerprint and owning conversation/user/job association.
- Secure server-side storage and rotation; no browser storage, URLs, public logs or model prompt containing the handle. Inspect SDK logging and persisted control events for access/retention before adopting this path.
- One active owner and no concurrent resumption. Recheck authentication, assignment and current Postgres safety epoch first.
- A policy for unsettled input/output and unacknowledged messages. Resumption is not an exactly-once tool/commit guarantee; keep existing operation idempotency and stale-call fencing.
- Context refresh after external manager/draft changes. A provider checkpoint can remember yesterday's approval or an obsolete part list.
- A bounded fallback to a fresh Live connection with an authoritative summary; no loop retrying an invalid handle.
- A tested decision on retaining the 480-second application renewal. Do not remove it merely because ADK reconnects internally: it currently supplies safety resets and current-context reconstruction.

History-based restart is another fallback: retrieve the same ADK session and start a fresh provider session without a handle. The pinned SDK can send saved contents as history in that case, whereas it skips replay when using a handle. FieldSure currently avoids this by creating a fresh ADK session. Reusing history therefore needs review for old function calls/results, stale claims, prompt injection and summary ordering. Do not append a current snapshot and assume all older claims become harmless automatically. [ADK Live sessions](https://adk.dev/live/sessions/).

Context-window compression is also enabled today. It manages model context size; it is neither durable draft storage nor a guarantee that every older spoken detail remains available.

## 8. Proposed lifecycle and recovery rules

| Event | Conversation / ADK session proposal | Business and safety rule |
|---|---|---|
| Explicit new conversation | Create new conversation/session, seed fresh snapshot | Reuse current job draft if one exists; create a draft only through its normal tool |
| First Start with no conversation | Same as new conversation | Check assignment and account before opening |
| Network loss / browser refresh | Resume authorised conversation if selected and available; new provider connection as needed | New safety epoch, close old windows; current snapshot first |
| Pause then Resume | Retain conversation if product explicitly treats it as Resume | New transport/safety session; no old confirmation |
| Explicit End | Close conversation; subsequent New conversation creates another ID | Draft remains saved; no automatic cancel or commit |
| Job switch | Distinct conversation bound to target job | No old-job lines/questions/handle transferred |
| Microphone mode change | Conversation may stay; provider connection recreated when configuration requires | Preserve current new-epoch rule |
| Profile language change | Recheck saved language; invalidate incompatible provider handle | Preserve preference/session fencing; update context before speech |
| Manager decides while disconnected | Rebuild phase from current approval/version/hash | Never rely on remembered “sent” or “approved” |
| Disconnect during read-back/confirmation | Conversation can resume, playback cannot | Close old window; never accept old nonce/transcript; require newly prepared confirmation |
| Commit started just before disconnect | Recover receipt/status from Postgres | Commit may already have finished; never create a second operation from chat history |
| Closed/completed/cancelled work | Resume for status only where authorised | Terminal-state gates still decide allowed actions |
| Reassignment / disabled account / sign-out | Deny or close as required; invalidate resumable ownership | Session state never grants access |
| ADK store unavailable | Degraded fresh context from Postgres, where policy permits | Do not claim history saved; do not loosen business guards |
| Business database unavailable | No authoritative mutation/reconstruction | Do not reconstruct approvals or draft authority from ADK state |

The current UI has Start/Stop and pause/end behaviour, not a full conversation picker. Define explicit New conversation versus Resume before adding automatic reuse. If a new conversation is meant to start clean, do not silently inject all old work-order turns; distinguish a business-draft summary from optional prior conversation excerpts.

```mermaid
sequenceDiagram
    participant Tech as Technician
    participant Core as FieldSure
    participant PG as Postgres
    participant ADK as ADK SessionService
    participant Live as Gemini Live
    Tech->>Core: New conversation or authorised Resume
    Core->>PG: Check ownership, create safety epoch, close old windows
    Core->>PG: Read current job, draft revision and approval outcome
    Core->>ADK: Create or get conversation; project current context
    Core->>Live: Fresh stream or eligible provider resumption
    Core->>Live: Current authoritative context at a safe boundary
    Tech->>Core: Spoken repair change
    Core->>PG: Version/session/turn-gated workflow transaction
    PG-->>Core: Saved revision or typed refusal
    Core->>ADK: Project committed result; observe persistence failures
    Core-->>Tech: Server outcome through voice and current UI snapshot
```

## 9. Gaps, priority and implementation boundaries

1. **First: agree on identities and lifecycle.** Keep today's behaviour until conversation reuse is explicitly designed. Add the mapping/data-model change request before editing frozen schema or API contracts.
2. **Make current intent true in code.** Seed server-owned ADK context, implement local database backend selection, and add explicit bounded flush/close handling on stop, renewal and application shutdown. Do not block audio on remote writes. Measure initial create, append and flush separately.
3. **Add a reconciled projection.** One builder from current Postgres views; post-commit updates and manager-event refresh; model-facing allowlist; stale-snapshot detection. Keep the existing fitted catalogue and resumed part/source IDs.
4. **Add durable conversation retrieval.** Server-owned mapping; same-user/same-job ownership; fresh safety session on reuse; clear distinction between New and Resume. Keep fresh-provider reconstruction as the dependable fallback.
5. **Only then evaluate cross-process Live handles/history reuse.** Prove configuration compatibility, recovery semantics, privacy, stale-call handling and latency. This is an optimisation, not a prerequisite for saving the draft.
6. **Document retention and health.** Existing turn/history retention is not a completed feature. Align transcript, managed-session, database-session, snapshot and handle retention with the decisions in [recordings.md](recordings.md); include deletion of remote/local copies and distinguish deletion of history from deleting business audit records.

No new paid service or cloud resource is required for the initial proposal. Local Postgres already exists; the cloud managed instance already exists. Database-session tables, configuration variables, registry endpoints and any schema/event changes still need scoped implementation review. Google-specific calls stay behind the existing adapter/platform boundaries; business rules stay out of the session store.

Fail-open history is acceptable only if clearly reported as degraded. Track managed create/append/flush failures, current projected revision, reconnect reason/fallback, stale-call rejections, store latency and unsaved-history counts. Do not log handle values, JWTs, cookies or raw audio. Deferred-create/local caches and background writer tasks need bounded cleanup after session closure; current helpers do not establish a complete lifecycle drain.

## 10. Acceptance plan for a future implementation

These are proposed checks, not tests run for this analysis. Use fakes first and real local Postgres for durable paths. Paid/live checks require their own approved run budget.

| Scenario | Required positive and negative evidence |
|---|---|
| New conversation | New ADK/registry identity created once; retry cannot create duplicate conversations; no automatic new draft |
| Local restart | Database service returns same events/state after process restart; memory service explicitly does not |
| Scope isolation | Same-user/same-job resume works; other user/job/environment and reassigned/disabled actor are denied |
| Draft persistence | Accepted patch creates version/history/hash and snapshot; refused patch changes neither business revision nor accepted projection |
| Projection failure | Business save survives ADK failure; UI reports current durable draft; no false “history saved” claim |
| Ordering | Late older projection cannot replace newer; same-version approval changes and different draft IDs/kinds handled correctly |
| Model visibility | Current lines/version/fitted parts reach the live model; a state-only write cannot be mistaken for delivered model context |
| Stale calls | Old session/turn/version rejected without rewriting args, including calls from resumed provider history |
| Variant clarification | Pending suction/discharge choice survives allowed Resume; changed equipment/version or New conversation requires a fresh choice |
| Read-back interruption | Old playback acknowledgement, nonce and “haan confirm” cannot arm/commit after reconnect |
| Approval while offline | Current accepted/rejected/superseded outcome appears after resume; remembered obsolete approval cannot commit |
| Commit reply lost | One operation/reservation/outbox event; receipt recovered, no duplicate |
| Handle recovery | Eligible same-owner handle can resume; absent, expired, incompatible and concurrent handles safely fall back or reject |
| Provider reconnect | Long-running ADK internal reconnect tested separately from application renewal and browser reconnect |
| Store shutdown | Slow/failing deferred create and final append drained within a deadline; failure observable, no hanging writer or doubled event |
| Retention | Conversation/history deletion covers configured stores; business receipt/audit retained according to policy |
| User experience | Start, New, Pause, Resume and End match saved identity and microphone state; no unwanted background reconnect |

## 11. Evidence and references

Repository inspection: `services/core/voice/{socket.py,adk_adapter.py,session_store.py,gateway.py,reducer.py,tools.py}`, `services/core/voice/platform/gcp/agent_engine.py`, `services/core/db/repo/{sessions.py,turns.py}`, `services/core/workflows/{drafts.py,jobs.py}`, `services/core/db/tables.py`, `tests/voice/{test_adk_adapter.py,test_session_store.py,test_resume_pg.py}`, `pyproject.toml`, `infra/gcp/deploy.sh`. Existing tests were read, not executed as part of this analysis.

Installed SDK inspection: `google.adk.live._runner_utils`, `_live_llm_flow`, `live_request_queue`, `google.adk.sessions.database_session_service`, `vertex_ai_session_service`, `_buffered_session_service`, and runner event persistence. These observations apply to the installed/pinned versions above, not an assumed latest SDK.

Official documentation consulted on 5 Dec 2026:

- [ADK session objects and services](https://adk.dev/sessions/session/).
- [ADK state scopes, events and updates](https://adk.dev/sessions/state/).
- [ADK Live sessions and provider reconnection](https://adk.dev/live/sessions/).
- [Google managed Live session management](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/start-manage-session).

No runtime correctness, managed write delivery, handle expiry duration or new local database backend was empirically accepted by this analysis. No implementation, migration, deployment, staging-data edit or socket-budget reset occurred.
