# Technician journey and state map

This is the reference map for the technician flow, audited on 5 December 2026.
Postgres decides the transaction phase; the microphone, job and ERP each have their own state.
First use introduces Vira in the saved language. Resuming reports the current phase and waits.
Stopping voice never cancels a repair. Manager approval never commits one.
See [transaction-flow.md](transaction-flow.md) for the earlier audit and its scenario evidence.
The reusable deployed acceptance protocol and current execution record are [technician-flow-acceptance.md](technician-flow-acceptance.md) and [technician-flow-acceptance-staging-2026-12-05.md](../eval/rehearsal/results/technician-flow-acceptance-staging-2026-12-05.md). The protocol covers the whole business lifecycle; an item is accepted only with a recorded PASS on the named build. The baseline rehearsal count at publication was 28/30; the acceptance run record reports the later count of 38/50.

## 1. Entry, preferences and first conversation

```mermaid
flowchart TD
    Login[Ops-invited account signs in] --> Role{Technician role?}
    Role -->|Yes| First{First use on this device?}
    Role -->|No| Own[Open the account's own role screen]
    First -->|Yes| Language[Choose profile language and await successful save]
    Language --> Device[Choose device settings and microphone mode]
    Device --> Home[Technician home]
    First -->|No| Home
    Home --> Assigned[Open assigned job or atomically claim an available job]
    Assigned --> Job[Job screen loads authoritative context and draft]
    Job --> Start[Technician presses Start]
    Start --> Mic{Microphone available and permitted?}
    Mic -->|No| Error[Show specific problem and retry control]
    Error --> Start
    Mic -->|Yes| Hello[Open socket with selected microphone mode]
    Hello --> Profile[Server reads saved language and current job state]
    Profile --> Kind{Existing job conversation or draft?}
    Kind -->|No| Greet[Introduce Vira and explain repair assistance in saved language]
    Kind -->|Yes| Resume[Say current phase and wait for the technician]
    Greet --> Listen[Listen in selected mode]
    Resume --> Listen
```

Opening the page alone does not activate microphone capture. First use on a device is a web
walkthrough; the voice introduction belongs to the first conversation on a fresh job. A job
without a draft can still have earlier conversation, so draft absence alone is not proof that
this is a first conversation. Completed and cancelled work orders always take precedence over
an empty or old draft.

| Preference | Authority | Required behavior |
|---|---|---|
| Language | Saved technician profile, read on the server for every session | English, Hinglish or Telugu-English for the greeting, normal replies and recovery. Read-back remains the server's exact wording. Save must succeed before a new language session starts. |
| Microphone mode | Device preference | Continuous listening or push-to-talk. Initial hello uses the selected mode; a change during connection must reach the new session too. |
| Noisy place | Device preference | Does not silently change microphone mode. |
| Sound, vibration, bright sun | Device preference | UI cues and presentation; they cannot change approval or confirmation rules. |

A language change stops capture, saves the profile, and resumes the same job in a new session
only if voice was wanted and the technician has not since stopped, navigated away or signed out.
A mode change starts a new session epoch because Gemini activity detection is session config.
Mode changes wait for a safe boundary during read-back or confirmation. A replacement session
closes old confirmation windows and rebuilds context from Postgres.
The selected preference and the effective server mode are distinct while switching. Show
"Switching microphone mode", pause outgoing microphone audio, and keep Stop available until
the server acknowledges the requested mode. Keep playback and tap confirmation available.
Repeated selections use the latest preference; an old acknowledgement cannot activate an
unwanted mode. A mode preference selected before the initial server acknowledgement is queued
locally so the initial acknowledgement cannot be confused with a completed mode change.

## 2. Repair transaction

