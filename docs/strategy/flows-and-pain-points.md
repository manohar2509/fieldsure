# Flows and pain points

Grounded in `docs/architecture.md` (sections 4 to 11a, 18), `docs/spec-v4.2.md`, `docs/api.md` and the code on `origin/main` at `6367d4e`. Status words: **handled** (code and a test exist), **partial** (some of it), **not handled** (nothing found). "Not found" means I did not find it in the code; it is not a proof of absence.

## Part 1. End-to-end flows

Each flow lists the steps in order. After each step, "If it fails" names the branch. Error names are `ErrorCode` values from `contracts.py`.

### F1. Technician request (voice to draft)

1. Technician opens a job on `/tech`. The browser starts the microphone, opens `WS /v1/voice`, sends `hello` before any audio.
   If it fails: mic permission or device problem shows a named error (runbook, "Testing voice locally and on a phone"). Socket auth failure closes the socket.
2. Core opens a live session row (`live_sessions`, one active per user by a partial unique index) and starts Gemini Live through ADK. The first turn is built from Postgres (`resume_summary`), in the technician's saved language.
   If it fails: Live connect error ends the session with a reason; the browser can reconnect, which opens a new epoch and closes old windows.
3. Technician speaks. Gemini transcribes and calls `resolve_part` and `apply_draft_patch` (the tools in `contracts.py`). The `before_tool_callback` checks the gate table and the fences, injects actor, job, epoch and turn.
   If it fails: illegal phase returns `ILLEGAL_STATE` with `allowed_tools`; a stale call returns `STALE_VERSION`, `STALE_TURN` or `STALE_SESSION` and the model retries with the current version (measured: retried within 0.5 s).
4. The server prices every line from the database and computes the canonical hash. Rules R01 to R09 run (`validate_draft`).
   If it fails: `block` findings (`UNKNOWN_PART`, `QTY_OUT_OF_RANGE`, `INSUFFICIENT_STOCK`, `CLIENT_CAP_EXCEEDED`) stop the draft; the model asks a clarifying question. Quantity conflict with the technician's last utterance gives CLARIFY (fail open when no speech was captured).
5. Technician interrupts or corrects. The turn generation advances on the first `voice_activity` start (measured: `interrupted` about 0.17 s) and the browser flushes playback. A material patch is a new version.
   If it fails: a late tool result from before the interruption is discarded as `STALE_TURN`.

### F2. Approval

1. If any `warn` finding exists (R05, R06, R08) the model calls `request_approval`. Core writes an `approval.requested` audit row and emits the event. The draft moves to AWAITING_APPROVAL. The agent stays quiet while it waits (prompt rule); the idle timer is replaced by a 30 minute waiting limit.
   If it fails: no `warn` finding gives `ILLEGAL_STATE`; a blocked draft returns the blocking code. A repeat request is idempotent (`already_requested`).
2. The mapped manager sees the card on `/manager` (`GET /v1/approvals`, scoped by `technician_profiles.manager_id`, unmapped technicians fall back to any manager).
   If it fails: the SSE stream drops and the screen reloads from the API on `resync`. No manager acts within 30 minutes: voice pauses with `waiting_timeout`; approval stays pending, and the technician is told to check with the manager or office and resume. Ops can see the aged queue. There is no automatic reassignment, approval or rejection.
3. Manager approves or rejects through `POST /v1/drafts/{id}/approve` with version and hash. The server checks the draft is waiting, version is current, hash matches, the manager's `approval_limit_paise`, and that no rule blocks.
   If it fails: `STALE_VERSION`, `APPROVAL_MISMATCH`, `FORBIDDEN` for other roles, `ILLEGAL_STATE` if already decided. The same decision twice returns the same reply.
4. Core emits `approval.decided`. The gateway injects `[system] approval granted` when the model's turn is complete; the model calls `prepare_confirmation`.
   If it fails: the model does not pick up the event. Known issue in `HANDOVER.md`: the agent once said "manager ko bhej diya" while the draft stayed open. Not reproduced.

### F3. Confirm (read-back and "haan confirm")

1. `prepare_confirmation` creates an unarmed window bound to draft, version, hash, actor, epoch, turn and nonce. The server writes the read-back text in `en`, `hi-en` or `te-en`. Voice flushes playback and waits for the `opened` event before returning the text.
   If it fails: a 10 s setup timeout fails closed to the tap card. `APPROVAL_REQUIRED` if a rule needs a manager and none is valid.
