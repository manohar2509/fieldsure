# Session resumption: implementation readiness review

Review date: 6 Dec 2026. Analysis only. Source: local branch based on main `8a20ef2`, ADK 2.15.1 and google-genai 2.34.0. No application change, test execution, deployment or live connection in this review.

Subsequent implementation progress and actual test evidence are recorded separately in [session-registry-implementation.md](session-registry-implementation.md); the source observations below describe the review baseline.

## Decision and limits

Retain one logical conversation for each job, technician and conversation generation. Renew application safety authority independently. Prefer ADK-managed provider resumption when eligible; support bounded reconstruction when it fails. Postgres remains business authority.

The direction is suitable for implementation planning. It is not yet a complete implementation specification or proof of race freedom. The unresolved contracts below are prerequisites. Existing resilience tests cover the current fresh-session design; they do not establish safety of reusing ADK history and handles across application reconnects.

## 1. Connection lifecycle and readiness

Final scope clarification: use ADK history/state for conversational continuity by default. Do not rebuild the transcript from Postgres on a successful resume. ADK persisted projection, Gemini provider checkpoint and authoritative business revision are three independently advancing records; equality between the first and third does not prove the provider received the latest tool result. Reconnect must check business authority, but need not resend unchanged draft lines when provider checkpoint coverage is established. Until that coverage is proven, use a small current checkpoint and the facts necessary to repair uncertainty. Do not promise zero context injection merely because the ADK session ID stayed the same. During normal uninterrupted conversation, tool replies and business events carry changes; do not query or inject full state per audio chunk or conversational turn. Keep mandatory workflow transaction checks.

Keep the initial implementation narrow: stable job conversation identity, reliable state persistence/retrieval, exclusive ownership, handle resumption with bounded fallback, and current confirmation fences. Cost-driven compaction and additional model validators follow only after baseline continuity is measured. Avoid adding another agent, model call or business state machine to solve reconnects. Before implementation, rebase/review against current main: this analysis branch's source baseline is older and must not be assumed to include subsequent fixes.

Specify explicit lifecycle states: disconnected, authorising, acquiring ownership, loading conversation, connecting provider, reconciling checkpoint, ready, reconnecting, draining, paused and failed. These are transport lifecycle concepts, not replacements for business phases. Define legal transitions and cancellation for each asynchronous operation.

Distinguish browser websocket open, server acceptance, provider setup and ready for live input. Current `voiceSession.ts` dispatches open after sending hello; `useVoice.ts` resets attempts on that action, before server/provider readiness. Repeated server rejection after a successful websocket handshake can therefore repeatedly reset the retry count. Add an explicit server readiness contract; reset retries only after meaningful readiness/stability, and cap total outage time as well as attempts. This is a protocol proposal requiring API review.

Gate microphone forwarding until the current attempt is ready. Any startup buffer must have a short bound and explicit discard behavior. Stop, job change or a newer attempt cancels the old startup and suppresses all its callbacks. Do not send old captured speech after a long reconnect. Show when speech was lost and invite the technician to repeat.

Use bounded exponential backoff with jitter and one retry owner at each layer. ADK owns provider reconnect within run_live; the application watchdog must not open another provider while that recovery is active. The browser owns browser-to-server retries. Stop, voice End, sign-out, permission refusal and ownership replacement cancel retries. Auth expiration may refresh once through existing auth handling; forbidden assignment/account status must stop, not loop. Rate limits and unavailable service need bounded backoff, not fresh-session creation storms. Verify actual retry count, delay and cancellation behavior of the pinned SDK rather than assuming its retries match the browser's policy.

## 2. Ownership and handoff protocol

Allocate the job conversation idempotently under a database uniqueness rule. Server chooses identifiers; client identifiers confer no access. Preserve the existing one-active-voice-session-per-technician policy across different jobs, tabs and instances.

