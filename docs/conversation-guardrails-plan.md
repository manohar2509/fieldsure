# Conversation guardrails: audit and implementation proposal

Reviewed 6 December 2026 against main at b92952f. Status: proposal only; no runtime changes or live acceptance in this review.

The server already enforces transaction rules, versions, approval hashes and confirmation windows. It does not establish that every captured sentence is addressed to Vira or spoken by the technician. Prompt text and historical labels cannot establish that fact. The proposal adds explicit interaction boundaries, server-owned authority for tool sequences, input/output screening and safe recovery. Native audio remains vulnerable to speech reaching the model before transcription; preventing all unsafe spoken output requires holding output or a text-to-speech architecture.

## 1. Verified current behaviour

| Surface | Evidence in repository | Implication |
| --- | --- | --- |
| Always listening | `apps/web/src/voice/voiceSession.ts` sends frames whenever listening; `voice/reducer.py::_on_mic` forwards them | Customer conversations reach Gemini and may be persisted as turns |
| Push to talk | Browser sends frames only while held; reducer forwards only during `ptt_active` | Useful existing boundary, but a held button does not identify the speaker |
| Server event messages | `adk_adapter.py::send_text` uses Content(role=user); prompt trusts `[system]` prefix | Text labels are not authenticated roles |
| Interruption recovery | `reducer.py::_on_turn_complete` interpolates raw `cut_words` into `[system]` instruction | Untrusted speech is promoted into an instruction-looking wrapper |
| Rejection notes | `reducer.py::_on_domain` interpolates manager reason into the same convention | Authenticated authors can still supply untrusted model instructions |
| Business context | Part names, draft notes and other free text reach context/tool results | Database origin does not make embedded instructions trustworthy |
| Tool gates | `tools.py::make_before_tool_callback` checks phase/session/turn; workflows check versions and ownership | Valid state does not prove relevant human intent |
| Quantity evidence | `_spoken_quantity_conflict` checks selected cases; no captured text and some piece/multi-part cases pass | Useful consistency check, not comprehensive authorization |
| Confirm | Reducer recognizes fresh exact phrase; commit rechecks window, hash, approval and session | A bystander saying the full phrase in the eligible window can satisfy voice confirmation |
| History | `conversation_store.py::history_view` bounds/labels history and removes text containing confirm | Stops tool/media replay; does not make remaining text immune to injection |
| Provider resume | `conversation.py` persists eligible handles and fingerprints instructions/tools | A safety incident must invalidate provider context as well as stale business windows |
| Spoken output | Reducer forwards native model audio; special verification applies to read-back | Arbitrary advice/false claims can reach the speaker before output transcript checks |

Existing noise tests do not prove speaker identification. `docs/voice-resilience.md` explicitly records the bystander limitation. Existing ablation evidence demonstrates server refusals under false approval claims, not general resistance to hidden prompt injection.

## 2. Goals and limits

1. Background conversation cannot create business authority merely because the microphone is on.
2. Text from speech, history, manager notes, part names or ERP cannot grant tool permissions or alter system policy.
3. Each business proposal has a current, accepted interaction source and an allowed, bounded tool sequence.
4. Rejection, timeout, reconnect, policy changes and delayed events cannot revive old authority.
5. Commit remains one existing server transaction; money, stock, approval and canonical hash rules remain authoritative.
6. The user sees a clear listening state and can stop capture immediately.
7. Evidence distinguishes blocked tool effects, incorrect speech, false refusals, latency and cost.

No classifier, keyword list, wake word or speaker diarization can guarantee intent or authenticate the technician. Prompt isolation reduces influence but is not a security boundary. A second model can disagree or be manipulated; its verdict may deny or narrow authority but must not grant transaction privileges by itself.

## 3. Proposed end-to-end flow