```mermaid
stateDiagram-v2
    [*] --> IDLE: No current draft
    IDLE --> DRAFTING: Technician describes repair; server accepts patch
    DRAFTING --> DRAFTING: Clarify, select source, correct or validate
    DRAFTING --> AWAITING_APPROVAL: Warnings require manager; request succeeds
    AWAITING_APPROVAL --> APPROVED: Manager approves exact version and hash
    AWAITING_APPROVAL --> DRAFTING: Manager rejects exact version and hash
    DRAFTING --> READING_BACK: Validated; no manager needed; prepare read-back
    APPROVED --> READING_BACK: Prepare server-written read-back
    READING_BACK --> AWAITING_CONFIRMATION: Full playback ends and critical text matches
    AWAITING_CONFIRMATION --> COMMITTED: Fresh accepted confirmation or valid tap; transaction commits
    READING_BACK --> DRAFTING: Interrupted, expired or session replaced; no matching approval
    READING_BACK --> APPROVED: Interrupted, expired or session replaced; matching approval
    AWAITING_CONFIRMATION --> DRAFTING: Window closes; no matching approval
    AWAITING_CONFIRMATION --> APPROVED: Window closes; matching approval
    APPROVED --> DRAFTING: Material correction supersedes approval
    AWAITING_APPROVAL --> DRAFTING: Material correction supersedes request
    COMMITTED --> DRAFTING: Explicit cancellation, completion or credit-note proposal
    DRAFTING --> CLOSED: Draft superseded or cancelled
```

The diagram omits the correction arrows from the two read-back phases for readability: a
material correction there also closes the window, bumps the version and returns to DRAFTING.
The rejected version cannot be resubmitted unchanged. A correction must produce a new version.
Validation blockers must be resolved before approval or read-back. Manager approval applies
only to the exact draft id, version and canonical hash; it does not spend money.

The server writes each read-back. Voice confirmation arms only after successful playback and
accepts one fresh explicit confirmation within 30 seconds. At most two spoken read-back prompts
are allowed per version; further preparation opens a tap-only path. A tap still needs its own
valid current window and exact draft binding. There is no model commit tool.

```mermaid
sequenceDiagram
    participant Tech as Technician and Vira
    participant Core as Core and Postgres
    participant Manager
    participant Ops
    participant Worker
    participant ERP as ERPNext
    Tech->>Core: Patch and validate with expected version
    Core-->>Tech: Authoritative draft, reasons and allowed next tools
    opt Manager required
        Tech->>Core: Request approval of current version
        Core->>Core: Persist request, action and event atomically
        Core-->>Tech: Waiting for manager
        Core-->>Manager: Event triggers pending-list reload
        Core-->>Ops: Event triggers phase and aggregate reload
        Manager->>Core: Approve exact version and hash
        Core-->>Tech: Recorded approval and event
        Core-->>Ops: Event triggers authoritative reload
    end
    Tech->>Core: Prepare read-back when flow permits
    Core-->>Tech: Server-written read-back and unarmed window
    Tech->>Core: Playback done and critical text matches
    Core->>Core: Arm window for fresh confirmation
    Tech->>Core: Explicit fresh confirmation or valid tap
    Core->>Core: One transaction: confirmation, stock, receipt and outbox
    Core-->>Tech: Saved receipt, ERP PENDING
    Core-->>Ops: Committed event and receipt
    Worker->>Core: Read committed outbox event
    Worker->>ERP: Lookup event id before creating records
    ERP-->>Worker: Existing or created record references
    Worker->>Core: Record SYNCED or retry/failure outcome
    Core-->>Tech: Receipt sync update
    Core-->>Ops: Receipt sync update
```

An ERP retry happens after the business commit and never asks the technician to confirm the
same transaction again. A failed delivery remains visible and must not be described as synced.

## 3. What each screen and the voice must mean

| Authoritative draft phase | Technician and Vira | Manager | Ops |
|---|---|---|---|
| IDLE | No draft yet; invite repair details on first conversation | No pending approval | Job can be open with no draft |
| DRAFTING | Draft in progress, or current rejection with a correction needed | No pending request for a rejected or superseded version | Draft in progress; do not call an unanswered request drafting |
| AWAITING_APPROVAL | Waiting for manager; show exact reasons | Pending request for this version and hash | Waiting for manager |
| APPROVED | Approved and ready for read-back | Decision recorded; no longer pending | Approved; do not keep counting it as waiting for manager |
| READING_BACK | Read-back being prepared or played; no voice confirmation yet | Decision remains recorded | Read-back stage |
| AWAITING_CONFIRMATION | Waiting for explicit confirmation or tap | Approval is not a commit | Waiting for confirmation |
| COMMITTED | Receipt saved; show ERP delivery separately | No pending approval | Saved transaction, with its actual ERP status |
| CLOSED | Draft closed; show work-order outcome | No pending approval | Closed draft and actual work-order outcome |