Every live attempt owns an immutable actor, job, conversation generation, safety session/epoch and provider-attempt identity. Bind all tool invocations, handle writes, queued domain events, ADK appends and browser output to that attempt. Check ownership before side effects and before publishing output. A late old cleanup must close only its own attempt; it must never clear the replacement owner's registry or handle.

Use a short database transaction to acquire/replace ownership; never hold it during remote calls. A lease needs server-time expiry, heartbeat, compare-and-swap renewal and conditional release. Specify lock order relative to existing session/work-order/draft locks before adding registry locks; test both acquisition directions for deadlock. A partitioned old owner must fail closed on business writes when it cannot validate authority.

Remote provider termination and managed ADK appends cannot be made atomic with a Postgres lease. Therefore lease expiry alone is insufficient to prove exclusive remote ownership. Preferred normal handoff: fence old owner, request stop, drain bounded work/history, acknowledge termination, then attach new runner. If termination cannot be established, discard the old handle and use a new provider segment. If the session backend cannot prevent or filter old writer appends reliably, use an explicitly linked replacement ADK generation for that exceptional takeover, or defer takeover visibly. Do not claim strict single-writer history while attaching an unproven second runner to the same managed session. This narrows the ordinary same-session promise in the parent design.

## 3. Provider checkpoints and audio replay

Persist handle eligibility, update order, owner/attempt, configuration fingerprint and checkpoint metadata atomically in the application registry where feasible. Accept a handle update only from the current owner, with conditional monotonic replacement. Respect the provider's resumable flag, not merely a non-empty handle. Scope compatibility to environment/project/backend, model, prompt/tool schema generation, language, voice and input mode. A changed fixed setting requires a fresh provider segment when compatibility is uncertain.

ADK handles ordinary provider turnover within a live invocation. Cross-invocation handle capture/reuse remains FieldSure work. The adapter currently drops resumption control information from its translated events. Use a narrow supported adapter integration rather than a second provider websocket implementation. Redact handles in application and SDK logging, remote history exports and diagnostics; define retention and access controls.

The provider's transparent checkpoint index concerns messages consumed into context. It is not a Postgres commit acknowledgement, playback acknowledgement or permission to run a tool again. Audit whether the pinned ADK/genai path buffers and replays unacknowledged input; do not assume transparent mode alone guarantees lossless audio. Choose a single replay owner. Never independently replay the same queue in the browser and server.

For an application disconnect, default to discarding uncertain audio and requesting repetition. A reconnect must never treat a transcript from the old stream, replayed audio or restored history as a fresh confirmation or a new spoken quantity. Require current-attempt capture provenance and a new speech boundary. A provider continuation inside the same invocation also needs replay/duplicate coverage in tests; do not assume a fresh transcript event means fresh speech.

Flush old playback on reconnect/interruption; reject audio, transcripts and playback_done from obsolete generations. Provider output not heard by the technician cannot stand in for completed read-back. Resume conversational context without resuming an old confirmation window.

## 4. In-flight actions and uncertain outcomes

Separate a requested action, database transaction, committed result, delivered tool response and model acknowledgement. Cancellation of a Python task does not necessarily cancel its database thread or remote append. Drain tracked tasks within a bound; after timeout retain an uncertain-outcome marker and recover from authoritative state. Do not report a timed-out operation as definitely unsaved.

Do not automatically execute pending function calls restored from ADK history. Fence them to their original attempt and expected version. A repeated call ID is not sufficient deduplication across provider segments; define operation identity and existing workflow idempotency for each mutating tool. Audit patch, approval request, cancellation, read-back preparation and commit separately. Version fencing protects many retries, but is not proof that every side effect is idempotent.

If a tool saves and its reply is lost, reconcile current state and return the actual outcome. Never rewrite expected_version and retry the model's old proposal. If confirmation commits while reconnect waits on the session lock, that valid transaction may finish first. The replacement then retrieves the receipt. If replacement wins first, the old confirmation must fail stale. Preserve this existing lock-based ordering rather than promising reconnect always cancels a valid transaction already executing.