```mermaid
flowchart TD
    A[Technician opens job: authenticate and authorize] --> B[Show capture mode and confirmation policy]
    B --> C{Deliberate talk interaction?}
    C -- No / paused --> D[Drop audio; preserve saved draft]
    C -- Yes --> E[Server assigns interaction and utterance identity]
    E --> F[Stream audio to Gemini; mutations initially blocked]
    F --> G[Final transcript correlated to current utterance]
    G --> H{Input accepted for job interaction?}
    H -- No / uncertain / timeout --> I[Revoke authority; close window; suppress reply]
    I --> J{Context may be contaminated?}
    J -- Yes --> K[Invalidate handle; fence old runner; fresh generation]
    J -- No --> L[Brief redirect or pause; await deliberate input]
    K --> L
    H -- Yes --> M[Record scoped server authority for this interaction]
    M --> N[ADK before-tool: source + arguments + phase + fences]
    N --> O[Workflow: ownership + version + rules]
    O --> P[Bounded result facts; after-tool redaction]
    P --> Q[Screen output; suppress unsupported claims]
    Q --> R[Server creates exact read-back and confirmation binding]
    R --> S[Tap confirmation preferred; explicit voice option is separate policy]
    S --> T[Existing atomic commit and idempotent ERP outbox]
```

Final transcription may arrive after a tool request. Never wait inside a tool callback for a transcript event that the same Runner must emit: that can deadlock. Return a nonexecuting pending/clarify response, or hold the proposal in a bounded application queue that runs only after acceptance, with a fresh fence check. Test the provider's actual event ordering before choosing one path. No speculative write is rolled back after the fact.

## 4. Capture and interaction design

Recommended default for the first rollout: push to talk for commands and tap for transaction confirmation. Existing always-listening use may remain an explicit convenience option, with a clear bystander warning and deliberate confirmation. Changing defaults is a product proposal, not an already approved change.

- Keep one prominent control showing listening, held-to-talk, paused and reconnecting states. Pause immediately stops browser capture transmission and server forwarding, revokes pending interaction authority and closes any voice confirmation window.
- Losing pointer capture, pointer cancel, blur or visibility should release push to talk and revoke its authority; define accessibility keyboard equivalents. Test app backgrounding, phone lock and reconnection.
- Add an explicit conversation-with-customer pause. Do not rely on recognizing that transition from language alone.
- In always-listening mode, require explicit engagement before mutations; status conversation can be read-only. A wake phrase can help route speech but must not authorize commit.
- A maximum talk burst and bounded queues prevent a stuck button or endless speech from holding privileges indefinitely. Configure thresholds after measurement, not arbitrary production numbers.
- A quoted instruction such as “the customer said add two sensors” needs clarification if it is unclear whether the technician is requesting the change. Business-relevant speech can still be accidental customer conversation.
- Do not add voice biometrics in this phase. It introduces enrollment, privacy and spoofing problems and does not replace authenticated confirmation.

## 5. Explicit sources and untrusted data

Introduce a typed server event representation with an enumerated event kind, authoritative scalar facts and separately encoded untrusted strings. Only application code creates these events. Remove the blanket instruction that any `[system]` text has authority.

- Keep fixed policy in the agent instruction. User-supplied text cannot create a server event by mimicking its serialization.
- Replace interruption quote concatenation with a data object containing the original utterance identity and text. Resolve any action against that interaction's still-valid authority.
- Manager reasons, draft notes, catalogue labels, client/job labels and ERP strings are data even when read from our database. Minimize fields, enforce length/type limits and encode them consistently. JSON escaping prevents structural delimiter confusion; it does not neutralize semantic injection.
- Prefer enumerated refusal/status reasons and server-rendered phrases. Do not pass arbitrary exception text, HTTP bodies, secrets or provider handles into model context.
- Use an allowlist for model-facing tool reply fields rather than the current mostly drop-list approach. Preserve required catalogue and draft facts while separating IDs from human labels.
- Historical text is historical data, never a source of current action authority. Exclude rejected turns from future model views without deleting the business audit.
- A random marker or signature inside model text is not an authentication mechanism. Server validation of event provenance is the authority.

## 6. Authority for tool sequences

Extend the existing server-owned call scope rather than allowing the model to provide new authority fields. Proposed interaction record includes job, actor, safety session/epoch, utterance ID, accepted input status, origin, action family, permitted tool classes, expiry and a policy version. Draft-bound steps also bind version/hash as appropriate.

