# One job, one conversation: resumption proposal

Follow-up analysis, 5 Dec 2026. No implementation, migration, deployment, tests or live calls.
Preferred default: keep one durable ADK conversation per job and assigned technician; resume it after ordinary disconnects.
Use a fresh safety epoch for each application reconnection without changing that conversation's ADK ID.
Prefer an eligible Gemini Live handle; reconcile current business state with a small checkpoint rather than replaying Postgres transcripts.
Keep context bounded: resumption preserves context but does not make its input tokens free.

Implementation readiness review (6 Dec 2026): the direction is retained, but the contracts in [the end-to-end review](session-resumption-readiness-review.md) must be resolved and verified before rollout. Stable conversation identity alone is not a complete reconnect protocol.

Implementation progress: [the registry checkpoint](session-registry-implementation.md) records the local storage, job identity and browser readiness foundation on the analysis branch. Cross-connection ADK/provider reuse described below remains pending.

## 1. Correction to the earlier emphasis

A socket disconnect is not a new business conversation. Creating a new ADK session merely because the socket dropped is unnecessary for conversational continuity. The earlier [session-state audit](voice-session-state-analysis.md) correctly described the current code and separated safety epochs from conversations, but did not put job-scoped reuse strongly enough at the centre of the proposal.

The preferred design is **one active durable conversation for a job and its authorised technician**, with several physical voice connections over its lifetime. Start, Stop, idle pause, browser refresh, network loss and return to the job should normally retain this conversation. They must not automatically create another ADK history or business draft. An explicit conversation reset, ownership change, deletion/retention boundary or irrecoverable session record can require a new conversation generation.

This revises the proposed lifecycle, not the implemented architecture. Current code still uses a fresh ADK session ID at application renewal/reconnect. No existing safety rule has been changed.

## 2. Keep these three identities separate

| Identity | Recommended lifetime | Example |
|---|---|---|
| Job conversation / ADK session | Stable across ordinary disconnects for this job and technician | `(fieldsure, T-17, C-job-A)` |
| FieldSure safety session/epoch | New for each application-level voice restart | `L1/epoch 41`, then `L2/epoch 42` |
| Provider stream/resumption handle | Provider-managed checkpoints; may rotate or expire | Handle H1 resumes a stream; H2 replaces it |

The ADK session is the durable conversation record. The safety session is the permission to act in this particular live connection. Replacing the latter must not require replacing the former. A provider handle can restore cached conversational context; it is not either of those application identities.

Keep `app_name=fieldsure` stable. Use the authenticated internal actor as `user_id`, not a browser-supplied email. Allocate and persist a server-generated ADK session ID against `(environment, work_order_id, actor_id, conversation_generation)`. Do not infer ownership from an ID's spelling. Current tables do not contain this complete mapping, so a future migration/change request is required.

One job can be reassigned. ADK sessions belong to users, so do not hand a previous technician's session/handle to the next technician under another `user_id`. Preserve the job's business history and authorised handover summary; create the new owner's conversation partition. Manager and Ops views do not join the technician's voice session. This is the necessary boundary on “one session per job”.

An explicitly archived/reset conversation can remain linked to the same job as history. “One active job conversation” does not promise that one provider websocket, handle or stored record can live forever.

## 3. Preferred opening and reconnect flow

### First voice use on a job

1. Authenticate and check assignment/account status.
2. Find or allocate the job conversation mapping using an idempotent, concurrency-safe operation.
3. Acquire the active voice ownership/safety session. Preserve the existing one-active-voice-session-per-technician policy.
4. Create the ADK session only if it does not already exist. Verify any existing record belongs to this actor/job before reusing it; an arbitrary create failure is not proof it already exists.
5. Load a compact current business view once and seed server-owned ADK state.
6. Open the initial provider connection. No handle exists yet. Record eligible handle updates securely as they arrive.

### Ordinary reconnect, refresh, Stop/Start or return to the same job

1. Retrieve the same authorised conversation and ADK session; do not call unconditional `create_session`.
2. Give the new connection a fresh safety epoch and invalidate old confirmation windows. The job draft and its valid version/hash-bound approval are retained.
3. Read a small current business checkpoint from Postgres: job status, current draft ID/kind/version/hash, actual approval/phase, current ownership and relevant invalidations. This is a database read, not a transcript replay or an automatic model prompt.
4. Check provider handle eligibility and configuration compatibility. Prevent competing streams using the same handle.
5. Prefer a compatible handle. In the inspected ADK 2.15.1 implementation, supplying `RunConfig.session_resumption.handle` seeds the new live invocation and causes the flow to skip replaying saved contents to the provider.
6. Send a concise authoritative reconnect checkpoint at a safe boundary. Add changed facts or current draft lines when required. Do not resend the full conversation, all stock rows or all previous tool replies.
7. Resume normal interaction without a new-job introduction or another automatic approval/read-back request.