## 5. Checkpoint, history and external events

Read a consistent checkpoint containing job status, actor assignment, draft kind/id/version/hash, approval outcome and confirmation invalidation. Include a business ordering revision that changes for manager decisions and other material context changes even when draft version does not. Specify how this revision is written in the same transaction as those changes; timestamps alone are not a reliable total order.

Subscribe before reading the checkpoint, buffer relevant events during opening, then reconcile by revision before ready. Events can be duplicated, missed, reordered or arrive from the old owner. Ignore already-covered events, apply newer ones monotonically, and recover revision gaps by reading a current snapshot. On event-bus reconnect also reconcile; subscription-first alone does not guarantee delivery. A manager approval must bind the current draft hash/version before narration or preparation of confirmation.

ADK state is a server-owned projection. Seed/update it through supported persisted deltas; label its revision and degraded status. Never mirror a refused patch as saved. Direct state mutation does not guarantee persistence or alter the already-open provider instructions. Prefer one compact tool reply or domain update per accepted outcome, with a reconnect checkpoint when coverage is uncertain.

Define the bounded-history adapter mechanism before implementation: retaining the same ADK ID without a valid handle can cause SDK history replay. Keep full archival events separate from the selected model input. Do not delete history merely to shorten prompts. Choose and test a supported history view/filter or adapter extension in the pinned version. If no safe supported mechanism exists, record that limitation and use an explicitly linked replacement generation rather than silently sending unbounded history.

## 6. Failures and security boundaries

| Failure | Required outcome |
|---|---|
| Postgres unavailable | No mutation or confirmation; report uncertainty for already-running transactions; bounded reconnect |
| ADK storage unavailable | Existing active voice may continue under the documented degraded policy; flag missing durability; do not claim cross-process conversation recovery |
| New remote ADK create times out | Resolve by known identifier/get before retry; distinguish not-found, forbidden, transient failure and conflicting ownership |
| Buffered append/flush fails | Observe degradation; bounded drain; do not certify full history or use it as business authority |
| Handle absent/rejected/expired | One bounded fallback path to fresh provider context; no loop repeatedly trying the same bad handle |
| Crash between handle save and event save | Reconcile Postgres; handle and ADK log are independently incomplete checkpoints |
| Crash after business commit | Recover receipt/outbox outcome, without replaying the transaction |
| Account disabled/reassigned/signed out while connected | Invalidate active authority and stop output/actions; require current auth on takeover |
| Language/input mode/prompt/schema changes | Explicit compatibility decision and fresh provider segment when needed; retain logical job continuity |
| Job switch during startup or retry | Cancel old attempt; no old job audio, reply, handle or tool reaches the new job |
| Hidden tab/phone lock/audio device failure | Bound retries/capture; flush uncertain playback; confirmation remains closed until fresh successful read-back |
| Process shutdown/deployment | Mark draining, refuse new starts, stop admission, fence/release only owned attempts, bounded task/history drain; startup recovery handles forced termination |

The current socket validates JWT and assignment at opening. The implementation audit must prove account disable, reassignment and logout affect already-active actions as required; a valid old JWT or ADK user_id must not preserve authority. Authenticate and scope every registry read. App name alone is not isolation between staging and production; separate backend namespace/project/session identifiers appropriately. Local DatabaseSessionService needs its own async driver/schema lifecycle and the same ownership tests as the cloud backend.

## 7. Validation gates and delivery order

### ADK interception contract for business operations

Use the framework's existing callback chain, with one owner for each check. Current wiring supplies before_tool_callback and after_tool_callback on one LlmAgent. The former checks phase/kind and session/turn fences; the latter compacts replies. Model callbacks, persistent draft state projection and a global plugin are not currently wired by this adapter. Do not describe these planned extensions as implemented.