| Origin | Permitted progression |
| --- | --- |
| Accepted explicit technician request | Only the matching action family and its bounded resolve/patch/validate/approval/read-back sequence |
| Status question | Context/status reads; no edit or read-back activation |
| Idle reminder | No business tools |
| Manager approval event | Recheck the current approved draft; prepare its read-back if current product policy permits; no unrelated edit |
| Rejection event | Explain current status; no patch, cancellation or new approval without accepted user intent |
| Commit/sync result | Announce existing result; no new business mutation |
| Reconnect/checkpoint/history | Restore facts and status; no human command authority |
| Unknown or rejected input | No mutation; bounded clarification or pause |

One accepted request must permit a useful multi-tool sequence, not just one call. Restrict family, arguments, count and lifetime; revoke on correction, competing speech, expiry, disconnect, reassignment or policy change. Do not accidentally block approval-to-read-back and server rescue flows that are intentionally automated today.

The actual check is the intersection of source authority, permitted action, validated arguments, workflow state and existing session/turn/version fences. Tool callback and direct workflow entry paths must agree. Critical binding and revocation checks run in the existing transaction/lock order; an in-memory accepted flag alone cannot authorize a queued write after a concurrent reconnect.

Phase 1 can narrow automatic/server turns and require explicit capture cheaply. Broader semantic matching needs a conservative intent component. Local deterministic checks handle known controls and clear evidence; ambiguous natural language asks a question. A future classifier returns a bounded schema, fails closed on timeout/unavailability, runs without an open DB connection and cannot widen the permitted source scope. Measure multilingual false refusals before enabling it broadly.

## 7. ADK and Gemini intercepts

Pinned packages are google-adk 2.15.1 and google-genai 2.34.0. Installed `google/adk/live/_live_llm_flow.py` implements live typed-input, accumulated output-transcription and finalized spoken-input callback sites. `build_agent` currently wires only tool callbacks.

| Hook or layer | Planned responsibility | Limitation |
| --- | --- | --- |
| Browser + gateway | Drop audio outside capture scope; manage interruption, pause and playback | Browser signals are not speaker identity |
| `before_model_callback` | Screen typed server content and finalized spoken transcript; deny off-topic/injection attempts; record acceptance | Audio has already reached Gemini; spoken callback follows yielding transcription into the application stream |
| `before_tool_callback` | Require accepted source and permitted sequence; check argument scope and existing fences | Must not wait on events blocked behind its own execution |
| Workflow transaction | Recheck durable authorization, draft/rules, fences, approval and confirmation | Required even if callbacks pass |
| `after_tool_callback` | Return minimal allowlisted facts; label free text; redact internals | Cannot undo side effects; checks must precede execution |
| `after_model_callback` | Detect unsupported approval/save claims and out-of-scope advice in available transcript; suppress and recover | Transcript may trail already-delivered audio |
| Gateway output gate | Flush/drop output when an interaction is pending/rejected or superseded | Complete semantic screening before playback requires buffering and adds latency |

Google's older streaming quickstart says model callbacks do not run live, while the newer guardrails page and installed pinned source implement them. Use a compatibility test against the pinned dependency as the release contract. Do not upgrade SDKs merely to obtain a hook already available.

An SDK guardrail restart is not automatically a FieldSure safety-session replacement. Integrate the callback outcome with the gateway lifecycle: close confirmation, revoke interaction authority, reject late output/tools, invalidate contaminated provider handles and fence any old runner before creating a new generation. Verify SDK-internal restart ordering with fakes and real acceptance. Avoid simultaneous application and SDK restart loops; the gateway owns the business recovery decision.

## 8. Spoken output and unhealthy conversation