There must be one owner for the active ADK live runner. The current per-connection tools close over `SessionRuntime`, so a resumed runner must bind to the new connection's own runtime. Do not mutate a shared runtime so that old in-flight calls inherit the new epoch. Old calls retain their original lease/epoch/turn and must fail stale checks.

If an old runner may still be alive on another instance, a database lease alone does not prove its remote history writer has stopped. Handoff needs bounded shutdown/drain, stale-event tagging/filtering and an explicit takeover policy. Managed ADK appends and the Postgres ownership check are not one atomic operation. Until this is tested, do not blindly attach two runners to the same provider handle/session. Business fencing must remain effective even if old conversational events arrive late.

### Handle missing, expired, incompatible or rejected

Keep the same logical job conversation. Start a new provider segment and seed a bounded current context: current draft facts plus the pending clarification or a concise conversational summary when needed. Do not automatically replay the entire ADK event history. The pinned SDK can replay stored contents when a handle is absent, so selecting/filtering a bounded history view must be an explicit adapter design, not an assumed SDK default.

Fallback can use the ADK record when healthy, but business facts come from Postgres. Corrupt/deleted ADK records require a replacement session generation linked to the job. The product must still reopen the saved draft.

## 4. Avoid unnecessary context transmission

Three different operations have different costs:

| Operation | Gemini input tokens? | Use |
|---|---|---|
| Read current draft/version/phase from Postgres | No, unless data is sent to Gemini | Required reconnect reconciliation and transactional validation |
| Save ADK state/events | Not inherently a model call; backend storage/write costs may apply | Durable conversation and state projection |
| Send a snapshot, history or correction to Live | Yes, it becomes model context | Send only relevant current information |

Therefore the recommendation is **retain the conversation, validate against Postgres, send a small checkpoint and changes**. It is not “read nothing from Postgres” or “send the entire draft/history every time”.

Maintain separate concepts for current business revision, the projection revision in ADK, and context known to belong to a particular provider checkpoint. Draft version alone is insufficient: approval can change while the draft version stays the same. The future ordering token must cover business changes, not just material draft patches.

Do not equate a message queued locally with a message included in a provider checkpoint. A disconnect may occur after a patch commits but before its tool reply/context reaches Gemini. The resumed handle can point to older context. Unless checkpoint coverage is proven, send the compact current revision/phase checkpoint and enough current facts to repair that gap. A remembered version number without its current lines is not sufficient when those lines may never have reached the model.

During uninterrupted use, existing tool replies normally carry accepted changes. Avoid duplicating the same full snapshot in the tool reply, an after-tool message, a session-state dump and a later server injection. External manager decisions need one current outcome update. Lost-event recovery uses the database checkpoint, not repeated polling prompts.

## 5. What actually reduces cost

Google's Live pricing says the active context is charged again on each turn, including prior context within the window. Session resumption preserves that context; it is not a free or discounted prompt cache by itself. [Official pricing](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing).

Resumption can avoid greetings, repeated questions and application-side history reconstruction. Those are potential latency and workflow savings. But a long-lived context full of old speech and tool results can cost more per later turn than a short reconstructed summary. The same ADK session ID does not itself reduce input billing. [Live best practices](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/best-practices).

The local evidence in [context-diet.md](strategy/context-diet.md) already shows that tool schemas, carried tool replies and repeated turns dominate much of the text input. Its earlier measured reconnect summary was about 450 estimated text tokens, so avoiding that payload alone cannot establish an overall saving. Those historical measurements are not a benchmark of this proposed design.

Recommended policy:

- Keep one durable ADK job conversation even when provider context is compacted or replaced.
- Prefer resumption after a brief disconnect when context is still useful and reasonably bounded.
- Keep the existing lean prompt, schemas and tool replies; avoid redundant status/read calls merely to retell information.
- Use context-window compression, with model-appropriate thresholds selected by measurement. Do not depend on the model retaining exact approval/read-back details through compression.
- At a safe business boundary, permit a new compact provider segment if measured context growth justifies it. This does not create a new ADK job conversation.
- Close the physical stream on idle/pause/end and retain the stored conversation; do not keep billable voice work active for a whole day solely to preserve an ID.
- Do not add a second LLM call to “validate the model” on every turn. Existing deterministic checks are the primary action guard.