| Interception point | Intended responsibility | Required restriction |
|---|---|---|
| Connection gateway | Authentication, job scope, readiness, immutable attempt identity, current input provenance | A callback on the agent does not run for every websocket/control frame |
| Before agent | Optional lightweight invocation diagnostics | It is not a hook for each spoken turn; do not use it as business authorisation |
| Before model | Fast deterministic screening of typed messages and finished spoken transcripts where supported | Spoken screening occurs after provider audio receipt; never infer tool intent authorisation solely from it |
| Before tool | Existing phase/kind gate, active attempt and invocation turn, typed denial and correlation | Return a ToolError-shaped result to skip execution; do not repair stale arguments, change expected_version or execute an alternative write |
| Tool wrapper/workflow | Validate typed arguments and captured speech, then call existing business workflow | Bind actor/job/attempt from server context; model may not select another user's authority |
| Workflow transaction | Final ownership/version/approval/policy/stock checks and atomic mutation | Callback success is not a lock held until commit; recheck under established transaction locks |
| After tool | Compact/redact actual result; project committed facts through supported state deltas; record outcome | Failure here must not turn a committed write into an apparent retryable failure or roll back by inference |
| After model | Optional lightweight contradiction detection from output transcript, correction/interrupt when appropriate | Some audio may already be delivered; cannot certify all narration before it is heard |
| After agent / runner close | Invocation metrics and bounded drain coordination | Not guaranteed after process death; not the only place to persist a business fact or provider handle |
| Runner event adapter | Handle/control/usage events, current-attempt filtering and lifecycle signals | Do not drop control events needed for cross-invocation resumption; never log raw handles |
| Reducer / playback gateway | Barge-in, playback identity, freshness, arming/closing confirmation and server submission | ADK tool confirmation or model approval must not replace the existing server confirmation protocol |

Use supported CallbackContext/ToolContext state changes, or explicit EventActions.state_delta appended by the session service, for the server-owned projection. Verify persistence and event order in the pinned Live path. Do not return an ADK session-state dump after every callback. Store draft identity, revision and accepted compact facts; the normal tool reply already tells Gemini the result. A state delta by itself does not update a running provider's rendered instructions.

Before-tool checks currently open their own short transaction. A manager decision or material patch can occur between that check and workflow execution. The transactional recheck is essential. Also capture immutable invocation identity before awaiting work: current closures read mutable runtime.session_id and runtime.response_turn. The reconnect implementation must not let an old callback acquire a replacement epoch or a newer turn by reading changed runtime fields later. Audit framework concurrent tool execution; dependent calls based on one version must not be silently reordered or upgraded. Let expected-version/phase rules reject stale proposals; require explicit dependencies for any future batch API.

When a workflow commits but after-tool projection/history writing fails, preserve the business result and mark session projection dirty. Recover projection from current state; do not rerun the write. Conversely, a refused call must not advance the projected draft. Cancellation and transport exceptions can leave outcome unknown: recover by existing operation identity/state before returning a claim that nothing saved. Trace proposed, refused, committed and delivered separately, without leaking full speech or handle values.

For example: while approval is pending, prepare_confirmation is rejected by the phase gate. After the matching manager approval arrives, the workflow still validates the exact draft/version/hash. If the technician then changes quantity, the patch invalidates the approval/window in Postgres; after-tool updates the projection and sends the accepted new version. A stale resumed prepare_confirmation remains refused even if ADK remembers the old approval. The permitted correction must not be blocked merely because the prior draft was approved.