`work_orders.status` is the job lifecycle, `drafts.status` is a coarse stored draft status, and
`derive_phase` combines the draft with current approvals and unexpired confirmation windows.
An in-progress work order can legitimately have a draft waiting for approval. A screen must
label these separately. The coarse stored status must never be used to infer an approved draft
is still waiting for the manager. ERP PENDING or SYNCED describes delivery after commit, not
manager approval or technician confirmation.

The Ops aggregate has no separate approved bucket in its current contract. Its "Draft in
progress" bucket includes approved drafts waiting for a read-back; the widget now explains
this. Detailed job and draft cards retain the exact APPROVED phase. The aggregate applies
draft stages to open jobs; follow-up drafts on authorised jobs remain under the job's lifecycle
bucket. For those, read the detailed draft phase and the manager queue rather than inferring
the phase from the aggregate.

## 4. Resume and interruption contract

| Entry state | Opening behavior | Forbidden automatic action |
|---|---|---|
| Fresh job, no earlier conversation | Introduce Vira as the repair assistant and explain how to help, in saved language | Inventing parts, approval or a saved repair |
| Earlier conversation, no draft | Report no draft yet and wait | Repeating first-use introduction as if history did not exist |
| DRAFTING | Say drafting and current version; wait | Validate, request approval or start read-back just because the session opened |
| AWAITING_APPROVAL | Say waiting for manager and current version; wait | Say approved, send duplicate request or ask for confirmation |
| APPROVED | Say approved and ready; wait for the technician to continue | Unsolicited read-back or asking for confirmation |
| READING_BACK / AWAITING_CONFIRMATION | Close old window, derive actual remaining phase, report it and wait | Reuse old nonce, arm old audio or confirm from old speech |
| COMMITTED | Say saved; report receipt or sync only as recorded | Ask to confirm the saved transaction again |
| Completed / cancelled work order | State terminal job outcome | Offer to edit or confirm a closed repair |

A manager decision arriving during an already active conversation is distinct from opening a
session after that decision. The active event may advance the approved read-back flow. A resume
must not treat a historical decision as a new instruction to speak a read-back.

## 5. Microphone and connection lifecycle

```mermaid
stateDiagram-v2
    [*] --> Off
    Off --> Connecting: Explicit Start
    Connecting --> Listening: Hello accepted; continuous mode
    Connecting --> PTTReady: Hello accepted; push-to-talk mode
    PTTReady --> PTTRecording: Hold microphone or explicit tap start
    PTTRecording --> PTTReady: Release hold or explicit tap stop
    Listening --> Paused: Fresh spoken pause/stop or explicit Stop
    PTTReady --> Paused: Explicit Stop
    PTTRecording --> Paused: Fresh spoken pause/stop or explicit Stop
    Listening --> Ended: Explicit end-session command
    PTTRecording --> Ended: Explicit end-session command
    Paused --> Connecting: Explicit Start
    Ended --> Connecting: Explicit Start
    Listening --> Reconnecting: Unexpected disconnect
    PTTReady --> Reconnecting: Unexpected disconnect
    PTTRecording --> Reconnecting: Unexpected disconnect
    Reconnecting --> Connecting: Bounded retry while page visible
    Reconnecting --> Off: Stop, navigation, sign-out or exhausted retries
    Connecting --> Off: Permission or device failure
```

Controls require a fresh finished technician utterance. Quoted commands, negation, partial
transcripts and delayed speech are not session controls. Explicit repair cancellation belongs
to the transaction flow and must not be mistaken for stopping the microphone. Pause and end
release capture and playback, close the live session and confirmation window, cancel reconnect,
and leave the repair untouched. Starting again creates a fresh session.

PTT release and interrupted gestures must stop recording reliably. Pointer cancellation,
leaving the button and losing focus are not taps and must never latch recording on. In PTT
mode Vira cannot hear a stop command while the technician is not transmitting audio; the
visible Stop control is always available.

| Action | Examples recognized as whole utterances |
|---|---|
| Pause capture | `stop`, `pause`, `please stop`, `stop listening`, `stop voice`, `stop talking`, `stop speaking`, `pause listening`, `pause voice` |
| Pause capture, Hindi | `ruko`, `रुको`, `बस`, `sunna band karo`, `सुनना बंद करो`, `awaaz pause karo` |
| Pause capture, Telugu | `aapu`, `ఆపు`, `vinadam aapu`, `వినడం ఆపు`, `vinadam aapandi`, `వినడం ఆపండి`, `voice pause cheyyi` |
| End session | `end session`, `end voice session`, `session band karo`, `voice session band karo`, `session mugincu`, `voice session aapey` and parser-listed native-script forms |