The comparison is total cost to complete the same successful repair, not bytes resent on reconnect. Measure modality-specific input/output tokens, context growth, model turns, clarification repetitions, latency, handle success and fallback rate. Validate whether usage fields are per-response or cumulative across resumed segments before summing them, to avoid double-counting. Keep the job conversation ID and provider-segment/connection IDs in cost records separately.

No numeric saving or optimal compaction threshold is established by this analysis. A future approved experiment should compare: current fresh-summary behaviour, persistent job session with handle resumption, and persistent job session with controlled compact provider restarts. All must pass the same safety/intent checks; failed workflows are not cost wins.

## 6. Intercepts: what to validate, and where

| Layer | Proposed use | Limit |
|---|---|---|
| Connection opening | Auth, assignment, conversation ownership, safety epoch, current checkpoint and handle compatibility | A valid conversation ID is not authorisation |
| Before tool callback | Check current phase/kind, active actor/session/turn, allowed tool and argument shape; return typed refusal when illegal | A pre-check alone has a race with a later business change |
| Workflow transaction | Recheck expected version, fences and business rules under the required database locks; perform mutation | This remains the final action authority |
| After tool callback | Record accepted projection, compact result and communicate current outcome | Never mirror an attempted/refused patch as saved; do not overwrite the model's stale arguments and retry |
| Before model callback | Lightweight checks of typed content or recognised spoken intent where the pinned Live path invokes it | Not a universal hook before every audio frame or before the model hears speech |
| After model callback / gateway | Detect contradictory status narration, interrupt/correct when possible; keep state-sensitive outcomes server-grounded | Transcript and audio can arrive at different times; cannot promise no incorrect audio was already heard |
| Confirmation/commit path | Existing server read-back, playback acknowledgement, fresh confirmation, revision/hash binding and one-transaction commit | No model or state callback can bypass this path |

FieldSure already has `make_before_tool_callback`, `make_after_tool_callback`, the phase/kind gate, workflow fence/version checks and the reducer. Reuse these; do not create a competing state machine inside ADK state.

Keep the lean tool declarations stable where possible. A current `allowed_tools` result and an enforcing callback can reflect a phase change without repeatedly rebuilding and resending all schemas. Merely setting `session.state["phase"]` does not lock a tool or update a running provider's instructions. Enforce the transition in the existing server gate and deliver any necessary compact context update.

The installed ADK 2.15.1 Live flow does implement model-callback screening for typed text, finished input transcripts and accumulating output transcripts. Some older documentation says model callbacks are absent from Live; that statement does not match the inspected installed code. Tests must pin the actual callback behaviour before relying on it.

For spoken input, the before-model callback sees the recognised transcript after audio has reached the model. Blocking can trigger a fresh provider restart to discard a reply in progress. Output blocking can also restart the provider. Such a restart should keep the job's ADK conversation. This is another reason not to equate conversation ID with provider connection. [ADK Live guardrails](https://adk.dev/live/guardrails/).

Keep checks lightweight and asynchronous where needed. Do not query the database for every audio/transcript chunk, and do not await slow history storage on the audio path. An event-driven dirty flag helps schedule context refresh; it is an optimisation, not permission to skip transactional validation or reconnect reconciliation.

### Meaning of “locked state”

Enforce the phase's allowed operations, rather than locking the whole job for its conversation lifetime. The existing gate intentionally allows correction during approval, after approval and during read-back. A material correction changes the version, supersedes approval and closes confirmation. Blocking every edit after approval would change the product and prevent legitimate corrections.

Manager waiting must not hold a database row lock or a transaction for 30 minutes. Use durable state, short transactions and revision checks. ADK database-session locks protect ADK persistence, not the business transaction. A model may still propose an illegal action; the server refusal is what prevents it from happening.

| Current authorisation-draft phase | What “locked” should mean |
|---|---|
| DRAFTING | Existing edit/validate/request paths; no direct commit tool |
| AWAITING_APPROVAL | Manager outcome required where policy says so; corrections remain possible and supersede the request |
| APPROVED | Approval binds to this draft/version/hash; correction is allowed but invalidates it |
| READING_BACK / AWAITING_CONFIRMATION | Correction interrupts/closes the old window; only fresh server-accepted confirmation can commit |
| COMMITTED | No rewrite of the committed repair; use the separate permitted cancellation/completion/credit workflows |

The gate also varies by draft kind. This table explains the authorisation flow; it does not replace the existing cancellation/completion/credit rules.

## 7. End-to-end scenarios under one job conversation