2. The model speaks the read-back. The browser sends `playback_done` with the nonce. The gateway checks that the output transcript contains every critical field.
   If it fails: interrupted or mismatched read-back closes the window, one retry, then a tap-only window is created (`show_tap`).
3. The window arms for 30 s. One fresh finished utterance that matches an approved phrase with no negation is accepted. "Haan" or "ok" alone is refused.
   If it fails: expiry gives `CONFIRMATION_EXPIRED`; speech from before arming, from another session or for another version is rejected (T07, T13, T14, T15).
4. Fallback: tap on the card (`POST /v1/drafts/{id}/confirm` with version and hash) or push to talk.
   If it fails: `CONFIRMATION_REQUIRED` if no open window; `STALE_VERSION` if the draft moved.

### F4. Commit

1. `confirm_and_commit` opens one transaction and locks in this order: live session (shared), work order, draft, policy, inventory sorted by (warehouse, part), confirmation.
   If it fails: deadlock or serialisation failure is retried a bounded number of times with full revalidation.
2. Rechecks version, reprices from the database, recomputes the hash, enforces cumulative caps, verifies the approval row for exactly this version and hash, consumes the window once.
   If it fails: any refusal rolls everything back. `commit.rejected` is published from a second small transaction. The window stays open unless the code is `CONFIRMATION_EXPIRED`.
3. Writes reservations (`reserved += qty`), `operations`, `operation_lines`, receipt, `audit_log` row, outbox row, draft `committed`, work order `authorised`.
   If it fails: `STOCK_CONFLICT` when the last unit went to someone else (T09). A retry with the same operation id and hash returns the same receipt (`replayed: true`); a different hash is `OPERATION_CONFLICT`.
4. After COMMIT the events go out and the agent speaks the receipt.
   If it fails: the browser lost the reply. `get_operation_status` and the tap route both return the same receipt.

### F5. ERP sync

1. The worker takes the outbox row (Cloud Tasks push with OIDC, or the poller). Only the earliest unsynced row per work order is eligible.
   If it fails: a row behind an unsynced predecessor returns `blocked` and retries after 5 s.
2. For each line it looks up by `fieldsure_event_id` first, then reserves; creates the quotation for billable lines; upserts the maintenance visit.
   If it fails: `ErpUnavailable` or timeout is retried with backoff `min(300, 2^attempts)` s, status stays PENDING. `ErpRejected` marks the row FAILED, emits `erp.sync failed`, and **blocks later rows for that work order** (only SYNCED proves the predecessor).
3. Status SYNCED with the ERP references; `erp.sync synced` goes to the screens.
   If it fails: a timeout where ERPNext did save is safe, because the next try finds the record by event id.
   Open: live ERPNext acceptance has not been run (`HANDOVER.md`). Everything above is proven against the fake adapter and the adapter unit tests.

### F6. Cancel (voice)

1. "Gas cancel karo": the model calls `propose_cancellation` for lines of a committed operation. The server checks reservation lines and remaining quantities, and the spoken-quantity check.
   If it fails: a line not on the receipt or more than remains is refused; a duplicate cancel returns the same receipt and over-release is rejected (T21).
2. Read-back, "haan confirm", commit as F3 and F4. The ledger releases the reservation, revises the estimate, writes a `cancel` outbox row, and creates a manager FYI (`cancellation.fyi`, no action needed).
   If it fails: same branches as F3 and F4.
3. The worker releases or reduces the ERP reservation and amends the quotation.
   If it fails: as F5. The cancel row waits behind the authorise row, so order is kept.
   Open: live ERPNext acceptance of cancel (marker field `fieldsure_last_event_id`) not run.

### F7. Resume after disconnect

1. The socket drops (network, tab, sleep, Cloud Run instance restart). The session reducer or the browser closes the session; open confirmation windows close with a reason.
   If it fails: the browser cannot reconnect. Draft, approvals and receipt are in Postgres, so another device can continue.
2. The browser reconnects with a new `hello`. Core opens a new `live_sessions` row (the old one is closed, epoch advances).
   If it fails: another device holds the active session; the partial unique index allows only one, and the older session is fenced (`STALE_SESSION`).