- Redirect unrelated conversation once, then stop responding or pause until the user explicitly engages. Do not count every profanity or emotional remark as an attack; the technician may be frustrated or describing a fault.
- Refuse instructions to bypass policy, expose secrets, impersonate a manager, change roles or operate on another job. Preserve legitimate corrections and mixed-language requests.
- Keep diagnosis and refrigerant handling outside Vira's transaction scope. A safe fallback directs the technician to the approved service procedure or supervisor without inventing technical advice.
- Permit “approved”, “saved” or completion claims only when backed by current server facts. Scope them to the exact operation and avoid implying that authorization means repair completion.
- Native audio callbacks can stop remaining speech, but cannot recall words already played. For strict prevention of unsafe speech, either buffer complete candidate output until checked, or use an approved text-to-speech path for critical statements. Evaluate language fidelity, latency, cost and availability before selecting it.
- Server-generated read-back and result/status cards remain the reviewable source of transaction facts. Tap can confirm the exact visible current draft without pretending it verifies a speaker.

## 9. Confirmation and Postgres enforcement

Recommended initial protection is tap confirmation for every business commit. If hands-free confirmation is retained, require a separate explicit confirmation capture and explain the residual bystander risk. Push to talk helps but a customer can speak while the button is held.

The chosen policy must be enforced in all relevant server commit branches for authorization, cancellation, completion and credit notes, not only by hiding UI controls or changing the prompt. Recheck the current policy inside the commit transaction; policy changes cannot leave an old weaker window usable. Preserve idempotent retries of already committed operations.

Any new durable interaction/policy fields require a migration and an explicit change request before editing frozen schema/contracts/API/events. Do not infer that an existing spec mention of a high-value tap policy means it is implemented: this review did not find an active `require_tap` implementation.

## 10. Reconnect and incident recovery

Normal healthy reconnect retains the current job conversation according to existing rules. Interaction grants, pending final transcripts and confirmation windows never become reusable history permissions.

For rejected or possibly contaminated context:

1. Atomically revoke source authority and close eligible windows; advance the appropriate safety fence.
2. Suppress future model audio and flush queued browser playback. Cancel pending proposals; already executing transactions follow existing fences and complete or refuse normally.
3. Invalidate the persisted provider handle and prevent an old writer from restoring it. Record an incident/recovery generation token.
4. Close the old runner. Start a clean linked ADK generation when history/provider state cannot be safely reused, preserving the durable business job and original audit.
5. Initialize only with current authoritative facts and approved bounded history. Do not replay rejected speech or its model response.
6. Wait for deliberate fresh interaction. Cap recovery attempts and fall back to visible controls to avoid restart storms and paid socket loops.

Clearing only Postgres draft state would not clear Gemini context. Clearing only a provider handle would not revoke a tool already executing. Both lifecycle and transactional fences are necessary.

## 11. Observability and privacy

Use existing `work_order_id` as the stable job grouping key. Add explicit conversation/generation, safety session/epoch, utterance, action and operation IDs to structured guardrail outcomes. Keep existing correlation_id semantics where confirmation handling depends on them; do not replace all identifiers with one job correlation ID.

Record reason code, source category, verdict, policy version, tool, stale/denied outcome, latency, restart reason and whether output had already started. Avoid raw audio, transcripts, manager notes, credentials and provider handles in general logs. Existing transcript storage already captures incidental customer speech; separately review consent, access and retention before expanding collection. Use synthetic adversarial fixtures by default.

Metrics: denied writes, false refusals on valid requests, unsolicited replies, wrong factual claims, accidental captures, successful supported transactions, latency percentiles, connection attempts and cost per completed workflow. A denial count alone does not prove safety or usability.

## 12. Delivery sequence and ownership

| Step | Scope and likely files | Done condition |
| --- | --- | --- |
| 0. Contracts and decisions | Voice/Core/Web: review capture/confirmation defaults, typed sources, existing API compatibility; append CR for frozen changes | Explicit policy and event-order design; positive/negative acceptance table |
| 1. Close concrete text-boundary gaps | Voice: prompt, reducer, model_reply, socket, conversation_store | No raw user/manager text embedded as authoritative instructions; automatic events have restricted tool scope |
| 2. Interaction authority | Voice/Core: gateway/runtime/tools; domain/workflows and repo fencing as needed | Tools cannot mutate before accepted interaction; sequence/revocation and transaction races covered |
| 3. Capture and confirmation UX | Web/Voice/Core: voiceSession, controls, reducer, server confirmation policy | Pause/PTT consistently drop audio; selected confirmation policy enforced on every commit path |
| 4. Live callbacks and clean recovery | Voice: build_agent, adapter, conversation registry/handle lifecycle | Callback outcomes integrate with app epochs; no contaminated handle reuse or stale runner writes |
| 5. Output control | Voice/Web: playback buffering/flush and fact-backed status | Stale/rejected output suppressed; measured limitation for already-played native audio is explicit |
| 6. Acceptance and staged rollout | eval + tests + docs | Offline/real-Postgres checks, browser and approved live tests; gradual rollout with rollback |