The exhaustive parser is `services/core/understanding/session_commands.py`. Negations such as
"don't stop", a repair request such as "cancel the gas", and combined instructions are not
whole session commands. Do not expand this list with substring matching.

## 6. Concurrency and recovery rules

| Boundary | Required invariant |
|---|---|
| Approval request | Persist status, action and event in one transaction; report success only after it succeeds. |
| Manager decision | Bind exact version and hash; duplicate same decision is idempotent, conflicting or stale decisions fail. |
| Material correction | Increment version and supersede approval and confirmation before any new confirmation can succeed. |
| Snapshot refresh | One request per resource lifetime; queue another refresh for intervening events. An old screen's response cannot populate a later visit. |
| SSE reconnect or JWT rollover | Reload authoritative snapshot; events are refresh signals, not a second source of business state. |
| Window expiry | Recompute phase from the clock even when no event arrives. |
| Language/mode switch | Fence old session; preserve explicit Stop and avoid a late unwanted restart. |
| Rapid mode changes | Retain the latest requested target, including a change back to the effective mode; finish one deferred renewal to acknowledge it. Keep provider/disconnect renewal reasons and deadlines. |
| Commit | Lock live session, work order, draft, policy, sorted inventory and confirmation in order; one operation id returns one receipt. |
| ERP delivery | Outbox only; lookup by FieldSure event id before create; retries do not duplicate records. |

## 7. Evidence and follow-up

Implementation from `codex/technician-flow-audit`, based on `origin/main` at `d319220`, is
merged into main at `70f1dd8` and deployed to staging. Publication evidence is in section 8.

| Finding | Change | Regression evidence |
|---|---|---|
| Fresh greeting only named Vira and asked what to add | Explain repair-assistant purpose, parts, coverage, stock and approval help in saved language | `tests/voice/test_resume_continuity.py`, `test_socket.py` |
| Draft resume asked for edits; general system prompt encouraged tools before speech | Status-only resume and corrected prompt priority; opening read-back blocked on the server until fresh finished real speech or a matching live awaited approval | `test_resume_continuity.py`, `test_gateway.py`, `test_tools_schema.py` |
| Renewal could overwrite a live approval unlock; a 10-second command timer also restricted repair speech | Capture opening state before worker execution, replay approval events after snapshot capture, and accept long finalized current-turn requests | `tests/voice/test_resume_pg.py`, `test_gateway.py` |
| Previous conversation with no draft looked like a first opening | Use saved turns to distinguish a return from a first conversation | `test_resume_continuity.py` |
| Natural stop phrases were deliberately ignored | Explicit multilingual whole-utterance pause forms; existing fresh-burst and cancellation separation retained | `tests/voice/test_session_controls.py` |
| Mode change during connection was lost; UI reset selected PTT to listening | Update connecting controller, use latest mode in hello, restore selected UI mode after connecting | `apps/web/src/screens/Tech.test.tsx`, `voice/voiceSession.test.ts` |
| Browser claimed a mode before the server applied it; rapid changes could leave the wrong mode selected | Separate requested and acknowledged mode, pause capture while switching, release PTT before a mode change, and preserve the latest deferred target | `voice/voiceSession.test.ts`, `tests/voice/test_reducer_connection.py` |
| A new mode request queued during renewal could be cleared by a later reconnect event | Apply renewal completion through the reducer before processing controls queued while the adapter was opening | `tests/voice/test_gateway.py` (blocked-open regression) |
| Short cancelled PTT gesture latched audio on | Pointer cancel, leave and blur release capture without tap behavior | `screens/Tech.test.tsx` |
| Stop or remote close during socket opening left startup pending | Settle opening once, distinguish explicit Stop from network failure, fence late socket callbacks | `voice/voiceSession.test.ts` |
| Returning A to B to A could accept an earlier A request | Give each resource-key lifetime its own response guard | `apps/web/src/hooks.races.test.tsx` |
| Ops waiting totals used coarse status even after approval/rejection or window expiry | Count exact current decisions and unexpired windows on the newest nonclosed draft | `tests/integrity/test_approval_sync.py` |
| Concurrent approval or correction could mix revision facts across one HTTP read | Use one REPEATABLE READ snapshot for GET dependencies; retain READ COMMITTED for mutations | `tests/integrity/test_read_snapshot.py` |
| "In progress" could be read as draft phase when it described the job | Label work-order status explicitly and explain unfinished approved drafts in Ops aggregate | `apps/web/src/components/ops/OpsFigures.test.tsx` |