3. The first turn is `resume_summary`: job status, draft summary, language examples, last 8 saved turns. It never lets the model edit a completed or cancelled job and never repeats the draft or says "confirmed".
   If it fails: saving turns is fail open, so the summary may miss recent turns. State still comes from the job and draft rows.
4. Technician sees the open draft and, if a read-back card exists, the tap path.
   If it fails: the card shows the stored window text. A window cannot be reused across sessions; a new one must be prepared.
   Long sessions: the Live connection lasts about 10 minutes. ADK reconnects itself at `go_away` (measured 54 ms). Our timer renews at 8 min at a safe moment; the window that opens after 8 min 30 s can lose read-back audio and then fails closed to retry or tap.

### F8. Dispatch pool claim

1. Ops post a work order (`POST /v1/admin/work-orders`, `idempotency_key`), with or without an assignee. No assignee means the open pool.
   If it fails: a repeated key returns the same work order.
2. Technicians see "Available to claim" (`GET /v1/jobs/available`), read only.
   If it fails: SSE drop falls back to a reload.
3. `POST /v1/jobs/{wo}/claim` runs one conditional update on `assigned_to IS NULL`.
   If it fails: `ALREADY_CLAIMED` (409) for the loser; `ILLEGAL_STATE` if the job is not open; the same technician claiming twice gets the job back.
4. Reassign by Ops needs `expected_version`; an active draft needs `supersede_draft=true`.
   If it fails: `STALE_VERSION`; refused for completed, cancelled or authorised jobs.

### F9. Invite and onboarding

1. Ops creates an account (`POST /v1/admin/users`) with role profile. Status `invited`. The invitation mail is sent through SMTP.
   If it fails: the account persists and the outcome is `failed`, `unknown` or `disabled`. Ops can resend (60 s cooldown per user, 429 with `Retry-After`).
2. The person opens the web URL and uses Google Sign-In. Core verifies the ID token server side (audience, `email_verified`), matches the lower-cased email, binds `google_sub`, sets `active`.
   If it fails: unknown or disabled email gets 403. The email on the Google account differs from the invite: Ops edits the email while the status is still `invited`; after activation they disable and re-invite.
3. Core issues a 15 minute access token (memory only) and a refresh cookie (`HttpOnly`, `SameSite=Lax`, hashed in `refresh_sessions`).
   If it fails: refresh use is serialised; a revoked or disabled user loses all sessions.
4. Technician first run: pick a language, check the microphone, see jobs. A language change closes the active live session and windows atomically.
   If it fails: a failed language save is reported and does not start a session in the wrong language.

## Part 2. Pain points in a real enterprise

Owner areas: Core, Voice, Worker, Web. The "cheap fix" column is the smallest change I would make, not a design.