Keep business validation in the existing domain/workflow implementation. A plugin is optional later for shared tracing/redaction across agents; one agent already has callback wiring. Do not duplicate the same gate in a plugin and agent callback, and test plugin/callback precedence if introducing one. Do not add a second model call on every utterance to enforce deterministic business policy. Official references: [Live guardrails](https://adk.dev/live/guardrails/), [callback semantics](https://adk.dev/callbacks/types-of-callbacks/), [persisted session state](https://adk.dev/sessions/state/), checked 6 Dec 2026. Actual acceptance must verify callback short-circuiting, refusal result handling, concurrent calls, state deltas, error/cancellation outcomes and audio timing in the pinned SDK.

First specify the registry fields/uniqueness, ownership handoff, readiness messages, error/retry categories, checkpoint revision, bounded history mechanism and input provenance. Write change requests for frozen schema/API changes before implementation. Do not remove the existing timed renewal until ADK turnover, mode changes and confirmation behavior are demonstrated on the actual adapter.

Implement in independently reviewable stages: identity and registry; storage retrieval/flush; lifecycle/readiness and bounded retries; handle capture/compatibility/fallback; checkpoint/history selection; event reconciliation; confirmation provenance and side-effect recovery. Use feature flags with a fresh-provider fallback. Rollback must fence old owners and preserve drafts/receipts; it must not erase session mappings or reactivate old windows.

Future acceptance must use deterministic barriers at actual race boundaries, with positive and negative cases:

1. Simultaneous first opens allocate one active mapping; two instances cannot both own business authority. Test takeover during delayed remote create, append, handle update and cleanup.
2. Drop before hello, after auth, before ready, mid-utterance, during tool execution, after database commit, during read-back, at playback_done and during confirmation commit. Repeat with abrupt process death.
3. Replayed old confirmation/transcript/quantity and duplicate function calls cannot produce new actions. Duplicate tap/voice still yields one receipt.
4. Manager decision before/during/after checkpoint, missed/reordered events and correction after approval all converge on current database truth.
5. Invalid handle, resumable=false, provider go_away, retry exhaustion, quota limits, model/config change and storage outage recover within specified bounds without competing streams.
6. Stop/job switch/unmount/logout during any await cancels reconnect and suppresses stale output. A websocket that repeatedly opens but fails server acceptance eventually stops retrying.
7. Local Postgres-backed ADK and managed-session contract tests establish create/get/delta/flush semantics; a process restart must retrieve the intended conversation. Validate remote custom identifiers and buffered event order.
8. Instrument fake-provider traces to prove bounded initial/history payload, no duplicated injection, at most one current owner and no unexpected session creation. Run real Postgres concurrency tests for fences, lock order, revision and operation deduplication.
9. Only after offline gates pass, perform separately authorised staging runs on the pinned model/SDK, including provider turnover and a real browser reconnect. Fake tests cannot establish provider handle/audio behavior. Measure full successful workflow cost, reconnect latency and context growth.

Record correlated conversation generation, safety epoch, provider attempt, checkpoint revision, readiness stage, retry reason, stale rejection, handle eligibility (never value), persistence degradation, drain timeout and recovered operation ID. Declare pass criteria before staging: no duplicate business operation, no stale confirmation accepted, no cross-job/user context, bounded retries/history and recovery to the saved draft. No finite test suite proves the absence of all race conditions; these invariants and controlled concurrency evidence make the safety claim assessable.

## Evidence

Read `voice/{socket.py,gateway.py,adk_adapter.py,session_store.py}`, `db/repo/sessions.py`, web `voice/{useVoice.ts,voiceSession.ts}`, existing `docs/voice-resilience.md` and the installed SDK live flow. Official pages rechecked on 6 Dec 2026:

- [ADK Live sessions](https://adk.dev/live/sessions/): ADK owns provider reconnect; application owns client reconnect. SDK resumption and application recovery are different boundaries.
- [Google Live session management](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/start-manage-session): resumable handle updates and transparent checkpoint indexing. These are provider context features, not business exactly-once guarantees.
- [ADK Live guardrails](https://adk.dev/live/guardrails/): spoken input screening follows audio receipt; resumed instructions retain their rendered context. Server tool/workflow checks remain necessary.