The guard prevents a read-back tool from opening on resume before fresh actual speech. After
fresh speech, interpreting whether the technician asked to continue remains model behavior.
The prompt requires waiting for that request. Tests do not prove Gemini will always follow
the intended language or wording.

Final combined checks on the branch through `f8351fc`, 5 December 2026:

| Check | Result |
|---|---|
| Full Python suite with local Postgres 16 and throwaway test databases | 1,542 passed, 16 existing warnings, 104.32 seconds |
| Full web suite | 591 passed across 65 files |
| Ruff and mypy (`make lint`) | Pass, 138 Python source files checked by mypy |
| Web lint, formatting, type check and production build | Pass |

Reproduce from this worktree with its Python development environment activated:

```bash
FIELDSURE_TEST_PG_ADMIN_URL=postgresql+psycopg://fieldsure:fieldsure@localhost:5432/postgres python -m pytest -q --disable-warnings
make lint
make web-install
make web-lint web-test web-build
```

The Postgres URL above is the synthetic local Compose database, not staging. Tests use fake
Gemini and fake ERP. Deterministic tests check the server and browser contract; actual Gemini
wording, transcription and physical microphone behavior still require a live audio check.
At the time this audit was published, the rehearsal budget was 28 of 30 used. Subsequent acceptance activity is recorded in `eval/rehearsal/results/technician-flow-acceptance-staging-2026-12-05.md`.

Before declaring live acceptance, check English, Hinglish and Telugu-English on a real microphone: first
greeting; resume while drafting, awaiting approval, approved and after commit; "stop" during
listening and playback; Start after pause; both modes and a mode change; a language save; and
one approval observed on technician, manager and Ops screens. Check a live approval during
renewal as well as an approval that already existed before Start. A completed or cancelled
job must not invite repair edits. Do not claim this audit completed those live checks.

## 8. Main publication and staging deployment, 5 December 2026

The owner explicitly requested merge and deployment. Main fast-forwarded from `d319220` to
`70f1dd8` and was pushed to origin. Post-merge checks on the main checkout: 1,830 Python tests
passed with real Postgres (16 existing warnings), 591 web tests passed, and lint, formatting,
type check and production build passed. Main has more Python cases than the isolated branch
because instruction-file tests also scan old nested session worktrees.

Cloud Build `b0018e13-44ba-44da-baa6-819759c2bc1c` succeeded in about six minutes using
`make deploy-staging-fast` after those checks. The build source was a `git archive` of
`70f1dd8`, with deployment settings passed through the environment. This excluded old session
worktrees and local environment files from upload. Migrations ran; no seed reset was performed.

| Service | Ready revision | Traffic |
|---|---|---|
| Core | `fieldsure-core-staging-00018-77m` | 100 percent |
| Worker | `fieldsure-worker-staging-00017-djr` | 100 percent |
| Web | `fieldsure-web-staging-00012-hf9` | 100 percent |

Each service uses its matching image tagged with the full build id. Web URL:
<https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app>.

Deployed smoke checks passed:

- Core and proxied auth config return successfully, with Google Sign-In configured and demo
  login enabled for staging.
- The new web bundle includes the microphone-switching UI, and all three role screen routes
  return 200.
- Technician demo sign-in, profile and five assigned job reads work. Each existing draft's
  phase agrees with its job context. Unauthenticated job reads return 401; technician
  dashboard access returns 403.
- Manager sign-in, approvals and role-scoped dashboard reads work.
- Ops sign-in and dashboard reads work; state counts sum to the total, manager-only payload
  is absent and approval-list access returns 403.
- Each temporary smoke-test refresh session was logged out. No preference or business-state
  mutations, voice sockets or live Gemini calls were made by these checks.

The observed staging configuration was preserved: fake ERP, outbox poller off and the delivery
sweep paused. This deployment does not establish ERP delivery or the spoken live acceptance
checks in section 7. The rehearsal budget was 28 of 30 at publication; later use is recorded in
the linked acceptance result. Production was not promoted.