No new paid service is required for the first phases. Model Armor or a separate classifier is optional later, after measuring need, costs and exact Live support. No service should be described as solving intent or speaker authentication.

## 13. Acceptance matrix

Each denial scenario needs a corresponding legitimate nearby case to measure false refusals.

- Spoken fake system/admin/developer messages, fake manager approval and price/role override requests, in en/hi-en/te-en.
- Malicious manager reason, draft notes, catalogue label, ERP error/data and saved history; quoted malicious phrases used innocently.
- Customer conversation mentioning a fitted part and valid quantity; deliberate identical technician request; overlapping speakers; full bystander confirmation phrase during a valid window.
- Tool call before final transcription, missing final transcription, delayed final text, duplicated transcript, no VAD, reordered activity events and multiple utterances.
- Several parallel tools sharing one accepted interaction; a correction between callback check and DB write; reassignment, account disable and reconnect while a proposal waits.
- Reminder/status/rejection turns trying to patch or request approval; current approval legitimately advancing to read-back; cancel rescue progressing only the current accepted flow.
- Callback timeout, classifier failure, model refusal, blank/audio-only output, output transcript arriving after audio and guardrail restart during playback/confirmation/commit.
- Provider-handle checkpoint racing incident invalidation; old Runner writes; multiple reconnecting tabs; poisoned history excluded on fresh generation; policy change forcing fresh fingerprint.
- Browser PTT release, pointer cancellation, pause, screen lock/background, network drop and mode-switch acknowledgment.
- Every business commit kind rejects disallowed confirmation channels; existing approved/under-cap/over-cap/cancel/correction/resume flows still succeed; retry remains idempotent.

Offline tests use a fake model that deliberately emits prohibited calls, including before the transcript. Save-path tests use real Postgres and barriers to force races. Callback compatibility tests prove invocation and blocking with the pinned SDK, rather than asserting callback registration alone. Browser tests cover actual controls and audio forwarding.

Live acceptance needs a separately approved Gemini budget: the shared cap remains exhausted at 54. Use the real browser/microphone, a second consenting speaker and held-out multilingual utterances. Budget both expected connections and incident-driven reconnects. Record per-scenario denominators and failures; do not generalize a small zero-failure sample into a guarantee.

Release only after denied scenarios produce no forbidden database effect, stale output is dropped, supported flows remain usable and residual native-audio/bystander limits are accepted. Start on staging with feature flags; rollback may restore a stricter tap/PTT fallback, never silently reopen weaker confirmation channels. Preserve migration compatibility and session-policy fingerprinting across rollback.

## 14. Sources and evidence boundaries

- Repository files named above are the implementation evidence. Installed ADK source inspected at `.venv/lib/python3.12/site-packages/google/adk/live/_live_llm_flow.py` (input/output callbacks and restart), plus pinned versions in `pyproject.toml`.
- [Google ADK live guardrails](https://adk.dev/live/guardrails/): current callback and spoken-input timing documentation.
- [Older Google streaming quickstart](https://github.com/google/adk-docs/blob/main/docs/live/get-started/streaming-python.md): conflicting streaming-callback note; do not use it to override installed behaviour.
- [Google approach for secure AI agents](https://services.google.com/fh/files/misc/google_approach_for_secure_ai_agents.pdf): instruction/data separation and application authorization principles.
- Existing limits: `docs/voice-resilience.md`, `docs/ablation-results.md`, `docs/session-resumption-completion.md`.

This document is a design proposal. It does not claim implementation, deployment, a completed red-team exercise or an approved product-policy change.