| Situation | Preferred behaviour |
|---|---|
| Disconnect during part clarification | Resume same conversation and eligible handle; retain question candidates, but recheck fitment and job scope before applying the answer |
| Draft saved; reply lost | Reconcile current revision; tell model what actually saved; reject replayed old-version patch |
| Manager approves while offline | Same conversation; inject current version/hash-bound outcome once; no full transcript replay |
| Technician changes an approved request | Existing correction path bumps version and supersedes approval; conversation remains the same |
| Disconnect during read-back | Same conversation, fresh safety epoch, old window closed; old playback/confirmation cannot commit |
| Commit completed; reply lost | Recover existing receipt; no second operation; keep conversation for status |
| Cancel unused parts after repair authorisation | Same job conversation; current draft kind/operation loaded from Postgres; normal cancellation gate and confirmation |
| Switch job A to B then return to A | Separate retained job conversations; close A's stream while on B; resume A after current authorisation/checkpoint |
| Manager wait reaches idle limit | Pause stream while preserving draft, approval and job conversation; resume after explicit Start |
| Server crashes | Same durable job conversation; eligible handle recovery or bounded provider fallback; never recover safety authority from history |
| Another browser starts the same technician | Existing single-active-session fencing; safe writer handoff/takeover required; no concurrent handle use |
| Reassignment | New owner's ADK partition; authorised business handover, no previous owner's provider handle |
| Explicit voice End / microphone Stop | End transport and confirmation eligibility; retain job conversation unless user explicitly requested conversation reset |
| Job completed or cancelled | Retain conversation as permitted for status/history; terminal gates control actions and retention controls eventual deletion |

No old audio or stored “haan confirm” may be replayed as a fresh confirmation when restoring provider context. Pending tool calls/results require deduplication/fencing; session resumption is not an exactly-once commit mechanism.

## 8. Local and cloud storage choice

Use the same job mapping and ADK identity contract in both environments:

- **Local durable development:** `DatabaseSessionService` on a separate local Postgres database/schema with the appropriate async driver and owned migrations. In-memory remains appropriate for disposable unit tests.
- **Cloud:** current managed `VertexAiSessionService`, with verified create/get, projected state, handle handling, bounded flush/close and observable persistence degradation.
- **Business state:** existing Postgres in both environments.

Session-service persistence and Live handle persistence are separate acceptance cases. A healthy ADK database does not prove the provider checkpoint is usable. The audit's missing state seed, factory database option and shutdown flush still need implementation; changing the ID policy alone does not fix those gaps.

## 9. Recommended implementation order, when authorised

1. Introduce/review persistent job-to-ADK mapping and separate ADK/safety/provider identifiers. Preserve role/assignment checks and current fencing. Specify the single-writer handoff policy.
2. Add real local durable ADK storage and lifecycle flush/close. Keep one backend choice per environment and observe degraded history writes.
3. Replace unconditional ADK creation with validated retrieval for the same job. Stop/end retains the job record; explicit reset creates a new generation.
4. Persist/retrieve compatible provider handles server-side, protect/redact their values, and add bounded fallback. Do not silently enable whole-history replay.
5. Add compact checkpoint/delta delivery and projection ordering. Cover lost tool replies and manager changes with unchanged draft version.
6. Reuse existing tool interception and workflow checks; add focused model/gateway checks only where timing and coverage are proven. Preserve read-back/confirmation and idempotency.
7. Review the current 480-second application renewal: prefer internal provider resumption for routine connection turnover, but retain explicit safety resets where required. Change the timer/epoch contract only after race and confirmation tests pass.
8. Measure successful full-job cost and continuity before selecting context compaction thresholds. Keep a small bounded fresh-provider fallback.

Acceptance must prove stable ADK identity across reconnects, new safety epochs, no duplicate draft/request/receipt, stale-call rejection, no old confirmation, correct per-job isolation, safe old-runner takeover, handle failure recovery, current approval status, bounded history transmission, callback coverage, shutdown flush and actual token accounting. Include Postgres failure and ADK failure separately. Do not spend live-run budget to validate these until a separate run is approved.

This is the preferred design direction, not a claim that the current code implements or has accepted it. It keeps job conversation continuity as the default while treating provider reconstruction as an exceptional or measured compaction path.

## 10. Evidence reviewed

Source baseline remains main `8a20ef2`; installed packages remain ADK 2.15.1 and google-genai 2.34.0. Read current `voice/{tools.py,adk_adapter.py,gateway.py,socket.py,reducer.py,usage_log.py}`, `domain/state/gate.py`, workflow draft/confirmation checks, the installed SDK's `_live_llm_flow.py`, and the earlier session-state audit. No application files were changed.

Official pricing, Live best-practices and ADK guardrails pages were checked on 5 Dec 2026. Those sources support billing/callback distinctions, not an unmeasured saving or an unlimited provider resumption lifetime. The earlier audit records the provider documentation's ambiguous expiry language; use eligibility/failure handling rather than promising indefinite resumption.