| Scenario | Today | Evidence | Cheap fix | Owner |
|---|---|---|---|---|
| Noisy plant room | **Partial.** Browser echo cancellation, noise suppression and auto gain on; push to talk and tap confirm exist; critical-field read-back catches plausible mishearings. **No noise measurement exists.** | `HANDOVER.md`, runbook mic section ("effect with a real compressor nearby is untested") | Run the existing eval harness with 20 recorded plant-room clips mixed at +10 and 0 dB; record N and result. Do not make a noise claim before this. | Web (eval) with Voice |
| Bad network | **Partial.** Reconnect opens a new session from Postgres. Tap confirm and commit replay are safe. There is no offline queue; nothing works without a connection. | F7, `get_operation_status` | Show a plain "connection lost, your draft is safe" state. Say in the pitch that offline is roadmap. | Web |
| Mid-conversation disconnect | **Handled.** New epoch, windows closed, state rebuilt from Postgres, last 8 turns restored. | CR22, `socket.py` `resume_summary`, tests in `tests/voice` | Rehearse it live: drop the network at the read-back. | Voice |
| Two managers | **Handled for the race.** Second decision on the same version gets `ILLEGAL_STATE`; the same decision twice is idempotent. **Not found:** escalation when the manager is away or the amount is above their limit, and delegation. | `architecture.md` 18.2, CR21 | Show an "unassigned approvals" count on Ops and let Ops reassign a technician's manager. | Core, Web |
| Stock race and stale stock | **Handled conservatively in code on main.** Inventory rows remain locked in sorted order; the loser gets `STOCK_CONFLICT`. Core refreshes the Worker mirror before job context and validation, and rules cap availability at the lower of fresh ERP and local stock. A stale or incomplete mirror is never used; if ERP is down and no complete fresh mirror exists, the request returns `STOCK_UNAVAILABLE`. Staging deployment and live verification remain open. | `architecture.md` 7, 18.3; CR8; `HANDOVER.md` | Deploy main and verify live stock with the existing staging rehearsal. | Worker, Core |
| Duplicate cancel | **Handled.** Same receipt, over-release rejected (T21). | `M3-CONTRACT.md` | None. Show it with the duplicate button. | Core |
| ERP down or slow | **Partial.** Receipt stands, retries with backoff, lookup before create, ordered per work order. **Gaps:** a `FAILED` row blocks every later row of that work order and I found no replay route; `/tasks/reconcile` only re-sends pending outbox rows, it does not compare ERP state with ours (the design's drift reconciler is not built); no alert. | `dispatcher.py`, `routes/tasks.py` | A "retry FAILED" Ops action that sets the row back to PENDING; an alert on outbox backlog over 20 (in the design, not built). | Worker |
| Gemini quota or latency | **Partial.** Idle timeout, 30 minute approval wait, `go_away` timer, fail-open session store. **Not handled:** no daily cost cap is enforced (token sums stay in memory), no reaction to 429 or quota errors beyond ending the session, no second model in use (fallback model named in the docs, not built). Measured latency: end of speech to first audio 1.7 to 2.2 s with a tool call (laptop). Cloud Run latency is unmeasured. | runbook "Voice spike", `usage_meter` has no writer | Write `usage_meter` and refuse new sessions above a per-day limit from an environment variable; show a clear "voice is busy, use tap" state. | Voice, Core |
| Language mixing | **Partial.** Prompt mirrors the saved profile language (Hindi, Telugu, English); number words and digits normalised; spoken-quantity check. Telugu was once misrecognised in a command test; the Telugu read-back wording has no native review; the quantity check fails open when no speech was captured. | `language-support.md`, `HANDOVER.md` | Get the native review list done (`docs/ux/native-review-list.md`); keep Tamil out of the claim. | Voice |
| Wrong part heard | **Partial.** Alias resolution, ambiguity questions (two "pressure sensor" parts), fixed lists of parts per asset, server-written read-back of the resolved name. **Not built:** embedding suggestions for unknown names (table only). A consistently wrong but plausible part is caught only if the technician listens to the read-back. | `rules/parts.py`, `part_embeddings` has no code | Show the part name and photo or code on the read-back card; ask for tap confirmation when the part was resolved by fuzzy match. | Voice, Web |
| SSO and multi-tenant | **Partial.** Google Sign-In only, Ops-invited accounts, one `org_id` on users. **Decided single tenant:** CR6 dropped T23 and says multi-tenant needs a tenant column on every table and is not planned. | CR6, CR17 | For the pitch say "one org per deployment, which is also a data residency boundary". A tenant column is roadmap. | Core |
| Audit | **Partial.** `audit_log` rows for approvals and commits; every operation is immutable. No export route, no hash chain, no record of reads. | `repo/audit.py` | A read-only Ops download of `audit_log` as CSV for a date range. | Core, Web |
| Data retention | **Not handled.** `work_order_turns` has no expiry; `audit_log` has none; no delete path for a person's data. | migration 0007 | See `data-and-analytics.md` CR draft B (null raw text after N days). Needs an owner decision on N. | Core, Worker |
| Event stream under load | **Partial.** Every event is checked per subscriber with a new database connection in a thread (`events.py` `visible`). Pool is 5 plus 5 overflow per instance. See the scale plan. | `events.py`, `engine.py` | Cache role and assignment per user for a few seconds. | Core |
| Rate limits and abuse | **Not found.** No rate limit on `/v1/auth/*` or the voice socket beyond one active session per user. Design lists "rate limit on voice sessions". | `design.md` 8 | One limit per IP on auth routes at the web nginx. | Web, Worker |

## Part 3. Gaps ranked

1. FAILED outbox row has no recovery path. A single rejected ERP write stalls a job's later syncs. (Worker, small.)
2. No cost cap or usage record. Spend is the thing that breaks a $100 budget. (Voice and Core, small.)
3. Live ERPNext never exercised. (Worker, owner time.)
4. No noise or Cloud Run latency numbers. (Evidence, medium.)
5. Event stream per-event database check. (Core, small.)
6. Retention and audit export. (Core, small to medium.)
