# Change requests for frozen interfaces

Core hit these while building M1. Each needs the owner's approval, because `schema.sql`,
`contracts.py`, `events.py` and `docs/api.md` are frozen.

| # | Request | Status |
|---|---|---|
| 1 | Live session and fence storage | Approved 3 Dec 2026, applied in migration 0002 |
| 2 | Parts per asset and multi-part aliases | Approved 3 Dec 2026, applied in migration 0002 |
| 3 | Error codes in ErrorCode | Approved 3 Dec 2026, applied in contracts.py |
| 4 | Rule numbering | Approved 3 Dec 2026, applied (comments in contracts.py, docs) |
| 5 | Money and versions in the canonical hash | Approved 3 Dec 2026, applied in contracts.py |
| 6 | Tenant scoping | Decided 3 Dec 2026: single tenant, T23 dropped |
| 7 | Phase is derived | Docs only, done |
| 8 | Worker route for the stock refresh | Approved 3 Dec 2026; implemented in this change set |
| 28 | Stock refresh trust path, unavailable error and manager-timeout reason on the voice socket | Approved by owner 5 Dec 2026; implemented in this change set |
| 9 | Voice socket messages | Approved 3 Dec 2026 (Web wrote the shapes, Voice builds the socket to match) |
| 10 | Part name and unit on draft lines | Approved 3 Dec 2026, applied in Core M2 |
| 11 | REST additions for approval, confirmation and receipts (`docs/api.md`) | Approved 3 Dec 2026, applied in Core M2 |
| 12 | `FORBIDDEN` error code (`contracts.py`) | Approved 3 Dec 2026, applied in Core M2 |
| 13 | Unique index on outbox (work order, seq) | Approved 3 Dec 2026, applied in Core M2 |
| 14 | Bind playback completion and failure to the read-back window | Implemented safety correction, 3 Dec 2026; architecture section 18.10 |
| 15 | Cancellation references/hash, proposal fields, compensation receipt and manager FYI event | Approved explicitly by owner 3 Dec 2026; implemented in `6b8e666`; live ERP acceptance open; see M3-CONTRACT.md |
| 16 | Quantity-aware ERP reservation release and draft quotation amendment | Approved explicitly by owner 3 Dec 2026; implemented in `6b8e666`; live ERP acceptance open; see M3-CONTRACT.md |
| 17 | Enterprise auth, refresh sessions, role profiles and user management (`schema.sql`, `docs/api.md`) | Approved by owner 4 Dec 2026; applied in migration `0005` |
| 21 | Work order dispatch pool, self-claim, manager-to-technician mapping and approval limits (`schema.sql`, `docs/api.md`, `events.py`) | Approved by owner 4 Dec 2026; applied in migration `0006` |
| 22 | Work-order conversation continuity (`work_order_turns` and `GET /v1/jobs/{work_order_id}/turns`) | Approved by owner 4 Dec 2026; implementation in progress (`0007`) |
| 33 | Ops view and retry of failed ERP deliveries (`docs/api.md`, no schema change) | Approved by owner 6 Dec 2026, in build |
| 34 | Way out of a permanently refused authorisation (`docs/api.md`, maybe `schema.sql`) | Option B chosen by owner 6 Dec 2026, built (no frozen file); option A not built |
| 35 | Depot pick-up: Material Transfer depot to van (`docs/api.md`, `base.py`, `contracts.py`; no schema change) | Approved by owner 6 Dec 2026 ("Yes, start S1c"), built on `claude/s1c-depot-pickup-eb14fb` |
| 36 | Job detail fields on a work order (`docs/api.md`, migration 0011, no change to `schema.sql`) | Approved by owner 6 Dec 2026 ("Yes, start S2"), built on branch `claude/s2-job-detail-532ef4` |

`schema.sql` is untouched and stays the v1 baseline. Approved changes are Alembic revisions on
top of it. Run `make migrate` after the database exists.

## 1. Live session and fence storage (schema.sql) - applied

**What:** a table for live sessions (session id, technician id, epoch, started and closed times),
and new columns on `confirmations` for the actor, session id, session epoch, turn generation and
a unique nonce.

**Why:** `docs/architecture.md` section 7 says the session epoch, turn generation and the
confirmation window must be checked at commit, under the same locks as the data. The frozen
schema has nowhere to keep them, so the fences run through an interface with an in-memory
provider (`domain/state/fences.py`). That is fine on one instance. With more than one Cloud Run
instance a reconnect can land elsewhere, and "one live session per technician" cannot be enforced.

**Needed by:** M2 (confirmation and commit).

**Applied as:** `live_sessions` (one active session per user by a partial unique index, an epoch
per user, a turn generation per session), and `confirmations.actor_id, session_id,
session_epoch, turn, nonce` (nonce unique). One addition beyond the request: a partial unique
index so a draft has at most one open confirmation window, which is spec section 6. The fence
checks take a shared lock on the session row, so a barge-in or reconnect waits for a call that
is already past its check. Lock order is now live session, work order, draft, confirmation.
`db/repo/sessions.py` has `open_session`, `advance_turn`, `close_session` and `PgFences`.

## 2. Parts registered per asset and ambiguous aliases (schema.sql) - applied

**What:** an `equipment_parts (serial_no, part_id)` table, and `part_aliases` keyed by
(alias, part_id) instead of alias alone.

**Why:** spec rule R02 and the VRF-05 clarification scenario need one spoken name to map to two
parts (pressure sensor to PT-S and PT-D), limited to the parts registered for the asset. With
`alias` as the primary key, one alias can only point to one part, and there is no per-asset list.
`resolve_part` now treats only exact matches as resolved and asks about anything looser, but it
cannot reproduce the spec scenario.

**Needed by:** M1 demo of the clarification, and M2 rule R02.

**Applied as:** `equipment_parts (serial_no, part_id)` and `part_aliases` keyed by
(alias, part_id). `resolve_part` takes the job's `serial_no` (injected by the server, never by the
model) and only counts parts fitted to that equipment. "Pressure sensor" is one part on VRF-02
and a question between PT-S and PT-D on VRF-05. `apply_draft_patch` rejects a part that is not
fitted to the job's equipment with UNKNOWN_PART.

## 3. Error codes for rejections that are not in ErrorCode (contracts.py) - applied

**What:** add `ILLEGAL_STATE`, `DUPLICATE_LINE`, `UNKNOWN_LINE` and `UNKNOWN_WAREHOUSE` to
`ErrorCode`, and let `ToolError` carry an optional list of allowed tools.

**Why:** the gate must tell the model "this tool is not allowed in this phase" and the patch
logic needs a few more rejections. Today these live in `domain/results.py` as `DomainRejection`,
which is additive and does not touch the frozen file. Folding them into `ToolError` would give
the voice layer one error type to handle.

**Needed by:** M1 voice wiring (nice to have).

## 4. Rule numbering (contracts.py) - applied

**What:** check `RuleId` against the full spec. `contracts.py` labels R05 as repeat repair, R06 as
stock, R07 as stock sources. Spec section 8 lists R05 as coverage missing or conflicting, R06 as
repeat repair, R07 as available stock.

**Why:** the handover already warns that the numbers must be checked against the spec. Tests and
the trace screen will print these ids, so they should match one source.

**Needed by:** M2 (rules).

## 7. Draft phase is derived, not stored (docs only)

`drafts.status` has six coarse values. The finer phase used by the gate (approved, reading back,
waiting for confirmation) is computed from the draft, its approvals and its confirmations in
`domain/state/phase.py`. No schema change is needed. `docs/architecture.md` section 5 listed a VALIDATED
phase; validation is a recompute with no stored state, so the gate table uses DRAFTING for it.

## 3 applied

Eight codes were added to `ErrorCode`: ILLEGAL_STATE, DUPLICATE_LINE, UNKNOWN_LINE,
UNKNOWN_WAREHOUSE (built in M1), and CLARIFY, STOCK_CONFLICT, OPERATION_CONFLICT, OVER_RELEASE
(from the spec, used in M2 and M3). `ToolError` gained optional `phase` and `allowed_tools`.
`DomainRejection` is gone: every rejection is a `ToolError`. `docs/api.md` has the new fields.

## 4 applied

`RuleId` values did not change, only their comments. R05 is coverage missing or conflicting,
R06 repeat repair inside the review window, R07 stock availability and source options, as in
spec section 8. `docs/design.md` and `docs/HANDOVER.md` now say the same. The review window is a
constant (90 days) until the schema has a column for it.

## 5. Money and versions in the canonical hash (contracts.py) - applied

**What:** `DraftLine` gets server-filled `coverage`, `rate_paise` and `amount_paise` next to
`billable`. `DraftBody` gets `contract_id` and `rules_version`. `canonical_hash` covers all of
them.

**Why:** spec section 9.1 says the hash covers each line's rate and amount and the contract,
rate and rule versions. The M0 hash covered only part, quantity, source and the billable flag.
A rate change after the manager approved would have left the hash unchanged, so the approval
would silently cover a different amount (T19 could not pass). The frozen model also let the
model send `billable`, which is the model deciding who pays.

**Applied as:** `apply_draft_patch` calls `price_lines`, which overwrites coverage, billable,
rate and amount from `contract_coverage`, `parts` and the contract's dates. Amounts are
`qty * rate` in integer paise for billable lines and 0 for covered ones. Hashes stored before
this change (only the seeded history draft) are not comparable with new ones.

## 6. Tenant scoping - decided

The spec says every entity is tenant-scoped and T23 tests a cross-tenant mutation. The frozen
schema has no tenant column. **Decision (owner, 3 Dec 2026): one tenant (CoolServ Hyderabad) for
the demo. T23 is dropped.** The per-user and per-role checks stay: a technician sees and changes
only assigned jobs, only a manager approves, and the tests for those remain. Multi-tenant
support would need a tenant column on every table and is not planned.

## 8. Worker route for the stock refresh (docs/api.md) - approved

**What:** add `POST /tasks/stock-refresh` to the fieldsure-worker section of `docs/api.md`. Body:
`{"work_order_id": "WO-4412"}`. Reply: `{"from_mirror": false, "stock": [{"warehouse_id", "part_id",
"actual_qty", "reserved_qty"}]}`. 404 for an unknown work order, 503 when the ERP is unreachable
and the stock mirror is older than 60 seconds. Same Cloud Tasks OIDC check as the other task routes.

**Why:** the stock mirror and its refresh are built (`services/worker/stock/mirror.py`,
`stock_for_job`), but nothing can call them. The only worker routes in the frozen doc are
`/tasks/sync`, `/tasks/report` and `/tasks/reconcile`, and none of them is a stock read. The route
is a few lines once approved; it is not built so that the doc and the code stay equal.

**Decision and implementation:** the worker also accepts OIDC tokens from the configured Core
service account. Core calls the refresh before its job-context and draft-validation reads. The
response updates the shared `stock_mirror`, and rules use the lower of fresh ERP availability and
local available inventory. If the ERP is down, a complete mirror under 60 seconds old can answer;
otherwise Core returns `STOCK_UNAVAILABLE` and does not validate from stale stock.

**Needed by:** M1 demo ("a draft with live ERP stock").

## 9. Voice socket messages (docs/api.md): approved

**What:** `docs/api.md` names four control messages for `WS /v1/voice` but not their shape, and the
Voice branch (`claude/voice-m1-05f79b`) has no browser message types yet (its `messages.py` holds the
reducer's internal events). Web built against the shapes below, in `apps/web/src/voice/protocol.ts`,
and the fake server in `apps/web/dev/` speaks them. Voice should confirm or change them.

Audio is binary: PCM, signed 16 bit, little endian, mono, 16 kHz from the browser (20 ms frames) and
24 kHz from the server. Everything else is JSON text with a `type`.

| From | Message | Meaning |
|---|---|---|
| browser | `hello {token, work_order_id, mode}` | first message; the browser cannot set an Authorization header on a WebSocket, and the token must not be in the URL |
| browser | `ptt_start`, `ptt_stop`, `interrupt` | as in api.md; `interrupt` means the client already flushed playback |
| browser | `playback_done` | queued audio finished playing (0.25 s of silence after audio) |
| browser | `tap_confirm {draft_id, version, hash}` | bound to version and hash like the REST confirm |
| browser | `set_mode {mode}` | `listening` or `ptt` |
| server | `mode {mode}` | the mode now in force |
| server | `flush` | drop queued audio now (the reducer's `FlushPlayback`) |
| server | `show_tap {reason}` | show the tap button (the reducer's `ShowTapConfirm`) |
| server | `transcript {role, text, finished}` | caption lines for the screen |
| server | `error {code, message}` | `code` is an `ErrorCode` |

**Why:** the web and the gateway have to agree on one wire format, and it should be written once.

## 10. Part name and unit on draft lines: approved

**What:** `DraftView.lines` carry `part_id` and `qty` only. Quantities are integer base units, so
R410A shows as `3000` with no unit, and screens can only show ids such as `RF-410A`. Add `name` and
`unit` (`g` or `pc`) to the view of each line (a view model field, not part of the hash). The same
applies to the `stock` lines of `JobContext`.

**Why:** a technician needs to see "R410A refrigerant gas, 3000 g", not "RF-410A 3000". Until then the
web shows the id and the raw number.

## 11. REST additions for approval, confirmation and receipts (docs/api.md) - approved

**What:** in the fieldsure-core table, add `GET /v1/approvals` (manager, ops) and widen the
purpose column of three rows. Replace the Errors paragraph's second sentence with the status
table below. Request and reply shapes are in `docs/architecture.md` section 18.2; they are
written there once so the code, the tests and this change request cannot differ.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/v1/approvals` | manager, ops | Pending approvals, oldest first |
| POST | `/v1/drafts/{id}/approve` | manager | Body: `version`, `hash`, `decision` (`approved` or `rejected`), optional `note`. Reply: `ok`, `draft_id`, `version`, `canonical_hash`, `decision`, `phase`, `allowed_tools` |
| POST | `/v1/drafts/{id}/confirm` | technician | Tap confirm. Body: `version`, `hash`. Reply: `ok`, `replayed`, `outcome`, `receipt` |
| GET | `/v1/receipts/{operation_id}` | any | Reply: `ok`, `work_order_id`, `draft_id`, `outcome`, `committed_at`, `receipt`, `erp` (`status`, `event_id`, `erp_ref`, `attempts`, `last_error`, `synced_at`) |

Status per code: 403 `FORBIDDEN`; 404 `NOT_ASSIGNED`; 409 for `STALE_VERSION`, `APPROVAL_MISMATCH`,
`ILLEGAL_STATE`, `APPROVAL_REQUIRED`, `CONFIRMATION_REQUIRED`, `CONFIRMATION_EXPIRED`,
`OPERATION_CONFLICT`, `STOCK_CONFLICT`, `INSUFFICIENT_STOCK`, `TECH_CAP_EXCEEDED`,
`CLIENT_CAP_EXCEEDED`; 422 for a body that fails validation.

**Why:** the spec (T02, T04, T07, T08) needs these calls and the web manager screen, the tap
button and the receipt view are built against them.

**Needed by:** M2, before the Web and Voice sessions start.

## 12. FORBIDDEN error code (contracts.py) - approved

**What:** add `FORBIDDEN = "FORBIDDEN"` to `ErrorCode`.

**Why:** spec T02 needs a technician who calls the approval route to get 403. Every other
rejection has a code, and `NOT_ASSIGNED` means "no such thing for you", which is a 404 and must
stay indistinguishable from a missing id. A role refusal is a different answer and needs its own
code so the screens can tell them apart. `apps/web/src/core/vocab.ts` mirrors the enum and a test
compares the two, so Web adds the same value.

**Needed by:** M2.

## 13. Unique index on outbox (work order, seq) (schema.sql) - approved

**What:** an Alembic revision (0003) with `CREATE UNIQUE INDEX outbox_seq ON outbox (work_order_id, seq)`.
No column changes.

**Why:** `seq` orders the ERP writes of one work order. The commit assigns it while it holds the
work order lock, so two commits cannot take the same number. The index makes the database refuse
a duplicate if that code is ever wrong, which the Worker's "send n + 1 only after n" rule depends on.

**Needed by:** M2 (outbox rows are written by the commit).


## Core M2 application, 3 Dec 2026

Owner approved requests 11, 12 and 13 in the implementation handoff. Core implements
the manager/pending/tap/receipt routes, FORBIDDEN and migration 0003 outbox_seq.
Request 10 view fields are applied. Localized server read-back and the view-only
confirmation card fields are documented in architecture.md sections 18.4 and 18.9.
No frozen schema baseline or ERP adapter method was changed.

## 14. Bind playback completion to the read-back window - implemented safety correction

Safety audit found that an unbound `playback_done` could acknowledge a replaced read-back, and silently dropping buffered audio could hide critical fields while the full transcript still passed. This correction implements the existing verified-playback safety requirement under the owner's instruction to proceed with the best implementation. The user was notified of the protocol change during implementation.

The server sends `playback {id}` with the confirmation nonce after flushing old playback. The browser echoes `playback_done {id}` or `playback_failed {id, reason: "overflow"}`. `id` is a string for a read-back and `null` for generic speech. A missing id is invalid. Null or an old id never arms an active window. The browser tags worklet events by generation, latches overflow, flushes and ignores tail audio until a new marker. The server closes a failed window without inventing user speech.

The voice tool waits until the current window's marker has been sent before returning read-back text to the model. After repeated failures, the server creates a fresh validated unarmed window for the read-back card. That local recovery window is tap-only, so trailing audio and transcripts cannot arm it. No database schema, approval binding or commit interface changes.

## 15 and 16. M3 cancellation interfaces, proposed 3 December 2026

The owner authorized merging M2 into main and starting M3. Main is now at
`dcd8912`; that instruction does not silently approve a new frozen interface shape.
[M3-CONTRACT.md](M3-CONTRACT.md) specifies the concrete additions for review.

Request 15 changes frozen `contracts.py`, `events.py` and `docs/api.md` to bind
cancellation to exact original reservation references and revisions, expose
released/revised values, and notify managers without requesting approval for a
reduction. Preserve old authorisation hashes and receipt parsing.

Request 16 adds `release_quantity` and `amend_quotation` to frozen `erp/base.py`.
Absolute expected/target state, original document identity and atomic event markers
make partial compensation/retries safe. Legacy release remains unchanged. See the
contract for full signatures, native ERPNext strategy and explicit live limits.

The owner explicitly approved requests 15 and 16 after reviewing this proposal on
3 December 2026. Frozen implementation may now proceed within these shapes. Native
ERP marker provisioning and cloud deployment remain separate actions; neither is
performed or authorized by this contract approval.

## 17. Enterprise auth, refresh sessions, role profiles and user management (schema.sql, docs/api.md) - approved

**What:** additive migration (`0005_enterprise_auth.py`) and new auth/profile/admin routes in `docs/api.md`:
- `organizations` (`id`, `name`, `slug`, `allowed_domains`, `status`, `created_at`), seeded with `ORG-DEFAULT` (`CoolServ`).
- `users` extended with `org_id`, `email` (unique `lower(email)`), `phone`, `status` (`invited | active | disabled`), `invited_by`, `created_at`, `last_login_at`.
- `auth_identities` (`id`, `user_id`, `provider` `google|demo`, `provider_sub`, `email_verified`, `created_at`; unique `(provider, provider_sub)`).
- `refresh_sessions` (`id`, `user_id`, `token_hash` SHA-256, `expires_at`, `revoked_at`, `created_at`).
- `technician_profiles` (`user_id` PK, `van_warehouse_id`, `depot_warehouse_id`, `preferred_language`, `default_tech_cap_paise`, `employee_code`, `territory`).
- `manager_profiles` (`user_id` PK, `approval_limit_paise`, `region`, `notify_email`).
- Routes: `POST /v1/auth/google`, `POST /v1/auth/demo` (flagged `DEMO_LOGIN_ENABLED`), `POST /v1/auth/refresh`, `POST /v1/auth/logout`, `GET /v1/auth/me`, `PATCH /v1/me/preferences`, `GET/POST /v1/admin/users`, `PATCH /v1/admin/users/{id}`, `POST /v1/admin/work-orders/{id}/assign`.

**Why:** FieldSure needs enterprise-grade onboarding (Ops-invited users verified via Google Sign-In, `BOOTSTRAP_OPS_EMAILS` for initial Ops bootstrap), strict 3-way Segregation of Duties (`technician` / `manager` / `ops` isolated), persistent browser sessions without storing long-lived JWTs in `localStorage`, and role-specific operational profiles (`van_warehouse_id`, `preferred_language`, `approval_limit_paise`).

**Approved by owner:** 4 December 2026 (`schema.sql` stays the v1 baseline; changes apply via Alembic migration `0005`).

## 18. Voice hint event and technician language in the first turn - proposed, not approved

**What:** (a) a new server-to-model event from the reducer, sent when the technician says only "haan" or "ok" while a confirmation window is armed or not, so the agent can give the near-confirm hint only when it is true (`events.py`, and `docs/api.md` if it reaches the browser). (b) The technician's preferred language in the first-turn context (`get_job_context` or the `resume_summary`), so the first greeting is not Hinglish for everyone.

**Why:** the live run in the runbook section "Voice UX release 1" showed the model giving the hint when no read-back had been played, because it cannot tell whether a window is armed. Both items touch frozen files, so nothing is built until the owner approves.

**Status:** proposed on 4 December 2026 by the UX Release 1 Voice work. No code written.



## 18b. Preferred language session context, implementation authorization

On 4 Dec 2026 the owner instructed implementation of the reviewed technician
consistency plan end to end. The language part of CR18 is included: read the
saved language server-side for every Live session and remove the hardcoded
Hinglish greeting. This uses the internal resume summary, not a public
JobContext/frozen contract change. The separate near-confirm event of CR18
remains outside this change; remove unsupported prompt claims instead.

## 19. Invitation outcome and resend API, written before frozen API edits

Authorized scope: the owner's 4 Dec instruction to implement the reviewed plan,
including section 10 invitation reliability. No cloud deployment or test email
is included in that authorization.

**What:** document the additive `invite_email_status` on `POST /v1/admin/users`
and add Ops-only `POST /v1/admin/users/{user_id}/resend-invite` (no body).
The status is `disabled`, `accepted`, `failed` or `unknown`; accepted means SMTP
acceptance, never inbox delivery. Preserve the `invite_email_sent` boolean for
compatibility, true only for accepted. Resend replies with `user_id`,
`invite_email_sent`, `invite_email_status`. It reuses an invited account, rejects
unknown users (404), non-invited users (409), and wrong roles (403). A serialized
60-second per-user cooldown applies to attempts and returns 429 with Retry-After.
Durable audit records coordinate attempts; no schema baseline change is planned.

**Why:** SMTP is not configured on staging; the UI currently discards failure and
has no retry. The plan calls for truthful states and retry without reprovisioning.
Changes to frozen `docs/api.md` will be limited to this route and reply contract.

## 20. Deterministic voice pause/end, written before frozen API edits

Authorized scope: the same owner instruction to implement the reviewed hands-free
plan. Add server WebSocket control `session_control` with `action: pause | end`.
Only a complete, current-turn exact command in a supported language may trigger
it. Close confirmation windows, flush playback and close the server session; the
browser stops capture and playback and disables reconnect. Resume requires an
explicit start and a new session. Neither action edits or cancels a repair.

**Why:** generic “stop” is ambiguous between speech, listening and business
cancellation. A prompt-only acknowledgement cannot stop the microphone. Use the
existing reducer/CloseSession path. No new model tool, commit route, domain event
or schema change. Frozen `docs/api.md` documents the additive server message;
Web protocol and fake server change together.


### CR18b/19/20 implementation checkpoint, 4 Dec 2026

Implemented on `codex/technician-consistency` under the owner's instruction to
build the reviewed plan. See `docs/ux/technician-consistency-implementation.md`
for verification and limits. CR18's optional near-confirm hint event remains
unimplemented; no such frozen event was added. Cloud provisioning/deployment,
actual invitation delivery and native-language review remain separate gates.


### CR18b/19/20 main publication, 4 Dec 2026

The owner explicitly requested that the completed implementation and all docs be
in main. The feature history through `c3ea5cf` is integrated into main with the
current handover and implementation checkpoint. This supersedes the branch-only
location above; scope and rollout gates are unchanged. CR18's optional hint event
remains proposed. No additional frozen-interface change was needed to publish.

## 21. Work order dispatch pool, self-claim, manager-to-technician mapping and approval limits (schema.sql, docs/api.md, events.py) - approved

**What:** additive migration (`0006_dispatch_and_hierarchy.py`), `Event.WORK_ORDER_ASSIGNED` in `events.py`, and dispatch/claim routes in `docs/api.md`:
- `work_orders.assigned_to` made nullable (`NULL` = open dispatch pool); added `idempotency_key text` (partial unique index), `priority text NOT NULL DEFAULT 'normal'`, `notes text`, `created_by text REFERENCES users(id)`, `created_at timestamptz NOT NULL DEFAULT now()`.
- `technician_profiles` extended with `manager_id text REFERENCES users(id)` for reporting hierarchy.
- `GET /v1/approvals` and `POST /v1/drafts/{id}/approve` scoped to `Role.MANAGER` only, matching `technician_profiles.manager_id` (with `NULL` fallback) and enforcing `manager_profiles.approval_limit_paise`.
- Routes: `GET /v1/jobs/available`, `POST /v1/jobs/{work_order_id}/claim`, `GET /v1/admin/work-orders`, `POST /v1/admin/work-orders`, `POST /v1/admin/work-orders/{work_order_id}/assign` (with `expected_version` and optional `supersede_draft`).

**Why:** enterprises need Ops to post new work orders (either directly assigned or into an open dispatch pool for technicians to claim atomically), map technicians to reporting managers so approvals route cleanly, and prevent mid-flight draft or committed-stock races during reassignment.

**Approved by owner:** 4 December 2026.

## 22. Work-order conversation continuity (schema.sql, docs/api.md) - approved

**What:** additive migration (`0007_work_order_turns.py`) adding `work_order_turns` (`id`, `work_order_id`, `actor_id`, `speaker`, `text`, `created_at`) and `GET /v1/jobs/{work_order_id}/turns` in `docs/api.md`.

**Why:** technicians reopening a work order lost spoken continuity, and the voice agent defaulted to Hindi examples and generic "what to change" greetings even on completed or awaiting-approval jobs. Saving finished turns per work order and making `resume_summary` state- and language-aware keeps continuity without touching frozen `JobContext` or safety fences.

**Approved by owner:** 4 December 2026.

## 23. Voice accuracy: wiring the new understanding checks and Live settings - approved by owner 4 Dec 2026, item 1 done, items 2 to 4 pending

Written by the voice accuracy study (`docs/voice-accuracy.md`). The number may need to change if another change request lands first. Nothing below is built. Every item touches a file outside the understanding folder, a frozen file, or the web audio capture, so it waits for the owner.

1. **Magnitude check in `services/core/voice/tools.py`.** In `apply_draft_patch` (next to `_spoken_quantity_conflict`), call `check_magnitude(parsed, part.min_qty, part.max_qty)` from `services/core/understanding/magnitude.py` on the model's own quantity for weighed parts. On `Ask`, return `CLARIFY` with the alternatives ("1 gram or 1 kilo?", "25 kilo or 2.5 kilo?"). Today `RF-410A` has `min_qty` 1 g, so "1 g" passes R03 and reaches the read-back. Fail safe, no schema change. Needs a test in `tests/voice/test_spoken_quantity.py` and one on real Postgres.
2. **Strip non-speech markers before the transcript is used.** In the reducer (`_on_input_transcript`) and the gateway (`last_utterance`), run `strip_non_speech` (already in `services/core/understanding/transcript.py`) and skip a finished transcript for which `is_non_speech` is true. `matches_confirmation` and `parse_quantity` already ignore markers, so this only fixes what is saved as a turn and shown in the conversation fold (`<no speech>{pause}` is currently stored as a user turn). Reducer and gateway belong to the session that fixes the resume bug, so it must be coordinated.
3. **Echo the quantity digit by digit in the read-back.** `services/core/domain/readback.py` (Core) could add `quantity_echo(...)` text from `services/core/understanding/echo.py` for weighed parts ("2 point 5 kilo, 2 5 0 0 gram"), so that "25" and "2.5" sound different. `critical` strings stay the same. Needs native review of the wording first (same list as T-9 in `docs/ux/native-review-list.md`).
4. **Live configuration** (`services/core/voice/adk_adapter.py`, `build_run_config`): see the table in `docs/voice-accuracy.md` section 8. In short: keep `mode` VERBATIM, test `custom_vocabulary`, and test a lower end-of-speech sensitivity only with the measured numbers there.
5. **Optional, frozen file:** none needed. No change to `schema.sql`, `contracts.py`, `events.py`, `erp/base.py` or `docs/api.md`.

**Status after approval (4 Dec 2026).**
- Item 1 done: `_magnitude_conflict` in `services/core/voice/tools.py` runs in `apply_draft_patch` after the spoken-quantity check and answers CLARIFY with the likely alternative. Tests in `tests/voice/test_spoken_quantity.py`.
- Item 2 not done on purpose: it edits the reducer and gateway, which the session fixing the re-entry bug owns. Do it after that merges.
- Item 3 not done: needs native review of the wording first.
- Item 4 not done: `build_run_config(mode)` has no language today. The language is known only in `socket.py`, so passing it to the adapter changes `socket.py` and the `LiveModelAdapter.open` protocol in `live.py`. Measured benefit: `docs/voice-accuracy.md` section 6 (`language_codes`). Do it together with the same session.

### Status note, demo rehearsal (5 Dec 2026)
Item 2 of CR23 is partly done: the socket now sends a marker-only transcript as empty text and saves no turn for it, and the web client drops the empty line. The reducer and gateway user-transcript path is not changed.

## 24. Persist per-session usage in `usage_meter` (Core db layer) - proposed

Written by the unit economics study (`docs/strategy/unit-economics.md`). No frozen file changes: `usage_meter` already exists in `schema.sql` with token columns by direction and modality and `cost_micro_usd`. It has no `work_order_id`, so cost per work order needs either a join through `session_id` to `live_sessions` (works today) or a new column (would be a schema change, not asked for here).

**What:** on socket close, write one `usage_meter` row per Live session from the tally in `services/core/voice/usage_log.py` (today it is only logged on the `fieldsure.usage` logger). Map `prompt_text`, `prompt_audio`, `output_text` plus `thoughts`, `output_audio`. Leave `cost_micro_usd` at 0 or fill it from an environment price table, so prices stay out of the code. The owner of the db layer adds a repo function and a Postgres test.

**Why:** the daily cost cap named in `docs/design.md` section 9 and `docs/strategy/flows-and-pain-points.md` needs a stored count, and a log line is lost when the container is. The Voice side is done; this is the Core half.

Status: not started.


## 25. Agent action rows: one event and one read route (events.py, docs/api.md) - approved

Written by the action-view work (`docs/output-requirements-audit.md` sections 3 and 4). The code that depends on it is in the last three commits of branch `claude/action-view-866f07`, titled "pending owner approval of change request 25". It is not on main until the owner merges.

**What:**
1. `Event.AGENT_ACTION = "agent.action"` in `services/core/domain/events.py`. One event for one step the agent took or one decision the server made on a work order. Payload: the usual bus fields plus `seq` (order within the work order), `kind` (`heard`, `tool_call`, `decision`, `human`, `confirmation`, `commit`, `erp`), `outcome` (`info`, `allowed`, `refused`), `summary` (plain words, English), `code` (an `ErrorCode` value, only on `refused`), `reason` (the code in plain words, only on `refused`).
2. `GET /v1/jobs/{work_order_id}/actions` in `docs/api.md`: the rows for one work order in order, with the same job-level access as `GET /v1/jobs/{work_order_id}/turns` (a technician sees only their own jobs; managers and Ops can read any job, as they can today).
3. No change to `schema.sql`. Rows go into the existing `audit_log`: `action = 'agent.action'`, `correlation_id` is the request or session correlation id, `detail` jsonb holds `work_order_id`, `kind`, `outcome`, `summary`, `code`, `reason`, `session_id`, `draft_version`. Each row is written in the same transaction as the change it describes, then published on the bus (delivered only if the transaction commits).

**What is stored and what is not:** the short heard text that is already saved as a turn, tool names with arguments in plain words (part name, quantity, unit), the server's decision. Never audio, tokens, secrets, phone numbers or e-mail addresses.

**Why:** the problem statement asks the demo to show the actions the agent took. Today the Ops trace shows state changes only. Tool calls, server refusals and what was heard are not recorded.

**Role rules:** Ops sees what the Ops trace already shows (draft changes, approval requested and decided, commit, ERP sync) plus heard text, tool calls and refusals. Manager rows carry no new data beyond the approval the manager already sees. A technician receives only rows of their own work orders (a job that is not theirs answers 404 `NOT_ASSIGNED`, like `/turns`). Tested on real Postgres.

**If this is not approved:** steps 1, 3 and 4 of the branch stand alone (latency, technician states, tests). The timeline then stays the existing Ops trace.

**Approved by owner:** 5 December 2026 (in chat). Merge is still the owner's.

### Voice socket messages added by the action-view work (no frozen file)
`apps/web/src/voice/protocol.ts` gained two server messages, kept in step with `services/core/voice/socket.py` and the fake server: `{"type":"latency","ms":N}` after each reply, and `{"type":"refusal","code":"<ErrorCode>","tool":"<name>","heard":"<short text>"}` when the server refuses a tool call. The technician screen words the refusal from the code, never from model text.


## 26. Profile names on `/v1/auth/me` and the read-only `GET /v1/dashboard` (docs/api.md) - approved

Written by the dashboards data work (`docs/ux/dashboards-research.md` sections 2 and 4). No schema change, no change to `contracts.py` or `events.py`. Everything is read only and reads tables that already exist. The code is in commits titled "pending owner approval of change request 26".

**What:**
1. `GET /v1/auth/me` gains optional fields (the `user` object of the login replies is unchanged). A technician gets `manager_name`, `van_warehouse_name`, `depot_warehouse_name` (null when not set). A manager gets `team`, a list of `{id, name}` for the technicians mapped to them. An Ops reply gets none of these. Existing fields are unchanged.
2. `GET /v1/dashboard`, manager and Ops only (a technician gets 403 FORBIDDEN). One route, the body depends on the caller's role: `{generated_at, role, manager?, ops?}`. Money is integer paise. Every list is capped at 20 rows. A figure that cannot be computed is `null`, never 0. The exact fields are in the runbook section "Dashboard endpoint".
   - Manager part: waiting count, oldest age and age bands; decided in the last 24 hours; median seconds to decide over 7 days; authorised value over 7 days against the approval limit; team (only technicians mapped to this manager) with state, open jobs and value waiting; repeat repairs over 90 days for that team's jobs; the last 20 decisions with the note.
   - Ops part: jobs by state; waiting on a manager (count and oldest age only); ERP sync (pending, failed, oldest pending age, last synced, the failed rows); voice (open sessions, sessions and reconnects in 24 hours, reply latency from the saved `latency.sample` rows); open pool; technicians now; stock that cannot serve a request; repeat repairs; cancellations and credit notes over 7 days; authorised value by client over 30 days; team health.

**Why:** the manager and Ops screens look empty because no route returns a figure, and the profile page cannot show a manager or a van by id alone.

**Role rules:** a manager sees only technicians mapped to them (technicians with no manager are not counted). Ops never receives a manager's decision note, a manager's name on a decision, or the money of a single request: waiting on a manager is a count and an age. A technician has no access.

**Windows are rolling** (24 hours, 7 days, 90 days from the request time), not calendar days, so the figures do not depend on a time zone.

**Not part of this request:** `GET /v1/audit`, the job timeline route, the risk score, names on `ApprovalItem`, stored stress results (all in the research, each needs its own request).

**Approved by owner:** yes, 5 December 2026 (stated in chat, merged with the dashboards data branch).


## 27. `GET /v1/jobs` fails with 500 when a job has no technician (services/core/domain/results.py) - fixed

Found by the dashboards UI work. After `make reset-demo` (which now loads the dashboard seed with open-pool jobs), `GET /v1/jobs` as Ops answers `500`: `JobSummary.assigned_to` is `str`, and open-pool work orders have `assigned_to = null`, so response validation fails (`ValidationError ... assigned_to Input should be a valid string`). The Ops "Job and draft" card cannot list jobs. A technician's list is unaffected (their jobs are all assigned).

**What:** make `JobSummary.assigned_to` `str | None` in `services/core/domain/results.py` (not a frozen file), regenerate the web types. Web already handles a null owner (it does not read the field).

**Why:** a real 500 on a demo path. The web now shows a plain "The job list could not be loaded" with a retry instead of the raw error, but the list stays empty until Core is fixed.

**Tests:** a route test for Ops listing jobs with one open-pool order; a positive and a negative (an assigned order still shows its technician).

**Status:** fixed in Core on main at dd7b4aa. The web branch did not touch `services/`.


## 28. Stock refresh trust, unavailable error and manager-timeout reason (approved)

**Approved by the owner:** 5 Dec 2026, in the request to fix the end-to-end gaps.

**What:** add `STOCK_UNAVAILABLE` to the frozen `ErrorCode` contract; document and implement
`POST /tasks/stock-refresh`; allow the configured Core service account to authenticate to the
worker; let Core call the route before job-context and draft-validation reads; and let
`session_control` carry the `waiting_timeout` reason to the browser.

**Why:** the stock mirror was not called, Core rules read only seeded inventory, and the technician
received no specific next step when the manager wait timed out. A stock failure now fails closed
while preserving the draft. A timeout keeps approval pending and points the technician to the
manager or office; it never routes, approves or rejects automatically.

**Applied:** no schema change. The worker writes the ERP result to the existing mirror. Core caps
usable stock at the lower of the live mirror and local available quantity. This is conservative
when ERP and FieldSure reservations overlap: it may refuse stock that is available, but it cannot
authorize more than either view reports. A missing or stale mirror when ERP is down returns
`STOCK_UNAVAILABLE`; a partial mirror is not a valid fallback, and stale stock is never presented
as live.


## 29. Show the manager's decision note to the technician (schema.sql, migration 0008, docs/api.md) - approved, built

Found by the technician screen review (`docs/ux/mockups/technician-v3.html`, screen 14). The manager screen has an optional note field and sends `note` with the decision, but the note is only written to the audit log and to the `approval.decided` event. It is not stored on the approval row and `GET /v1/drafts/{id}` does not return it, so after a reload the technician sees "the manager said no" with no reason. Only the voice agent hears it, once, from the event.

**What:**
1. `approvals` gets a nullable `note text` column (migration `0008`, mirrored in `schema.sql`). The decision call stores the trimmed note, at most 200 characters, the cap the request already enforces, or null.
2. The draft view's `approvals[]` entries gain `note: string | null`.
3. Who sees it: the technician who owns the work order and managers who may see the draft. Ops never receives it, as in change request 26. The route leaves the field null for Ops.
4. No change to how a decision is made, to hashes or to versions. The note stays outside the canonical hash.

**Why:** a technician who is told no needs to know what to change. Today that depends on the agent saying it aloud once.

**Tests:** a rejection with a note shows it to the technician and the manager after a reload; Ops gets null for the same draft; a decision without a note gives null; a note over 200 characters is refused by the request check as today.

**Web:** the rejected card (screen 14) shows the note when present and "Priya said no" alone when not.

**Approved by owner:** yes, 5 December 2026 (stated in chat). Build it with the technician screens work, not before.


## 30. Over-limit figures and line source kinds on the manager's approval item (docs/api.md) - approved, built

From the manager screens review (`docs/ux/manager-redesign.md`). The manager decides from "₹6,400 against ₹3,000", and the screen would have to subtract to say "₹3,400 over". The browser must not do money maths, and a line showed a raw warehouse id ("V-17", "DEPOT-MADHAPUR") instead of van, depot or ordering.

**What:**
1. `GET /v1/approvals` items: `caps` gains `over_tech_paise` and `over_client_paise`, integers in paise, counted the way rules R08 and R09 count (committed plus this order, minus the cap, never below 0).
2. Each item line gains `warehouse_kind` (`van`, `depot`, `procurement`, or null when no source is chosen).
3. No schema change, no change to `contracts.py` or `events.py`. Read only; the decision route is unchanged.

**Tests:** `tests/integrity/test_approval_item_limits.py` (over figures equal the rule's sum and kinds are right; within the limit both are 0).

**Approved by owner:** yes, 5 December 2026 ("go ahead with the recommended").


## 31. Recent decisions for the Ops activity list (docs/api.md) - approved, built

From the Ops portal plan (`docs/ux/ops-redesign.md`). The Ops activity list only holds events that arrive while the page is open, so it is empty on first load.

**What:**
1. New read-only `GET /v1/admin/events?limit=` (ops only, 1 to 200, default 50). Returns the latest `audit_log` rows for approval requested and decided, completion, credit note and cancellation proposals, newest first, as `{event, work_order_id, correlation_id, version, decision, at}`.
2. The route never returns the `detail` column. An approval's detail holds the manager's note, which Ops must not see (change request 29).
3. No schema change, no change to `contracts.py` or `events.py`. Managers and technicians get 403.

**Tests:** `tests/integrity/test_admin_recent_events.py` (newest first, work order joined, no note in the output, limit cap, non-Ops refused).

**Approved by owner:** yes, 5 December 2026 ("go ahead with the recommended answers").

## 32. Durable job conversation registry and connection readiness - approved, staged implementation

6 Dec 2026. Owner approved the frozen schema/API work in chat ("approve").

**What:** add persistent conversation/ownership/provider-checkpoint mapping in the business schema and a reviewed migration; describe readiness and retry/error semantics for voice websocket messages in docs/api.md. Exact fields, uniqueness and takeover constraints are proposed in [session-registry-implementation.md](session-registry-implementation.md). Review a business context revision covering manager decisions with unchanged draft version. Existing business transaction/confirmation contracts remain authoritative.

**Why:** current live_sessions IDs represent temporary safety authority, not durable per-job ADK identity. Reusing ADK history without a durable authorised mapping and exclusive writer handoff risks cross-job context, concurrent runners and stale confirmation. Browser websocket-open currently precedes server/provider readiness.

**Delivered without changing frozen interfaces:** opt-in dedicated local ADK Postgres storage, dependency support, bounded session cleanup and storage retrieval tests. Runtime job conversation reuse is not enabled.

**Registry/readiness stage:** migration 0009 adds voice_conversations and voice_connections. Each application safety session is bound to an authorised persistent job/actor/backend namespace; cleanup conditionally releases its own owner. Existing live_sessions remains safety authority. The browser waits for ready and resets retry attempts only after five stable seconds. ADK production readiness requires provider activity and an ownership/account/assignment recheck. Provider initialization failures close 1013; policy refusal closes 1008 and stops automatic retries. docs/api.md describes the protocol. schema.sql stays the historical baseline, with changes applied by migration as in previous revisions.

**Resumption stage on the branch:** migration 0010 records the ADK generation, drain health, compatible provider checkpoint and update sequence. Normal drained reconnects reuse ADK identity; uncertain writers get separate generations and stale writes are fenced. The session service presents bounded text-only history, strips handle values from archived events, and projects current Postgres facts on tool results and external changes. New tool runners capture immutable safety/turn/utterance context; restored function-call IDs are refused. `speech_start` provides a current-browser capture marker, while old confirmation windows remain invalid. A rejected supplied handle gets at most one application fallback before readiness. Live provider and real hardware acceptance remain separately recorded gates.

**Acceptance:** concurrent allocation/takeover, old writer/cleanup rejection, per-user/job isolation, current approval checkpoint, read-back invalidation, bounded retries and no stale speech accepted. No staging or live-run change authorised by this request.

## 33. Ops view and retry of failed ERP deliveries (docs/api.md) - approved, built

Status: approved by the owner on 6 December 2026 with the stuck thresholds as written (pending over 10 minutes, or pending with 5 or more attempts); built on branch `claude/erp-delivery-view-0a82a7`. The retry is also added to the `GET /v1/admin/events` list so Activity shows it (the work order comes from the outbox row; no error text is returned). The two dashboard integers sit directly in the `ops` block. Plan: `docs/erp-real-integration-plan.md` step 4.

**Why.** Once staging uses the real ERP (plan step 5), a delivery can be refused for a reason outside FieldSure: a master record missing in the ERP, stock changed there, a plan limit. The worker marks the outbox row `FAILED` and, by design, every later row of that work order waits behind it (only a `SYNCED` row proves the ERP accepted the step before). Today nobody can see this or act on it: the technician's receipt shows the error, Ops has no list, no counter and no retry, and a `PENDING` row that never gets delivered looks the same as one still in flight.

**What.**
1. `GET /v1/admin/erp-deliveries?status=failed|stuck|all&limit=` (Ops only; `limit` 1 to 200, default 50; `status` default `failed`). Returns `[{event_id, work_order_id, seq, kind, status, attempts, last_error, created_at, age_seconds, blocked_after}]`, oldest first. `stuck` means `PENDING` for more than 10 minutes, or `PENDING` with 5 or more attempts. `blocked_after` is the number of later rows of the same work order that are waiting. The route never returns `payload` (it holds prices and customer data) and `last_error` is cut to 300 characters.
2. `POST /v1/admin/erp-deliveries/{event_id}/retry` (Ops only, no body). Allowed only when the row is `FAILED`: it sets the row back to `PENDING` with `attempts` 0 and leaves `last_error` until the next attempt replaces it. The event id does not change, so the ERP's lookup-before-create finds anything the earlier attempt already made and creates no duplicate. Any other status returns 409 `ILLEGAL_STATE`; an unknown event id returns 404. It writes one `audit_log` row (`erp.delivery_retry`, who, event id, the previous error). Calling it twice in a row is safe: the second call finds a `PENDING` row and returns 409.
3. `GET /v1/dashboard`, the `ops` block, gets two additive integers: `erp_failed` and `erp_stuck`.
4. Web, Ops only: the Overview "Needs attention" list shows "ERP delivery failed" and "ERP delivery stuck" items; the job side panel shows the error and a Retry button with a confirmation; Activity shows the retry.

**Deliberately not included.** No "skip" and no "mark as synced". A skipped row would let later rows reach the ERP out of order, and a forced `SYNCED` would claim something the ERP never accepted. If the cause is permanent, fix it in the ERP and retry; if the operation must be abandoned, it goes through the normal workflow (cancellation or compensation), not a database flag.

**Safety.** The model has no tool for this. The route creates and changes no business fact: it only asks the worker to deliver an already authorised event again, with the same event id. `ops` still never approves a repair. Money, quantities and approvals are untouched. Role isolation stays: managers and technicians get 403. This is an operational control, not a draft change, so the "no free-form REST write to a draft" rule does not apply.

**No change** to `schema.sql`, `contracts.py` or `events.py`. `docs/api.md` gets the two routes and the two dashboard fields, and `tests/unit/test_routes_match_api_doc.py` keeps them equal.

**Tests.** Real Postgres: list returns only failed rows by default and never the payload; stuck selects the right rows; retry flips only `FAILED`, resets attempts, keeps the event id, writes the audit row; a second retry and a retry of `SYNCED` or `PENDING` give 409; unknown id gives 404; manager and technician get 403; a retried row is delivered by the worker (fake ERP) and a duplicate record is not created when the first attempt had already created it (lookup). Web: Needs-attention items, Retry confirm and disabled state while saving, no button for non-failed rows, nothing shown to manager or technician.

**Decided by the owner (6 Dec 2026).** The thresholds as written; Ops sees the error text of every job.

**Approved by owner:** yes, 6 December 2026 ("approve and build").

## 34. Way out of a permanently refused authorisation - option B built

Status: proposed on 6 December 2026, after S1e (`docs/enterprise-job-flow-design.md` section 10). The owner chose option B the same day ("Build option B") and it is built on branch `claude/cr34-option-b`; option A is not built and stays the fallback. Rule in `services/worker/outbox/dispatcher.py` (`_cancels_refused_authorisation`); tests in `tests/erp/test_refused_cancellation.py`.

**Why.** When the ERP permanently refuses an authorisation (stock gone in the ERP, a missing master record that cannot be added), the outbox row is `FAILED` and every later row of the work order waits behind it, because only `SYNCED` proves the ERP accepted the predecessor (`services/worker/outbox/dispatcher.py`). S1e stops completion and tells the technician, and Ops can fix the cause and retry (CR33). If the cause cannot be fixed, the technician can cancel the authorisation by voice and the manager approves, but that cancellation row sits behind the failed row and never reaches the ERP. The work order stays blocked. CR33 rules out "skip" and "mark as synced", and this CR keeps that rule: nothing may claim the ERP accepted something it did not.

**Option A: Ops "abandon" action (new route, new status).**
1. `POST /v1/admin/erp-deliveries/{event_id}/abandon` (Ops only, body `{reason}`, reason required, at most 300 characters). Allowed only for a `FAILED` row of kind `authorise` whose delivery made no ERP record (`erp_ref` empty or lists nothing).
2. The row gets a new status `ABANDONED` (needs the `outbox.status` CHECK in `schema.sql` to allow it, an Alembic revision). `ABANDONED` never counts as `SYNCED`, so it never proves ERP acceptance, but the worker treats it as ended and no longer blocks later rows.
3. In the same transaction FieldSure's own reservation for that operation is released (stock back, work order back to `open`), an `audit_log` row `erp.delivery_abandon` records who and why, and the technician sees the job as open again.
4. Safety: not a draft change, no model tool, no money change, the original receipt stays as history. Role isolation: manager and technician get 403.
5. Cost: one frozen-file change (`schema.sql`, `docs/api.md`) and a new Ops decision on a money-adjacent state.

**Option B: let a full cancellation pass a refused authorisation (no new route, no frozen file).**
1. The worker's blocking rule changes in one place: a `FAILED` authorise row that made no ERP record does not block a later cancel row that fully cancels that same authorisation.
2. The cancel delivery finds nothing to release (lookup by event id returns nothing), records that, and ends `SYNCED`. The failed authorise row stays `FAILED` and visible to Ops as "cancelled by technician, nothing in ERP".
3. The path stays the existing one: the technician proposes the cancellation, the manager approves, read-back and confirm. No new Ops power.
4. Limits: a partly delivered authorisation (some lines reserved, then refused) must still release the lines that exist, so the rule applies only when the failed row's lookup finds no record at all; otherwise it stays blocked and needs Ops retry. A cancellation that covers only some lines does not unblock.
5. Cost: a worker rule change with tests; no schema or API change.

**Recommendation.** Option B first. It keeps the technician's own cancellation as the only way to abandon a repair, adds no Ops power over money, and needs no frozen file. Option A is the fallback if the owner wants Ops to close a job whose technician cannot be reached.

**Tests (either option).** Real Postgres: a failed authorise with no ERP record plus a full cancellation reaches `SYNCED` and unblocks later rows; a failed authorise with one record keeps blocking; a partial cancellation does not unblock; completion stays refused (S1e); no duplicate ERP record on retry. Option A adds: only `FAILED` authorise rows with no records can be abandoned, a reason is required, 403 for manager and technician, audit row written, `ABANDONED` is never reported as synced.

**Owner decision:** B (6 December 2026). A stays available if Ops must close a job whose technician cannot be reached.

## 35. Depot pick-up: Material Transfer depot to van (S1c)

Status: approved by owner 6 December 2026 ("Yes, start S1c"); built on branch `claude/s1c-depot-pickup-eb14fb`. Design: `docs/enterprise-job-flow-design.md` sections 7, 9 and 12 (gap G1).

**Why.** A depot line is reserved at the depot, but nothing moves the part to the van. `reservation_lines.dispatched_qty` exists (migration 0004) and cancellation reads it, but nothing sets it. At completion the stock is issued from the depot, so FieldSure and ERP stock of both warehouses are wrong after a depot job.

**What.**
1. `docs/api.md`: `POST /v1/jobs/{work_order_id}/pickup` (technician, body `{expected_work_order_version}`). One tap confirms the collection of every depot line of the job that is not yet collected. No read-back (owner decision 3). Reply: `{ok, replayed, lines: [{part_id, qty}], work_order_version}`. Errors: 404 not assigned, 409 `ILLEGAL_STATE` (nothing to collect, ERP refused the authorisation, no van, job not authorised), 409 `STALE_VERSION`, 409 `STOCK_CONFLICT`. Not a draft write: it changes no price, line or approval.
2. `contracts.py`: new model `ConfirmPickup` (ctx, `expected_work_order_version`) and the tool name `confirm_pickup` in `TOOL_NAMES`. Same fences as other tools: session and turn fence, `expected_work_order_version`, phase gate (allowed when no draft is open, or after a commit). The model passes no quantity, line or warehouse: the server collects exactly what it reserved at the depot.
3. `base.py`: new adapter method `transfer_to_van(event_id, work_order_id, lines) -> ErpRef`. Each line: `part_id, qty, from_warehouse_id, to_warehouse_id, reservation (doctype, name), reservation_event_id, reservation_line_no`. The adapter releases the depot reservation, posts a Material Transfer Stock Entry depot to van, and reserves the same quantity on the van against the same Sales Order line, each step with its own event id and lookup before create. Returns the Stock Entry.
4. Outbox kind `pickup` (no CHECK on `outbox.kind`, so no schema change). Event id `<original operation id>:pickup`, so a second tap cannot create a second row. It waits behind every earlier row of the work order (only SYNCED proves the predecessor).
5. `events.py`: unchanged. The screens get `commit.done` with `outcome: "PARTS_COLLECTED"`, and `erp.sync` from the worker.
6. `schema.sql`: unchanged. The reservation line moves with the part: `reservation_lines.warehouse_id` changes from the depot to the technician's van and `dispatched_qty` becomes the whole remaining quantity. Inventory moves in the same transaction (depot on hand and reserved down, van on hand and reserved up). Completion then issues from the van, and sets `dispatched_qty` to 0 with `remaining_qty` (the existing CHECK `dispatched_qty <= remaining_qty`).

**Rules.** Assigned technician only. The line must be a depot reservation with unissued stock. Whole quantity only (integer base units). A second tap is a replay, not an error, and moves nothing. The work order version goes up, so a cancellation proposed before the pick-up is stale. A collected quantity cannot be cancelled (existing rule: `dispatched_qty` is not cancellable); returning a part is not built. Completion with a depot line that was never collected is refused with a plain reason ("Collect the part from the depot first").

**Safety.** The model proposes nothing and decides nothing: the tool carries no business value. One Postgres transaction, lock order: live session (shared), work order, reservation lines, inventory sorted by (warehouse, part). Audit row `pickup.confirmed`, an agent action row, and the outbox row in the same transaction. No money is touched. ERP write only through the outbox worker with `fieldsure_event_id` on every record.

**Tests.** Real Postgres: pick-up moves reservation and inventory, bumps the version, writes outbox, audit and action; a second tap replays; wrong technician, manager, ops get refused; van line and procurement line are not touched; no van gives a refusal; refused authorisation blocks it; completion after pick-up issues from the van and leaves both warehouses right; completion before pick-up is refused; cancellation of a collected line is refused; voice tool fences (stale session, stale turn, stale version). Worker with the fake ERP: transfer, retry makes no duplicate, order behind the authorisation, failure keeps later rows waiting; ERPNext adapter with `httpx.MockTransport`. Web: Collected button, copy in three languages.

**Not verified.** ERPNext behaviour of releasing, transferring and re-reserving against the Sales Order line is proved only by the live gate (new check in the completion group). Not run: the owner approves live writes.

## 36. Job detail fields on a work order (S2, gap F1)

Status: approved by owner 6 Dec 2026 ("Yes, start S2"). Built on branch `claude/s2-job-detail-532ef4`.

**Why.** A work order holds only client, asset, technician, status, cap, priority and notes. The technician, manager and Ops screens lack the context a real job needs (what is wrong, where, who to call, when), and the service report has nothing to print (`docs/enterprise-job-flow-design.md`, F1).

**What.**
1. Alembic revision `0011_job_detail.py` (the next free number on 6 Dec 2026; if another branch also adds 0011, renumber at merge and fix `down_revision`). `schema.sql` stays the v1 baseline, as for revisions 0004 to 0010. New nullable columns on `work_orders`: `symptom`, `site_name`, `site_address`, `contact_name`, `contact_phone`, `scheduled_from`, `scheduled_to`, plus `details_version integer NOT NULL DEFAULT 1`. CHECK constraints: symptom 5 to 500 characters, site name at most 200, site address at most 400, schedule `scheduled_from < scheduled_to` when both are set.
2. `sla_due_at` is not stored. The server computes it as `created_at` plus 4 hours (urgent), 8 (high), 24 (normal) or 72 (low). It is read only in every response.
3. `POST /v1/admin/work-orders` accepts the new optional fields; `symptom` is required on create. The idempotency rule is unchanged: a replay with the same key returns the existing job; a replay with different fields keeps the existing behaviour (the existing job is returned, nothing is rewritten).
4. New route `POST /v1/admin/work-orders/{work_order_id}/details` (Ops only): body `{expected_version, ...fields}`. `expected_version` is compared with `details_version`, so a stale form returns 409 `STALE_VERSION`. Allowed while the job is `open` or `authorised`; any other status gives 409 `ILLEGAL_STATE`. Writes an `audit_log` row `work_order.details_edit` (field names only, never values) and publishes the existing `work_order.assigned` event with `mode: "details"` so screens refresh (`events.py` is not changed).
5. Responses: `GET /v1/jobs`, `GET /v1/jobs/available`, `GET /v1/admin/work-orders` and the claim reply carry the fields. `GET /v1/jobs/{wo}` (the job context the agent also reads) carries symptom, site, schedule and SLA but never the contact phone. `GET /v1/approvals` items carry symptom and site. `GET /v1/reports/{wo}` carries symptom, site and the scheduled window.

**Safety.**
1. The fields are never read by rules, pricing or the canonical draft hash. Editing them bumps `details_version` only; `work_orders.version`, drafts, approvals and confirmation windows are untouched, so nothing is voided.
2. The model gets no new tool. It receives symptom and site in the job context; the contact phone and name are never sent to it.
3. The contact phone is personal data: never written to logs, events, the audit row or the outbox payload.
4. Role isolation: only Ops may create or edit; manager and technician get 403. A technician sees only their own jobs' fields; a manager sees symptom and site on the approval card.

**Tests.** Unit: field validation and the SLA table (positive and negative). Real Postgres: create with fields, replay, stale edit, edit on a completed job refused, edit leaves `version`, drafts and approvals untouched, audit row has no values, 403 for manager and technician, report carries the fields. Web: Ops form, technician card, manager card, copy in en, hi-en, te-en.

## 38. Job timeline read route (S6, gap F9)

Status: approved by owner 6 Dec 2026 ("Yes, start both"). Built on branch `claude/s6-job-timeline-6d4282`.

**Why.** There is no single readable history per job. The pieces sit in `audit_log`, `approvals`, `confirmations`, `operations`, `outbox` and the work order (`docs/enterprise-job-flow-design.md`, F9 and section 14).

**What.** One new read route in `docs/api.md`: `GET /v1/jobs/{work_order_id}/timeline?audience=internal|customer&limit=1..200`. No schema change, no new event, no write, no new tool. Entries are built from existing tables by pure functions in `services/core/domain/timeline.py`.

**Safety.**
1. Access is the same as `/actions`: Ops and managers read any job, a technician only their own; anyone else gets 404.
2. Ops never receive a manager's name or decision note on an entry (CR26); a technician receives the note (CR29) but never the raw ERP error text; managers and Ops receive the cut ERP error.
3. The customer audience is an allow-list: five business milestones with fixed wording, no names, notes, errors, money, phone, caps or receipt ids, and only the invoice name as a reference. Every role gets the same customer view.
4. No entry holds money, contact phone or technician cap. The outbox payload is never read.

**Tests.** `tests/unit/test_timeline.py` (order, role filters, one test per forbidden customer field), `tests/integrity/test_job_timeline.py` (real Postgres: chain, ERP states, roles, 404, limit, read writes nothing), web `JobTimeline.test.tsx` and the Ops, Manager and Tech screen tests.
## 37. Procurement lines: purchase request, fulfilment state, completion gate (S1b, gaps G2, G3, G4, G8)

Status: approved by owner 6 December 2026 ("Yes, start both"). Built on branch `claude/s1b-procurement-0b5974`. Design: `docs/enterprise-job-flow-design.md` sections 7 and 9 (decisions 1, 2, 4, 5).

**Why.** A procurement line is saved with `reserve=false` and the worker skips it, so no ERP document exists, purchasing never learns a part is needed, nothing records whether the part arrived, completion can be committed and billed for a part that never came, and cancelling the line cancels nothing.

**What.**
1. `schema.sql` stays the v1 baseline. Alembic revision `0012_procurement.py` (the next free number on 6 Dec 2026; another session may add a revision at the same time, so renumber at merge and fix `down_revision`). `reservation_lines` gets nullable `fulfilment` (CHECK `requested`, `ordered`, `received`; set only on procurement lines), `eta_days_min`, `eta_days_max`, `purchase_cost_paise`, `received_at`, `received_by`, `received_via` (CHECK `erp`, `ops`). `parts` gets nullable `lead_time_days_min`, `lead_time_days_max`, `purchase_cost_paise` (cost to FieldSure, per base unit; when empty the customer unit price is used as a conservative estimate).
2. `events.py`: new event `procurement.updated` (data: `state`, `via`). Screens refresh on it.
3. `contracts.py`: `RuleId.R12` (procurement cost above the configured limit). No new tool and no new model-visible field.
4. `base.py`: three adapter methods. `request_part(event_id, work_order_id, part_id, qty, *, required_by, lead_time_days) -> ErpRef` creates a purchase-type Material Request (lookup before create). `part_request_status(event_id) -> PartRequestStatus | None` returns `requested`, `ordered` or `received` (received means Purchase Receipt quantity covers the request) plus the item lead time in days when the ERP has one. `cancel_part_request(event_id) -> bool` cancels the request if the ERP shows it neither ordered nor received, and returns whether it did.
5. `docs/api.md`: `POST /v1/admin/work-orders/{work_order_id}/procurement/{line_no}/received` (Ops only, body `{expected_work_order_version, original_operation_id}`); and the job, approval and ops list replies carry `waiting_for_part` and per-line fulfilment fields. Reply of the route: `{ok, replayed, work_order_version, line}`. Errors: 403 for technician and manager, 404, 409 `STALE_VERSION`, 409 `ILLEGAL_STATE` (not a procurement line, job not authorised).
6. Outbox kind `procurement`, one row per authorisation that has procurement lines, event id `<operation id>:procurement`, written in the commit transaction behind the authorisation row (next `seq`). Worker creates one Material Request per line with event id `<operation id>:procurement:<line_no>`, linked to the work order by `fieldsure_event_id` and `fieldsure_work_order` (remarks). Only SYNCED proves the predecessor, as for every row.

**Rules.**
1. Fulfilment is owned by the server: `requested` at commit, `ordered` and `received` from the ERP reconcile step, `received` also by an Ops tap. Never from the technician or the model. A state never goes backwards.
2. Completion gate: `propose_completion` and the completion commit refuse with `ILLEGAL_STATE` and a plain reason while any procurement line with quantity left is not `received`. A job may therefore be completed on a second visit; one work order, one completion.
3. Waiting for part is derived, not a work order status: a job is "waiting for part" while it is authorised and has a procurement line that is not `received`. No change to `work_orders.status`.
4. Cancelling a procurement line: allowed while `requested` (the worker cancels the Material Request; if the ERP shows it already ordered, the delivery fails visibly for Ops); refused with `ILLEGAL_STATE` once `ordered` or `received` ("already ordered, ask the office"). So a part that arrived or is on a purchase order is never dropped; the office handles it by hand. Cancelling never changes inventory (procurement holds none).
5. Lead time: ERP item lead time when present (shown as `d` to `d+1` days), else the per-part default, else the server default `PROCUREMENT_DEFAULT_LEAD_DAYS_MIN`/`_MAX` (2 and 3). Always spoken as a range, never a promise.
6. Cost: `R12` is a warning (adds a manager approval through the existing `needs_manager` path) when the procurement cost of the draft is above `PROCUREMENT_COST_LIMIT_PAISE`. The owner has not set the limit; default 500000 paise (Rs 5,000), documented as provisional. Below it the cost is information on the manager card only.
7. Stock: a received part is not added to FieldSure inventory (procurement warehouses hold none), so completion does not issue it from FieldSure stock and the ERP issue entry still skips procurement lines. The invoice bills the line. Posting the Purchase Receipt issue in ERP is left for a later slice.

**Safety.** Ops mark-received is one transaction: live session not needed (Ops is not a voice actor), work order locked, reservation lines locked, version check, update, version bump, audit row `procurement.received`, event. A second tap replays. The technician route does not exist, and the voice tools gain nothing. The worker writes `fulfilment` only forward and only for lines of SYNCED procurement rows. ERP writes go only through the outbox and carry `fieldsure_event_id`.

**Tests.** Unit: rule R12 positive and negative, lead-time range, state order, waiting note. Real Postgres: commit stores `requested` and the outbox row, completion refused and allowed, Ops mark received (version fence, replay, technician and manager refused, audit), cancellation while requested and refusal once ordered or received, R12 adds a manager approval above the limit and not below. Worker: fake adapter creates one request, a retry makes no duplicate, order behind the authorisation, reconcile moves requested to ordered to received, never backwards, cancel. ERPNext adapter with `httpx.MockTransport`. Web: Ops card and button, technician waiting state, manager cost, copy in three languages.

**Not verified.** ERPNext Material Request, Purchase Order and Purchase Receipt behaviour is proved only by the live gate (new group `procurement`, dry run by default). Not run: the owner approves live writes.


## 39. One part from several sources: split the need per portion (S1d, gap G5)

Status: approved by owner 6 Dec 2026 ("Yes, start all three"). Built on branch `claude/s1d-split-sources-5f60d9`. Design: `docs/enterprise-job-flow-design.md` sections 7 and 16.

**Why.** A draft line has one `warehouse_id` and a part could appear once, so a part needed in a larger quantity than the van holds could not be split across van, depot and procurement.

**What.** No schema change, no migration, no new tool, no new field in a tool input.
1. `contracts.py`: only the comment on `DUPLICATE_LINE` changes. It now means the same part and the same source twice. `DraftLine`, `canonical_hash` (already sorted by part, source, quantity) and the tool models are unchanged.
2. One part may be on a draft as several lines, each with its own `warehouse_id`; each line is one reservation line, one operation line and one outbox line, so reservations, pick-up, procurement states and cancellation already work per portion.
3. The model gives the whole quantity and no source. The server plans the split from stock (`services/core/domain/split.py`): the technician's own van, then depots by id, then procurement for what is left. Other technicians' vans are never used when the own van is known. A source the model names is kept as one line, as before. Without a procurement source and with short stock the line stays without a source and rule R07 blocks, as before.
4. `PatchResult.source_note` (not frozen, `results.py`) carries the server's plain sentence when a part was split or goes to be ordered, for example "Pressure transducer: 2 from Van 17, 1 from Madhapur depot, 1 to be ordered". The audit row and the agent action record the same text.
5. A patch: `remove_part_ids` removes every portion; `set_qty` on a split part is the new whole need and is split again; `set_qty` on a one-source part changes that line; an add with no source for a part already on the draft, or the same part and source twice, is `DUPLICATE_LINE`; quantity bounds apply to the total of the portions. `choose_option` puts a split part back together on one source if that source can supply the whole quantity.
6. Rules per portion: stock (R07) for each portion against its own source; caps (R08, R09) over the sum of the amounts; procurement cost (R12) over the portions to order only; coverage, repeat repair and bounds (R03 to R06) are said once for the part, with bounds on the total.
7. Read-back: one sentence per part. A split part says how many come from each source and what waits, in the technician's language ("6 Compressor, charged: 2 from Van 17, 3 from Madhapur depot, 1 to be ordered, about 2 to 3 days"). A part from one source reads as before. The completion read-back groups the same way.
8. Cancellation: `propose_cancellation` with a part id selects every cancellable portion; with a quantity it is taken from what is only on order first, then the depot, then the van. A portion that is ordered or received refuses the whole cancel ("already ordered, ask the office"); a collected portion is skipped, and if nothing can be cancelled the answer is `OVER_RELEASE`.
9. Completion: portions that sit in the same place after a pick-up are summed for discrepancy, the stock issue and the ledger; a part that came from more than one place must be reported per source (`UNKNOWN_WAREHOUSE` otherwise). Pick-up of two depot portions of one part adds up on the van.
10. Behaviour that changed: a line with no source used to stay unplanned and block with R07; now the server plans it. Three existing tests that relied on the block now name a source that cannot supply the quantity (`tests/voice/test_tools_pg.py`, `tests/integrity/test_apply_patch.py`).
11. Voice (`services/core/voice`): `LineIn` says "whole quantity, no source unless named"; the patch tool says to speak `source_note` exactly; the prompt has one line for it (still under 3000 characters). Web: one row per part with the split in words on the Tech basket and read-back card and the Manager card; Ops already lists each portion as its own row. The words reuse the existing source copy in `en`, `hi-en`, `te-en`.

**Safety.** The model proposes the need only; the server decides every source and quantity, in integers. Approval binds to the hash of all portions, so any change of a portion bumps the version and supersedes approvals and open windows. The model never sees or sets a portion quantity it was not told by the server.

**Tests.** Unit: `tests/unit/test_split.py`, `tests/unit/test_split_rules.py`. Real Postgres: `tests/integrity/test_s1d_split.py` (split, commit, hash, stale, limits, duplicates, choose, cancel, pick-up, completion, worker). Web: `portions.test.ts`, `draftModel.test.ts`, `Basket.test.tsx`, `managerModel.test.ts`.

**Not verified.** The real ERPNext adapter: a collected depot portion is reserved on the van against the depot's Sales Order line, while the completion issue links to the van's order line, and `_release_for_issue` expects one active reservation per order line. The fake adapter passes. Needs a live gate run before staging.
## 41. Invoice mode, GST line, client GSTIN, payment status read-back (S5, flaws F6, F7, F10)

Status: approved by owner 6 Dec 2026 ("Yes, start all three"). Built on branch `claude/s5-invoice-mode-c0469e`. Design: `docs/enterprise-job-flow-design.md` sections 4 (S5), 3 (step 5, 7) and 18.

**Why.** Completion creates a submitted Sales Invoice straight from a technician's voice commit, with no tax and no finance step, and the job never shows whether the invoice was paid.

**What.**
1. `schema.sql` stays the v1 baseline. Alembic revision `0013_invoice_mode.py` (the next free number on 6 Dec 2026; S1d and S4 may add one at the same time, so renumber at merge and fix `down_revision`). `clients` gets nullable `gstin` (CHECK on the 15 character GST format) and `place_of_supply`. New table `invoices`, one row per work order, written by the worker when the Sales Invoice exists: `state` (`draft_pending_review`, `invoiced`, `paid`, `overdue`), `mode`, `subtotal_paise`, `tax_rate_bp`, `tax_paise`, `total_paise`, `gstin`, `place_of_supply`, the ERP name, who reviewed and when, when the ERP was last read. "Not invoiced" is the absence of a row.
2. `base.py`: `create_invoice(..., terms=None)` gains an optional `terms` (mode, tax rate, tax paise, GSTIN, place of supply). `finance_review` creates the Sales Invoice as a draft (docstatus 0), `auto` submits it as today; without `terms` the call behaves exactly as before. New `submit_invoice(event_id, invoice)` (submits a draft, a submitted one is returned as is) and `invoice_status(invoice) -> InvoiceStatus | None` (read only: ERP status word, docstatus, grand total and outstanding in paise).
3. `docs/api.md`: `GET /v1/admin/invoices`, `POST /v1/admin/work-orders/{work_order_id}/invoice/submit`, `POST /v1/admin/clients/{client_id}/tax` (all Ops only), and an additive read-only `invoice` object on the completion receipt and on a completed job in `GET /v1/jobs`.
4. Outbox kind `invoice_submit`, event id `<completion operation>:invoice_submit`, written by the Ops submit route behind the completion row.
5. Not touched: `contracts.py`, `events.py` (the existing `erp.sync` event refreshes screens), the voice tools. The model has no tool and no field for any of this.

**Rules.**
1. Mode comes from the environment, `INVOICE_MODE` = `auto` or `finance_review`; empty or unknown means `finance_review` (an unknown value never turns auto-submit on). The mode is fixed in the completion outbox row at commit time, so a later change never rewrites an invoice already queued.
2. GST is computed by the server in integer paise as one tax line on the whole invoice: `tax = (subtotal * rate_bp + 5000) // 10000`, which is round half up to the paisa. The rate is `GST_RATE_BP`, default 1800 (18 percent, provisional owner default), at most 2800. The invoice total is subtotal plus tax. The tax is an ERP tax row of type Actual, so the ERP total is the server's number and never the ERP's own rounding. It needs `ERP_GST_ACCOUNT`; without it, an invoice with tax is refused (not guessed). A credit note carries no tax in this slice.
3. Client GSTIN is optional. Only the 15 character format is checked (`^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$`), nothing is looked up on the GST portal. Place of supply is a free text field. No e-invoicing, no IRN. GSTIN and place of supply are copied into the completion row at commit and sent to the ERP as `billing_address_gstin`, `customer_gstin` and `place_of_supply` (India compliance fields; a site without them ignores them: to be proved by the gate).
4. Finance review uses the existing `ops` role. No new role. A separate finance role is an owner decision (see below). Segregation of duties stays: only `ops` reviews and submits an invoice, a manager never reviews invoices (403), a technician has no route, and `ops` still never approves a repair.
5. In `finance_review`, a credit note for a job whose invoice is still a draft is refused (`ILLEGAL_STATE`, "credit it after it is submitted"): the ERP needs a submitted invoice to credit.
6. Payment status is read by the worker reconcile (every 60 s) from the Sales Invoice status and never written by anything else. Mapping: Draft is `draft_pending_review`; Submitted, Unpaid, Partly Paid are `invoiced`; Paid is `paid`; Overdue is `overdue`. Cancelled and returns leave the state alone. A failed read changes nothing.
7. Lookup before create, `fieldsure_event_id` and outbox ordering are unchanged. The invoice event id stays `<operation>:complete:invoice`.

**Owner decisions still open.** (a) GST treatment: 18 percent as an exclusive line on top of the item amounts is provisional; item prices may already include GST, mixed rates or an exempt service may need item-level tax; credit notes need a tax line. (b) Who reviews invoices: `ops` is used for now; a separate finance role would be a new role in `vocab.py`, auth and routes.

**Safety.** The submit route is one transaction: work order lock, invoice row lock, outbox insert, audit row; a second tap replays. ERP writes go only through the outbox worker. The worker writes the `invoices` row only in the delivery transaction and the reconcile. Audit rows hold no GSTIN value.

**Tests.** Unit: rounding (half up, zero, large), rate limits, GSTIN format positive and negative, mode default and unknown value, ERP status mapping. Worker: fake adapter draft and auto, tax row, submit idempotent, reconcile moves states and ignores unknown or unreachable; ERPNext adapter with `httpx.MockTransport` (draft docstatus 0, tax row, refusal without account, submit and replay, status read). Real Postgres: commit carries terms, delivery writes the row, Ops submit (roles, replay, no invoice), credit note refused while draft, receipt and jobs show the state, client GSTIN route. Web: Ops review panel, status on the job, copy in three languages.

**Not verified.** ERPNext behaviour of a draft invoice, the Actual tax row, the GST fields and submit by PUT is proved only by the live gate (group `invoice_review`, dry run by default, never run against the real ERP in this slice).
## 40. Service report: notes, customer sign-off, photos, customer link (S4, gap F8)

Status: approved by owner 6 Dec 2026 ("Yes, start all three"). Built on branch `claude/s4-service-report-c09c9c`. Design: `docs/enterprise-job-flow-design.md` section 17.

**Why.** The service report prints the parts and the net charge only. There is no work note, no customer sign-off, no photo and no way to give the customer the report (F3, F8, F9). Disputes cannot be settled and the customer has no document.

**What.**
1. `schema.sql` stays the v1 baseline. Alembic revision `0014_service_report.py` (the next free number on 6 Dec 2026; S1d and S5 run at the same time and may also add 0013, so the number is final only at merge: renumber and fix `down_revision`). Three new tables, no change to an existing one:
   - `service_reports` (one row per job, created on first write): `notes` (at most 2000 characters), `version` (starts at 1, bumped by every notes save, photo and the sign-off), `signed_name`, `signature_kind` (`drawn` or `typed`), `signature_data` (a PNG data URL up to 60000 characters, or the typed name), `signed_at`, `signed_recorded_by`. The sign-off columns are all set or all empty.
   - `report_photos`: `kind` (`before`, `after`), `content_type` (jpeg, png, webp), `size_bytes`, `sha256`, `storage_key` (unique), `uploaded_by`, `created_at`, `retain_until`, `purged_at`.
   - `report_links`: `token_hash` (SHA-256, unique), `created_by`, `expires_at`, `revoked_at`, `revoked_by`. The token itself is never stored.
2. `docs/api.md`: eight routes (see the table there): `POST /v1/reports/{wo}/notes`, `/photos`, `/signoff` (assigned technician), `POST` and `GET /v1/admin/reports/{wo}/links` and `POST .../links/{link_id}/revoke` (Ops), `GET /v1/public/reports/{token}` and `/pdf` (no login). `GET /v1/reports/{wo}` also returns notes, `report_version`, sign-off, photos with signed links and `photo_limits`.
3. No change to `contracts.py`, `events.py`, the commit path or the worker. No new `ErrorCode` and no new event: screens read the report again after each write. Existing codes are used: `FORBIDDEN`, `NOT_ASSIGNED`, `STALE_VERSION`, `ILLEGAL_STATE`.
4. Photo storage: interface `services/core/platform/photos.py` (with an in-memory fake), Google adapter `services/core/platform/gcp/photos.py`, configured by `REPORT_PHOTO_BUCKET` (unset means photos are off and the upload returns 409). Bucket definition as files in `infra/gcp/`; nothing was created.

**Rules.**
1. Only the technician assigned to the job writes notes and photos or records the sign-off. Manager and Ops get 403, another technician 404. Writes open once the job is authorised (status `authorised`, `completion_review` or `completed`).
2. The customer sign-off is data: name, signature and time. It does not change `work_orders.status`, `work_orders.version`, any draft or any approval. After sign-off the report is closed to notes and photos; repeating the identical sign-off replays, a different one is refused.
3. Notes and sign-off carry `expected_version` (the report version); a stale call returns `STALE_VERSION` and changes nothing.
4. Photos: at most 3 before and 3 after per job, at most 5 MB, JPEG, PNG or WebP decided from the first bytes, never from the client header. The object goes to a private bucket; reads are only by signed links that last 10 minutes.
5. Retention: `retain_until` is set at upload to `REPORT_PHOTO_RETENTION_MONTHS` (default 12, provisional owner decision) after the upload. Nothing deletes automatically. `workflows.service_report.purge_expired` deletes the objects past their date and marks the rows; the owner runs it by hand (runbook, "Service report").
6. Customer link: Ops creates it with a duration (1 to 720 hours, default 72) and may revoke it at any time. The token is 256 random bits, returned once, stored only as a SHA-256 hash. Unknown token gives 404; expired or revoked gives 410. The view is read only, not cached and built by allow-list.
7. Customer view contents: client name, asset, symptom, site, visit window, work notes, parts used (name, quantity, covered or charged, amount), net charge, sign-off, photos (signed links) and the customer-safe timeline of CR38. Never a phone or contact name, a staff name, an approval note, a cap, a credit note reason, a discrepancy, a warehouse or part id, or an ERP error.

**Safety.** Audit rows (`service_report.notes`, `.photo`, `.signed`, `.link_created`, `.link_revoked`, `.photo_purged`) hold counts and ids, never the text. Role isolation is as in AGENTS.md: Ops never writes the report, the technician never manages links, the manager only reads.

**Tests.** Unit: image sniffing, signature checks, token hashing, retention maths, customer view allow-list. Real Postgres: each rule above with a positive and a negative case, token expiry, revocation, the leak check on the JSON and the PDF, purge. Web: technician report screen, Ops and manager view, print view, copy in three languages.

**Not verified.** The Google adapter (signed links through the service account) is untested without a bucket. The bucket, its IAM and the lifecycle are not created.

## 42. Labour and service lines with rate card (S3, flaw F2)

Status: approved by owner 6 Dec 2026 (provisional rate card in an editable table, half-up paise rounding once per line, travel time non-billable for now). Design: `docs/enterprise-job-flow-design.md` sections 2, 4 (S3) and `docs/s3-labour-lines-handover.md`.

**Why.** Only catalog parts can be lines on a draft (`contracts.py` `DraftLine`). Commercial HVAC visits also include diagnostic, repair labour hours, and preventive maintenance visits, which must be priced by the server from a rate card, bound to the approval hash and read-back, and billed as service items on the Sales Invoice.

**What.**
1. `schema.sql` stays the v1 baseline. Alembic revision `0015_labour_lines.py` (`down_revision = "0014"`) adds:
   - `contracts.tier` (nullable `TEXT`) so rate cards can vary by contract tier.
   - `rate_cards` (`id TEXT PRIMARY KEY`, `name TEXT NOT NULL`, `unit TEXT NOT NULL CHECK (unit IN ('hr', 'visit'))`, `service_type TEXT NOT NULL`, `default_rate_paise BIGINT NOT NULL CHECK (default_rate_paise >= 0)`, `cost_paise BIGINT NOT NULL DEFAULT 0 CHECK (cost_paise >= 0)`, `min_qty INTEGER NOT NULL DEFAULT 1`, `max_qty INTEGER NOT NULL DEFAULT 24`, `active BOOLEAN NOT NULL DEFAULT true`).
   - `rate_card_rates` (`service_id TEXT NOT NULL REFERENCES rate_cards(id)`, `scope_key TEXT NOT NULL`, `tier TEXT`, `client_id TEXT REFERENCES clients(id)`, `rate_paise BIGINT NOT NULL CHECK (rate_paise >= 0)`, primary key `(service_id, scope_key)`), allowing client-specific and contract-tier overrides without changing code.
   - `operation_lines.line_kind` (`TEXT NOT NULL DEFAULT 'part' CHECK (line_kind IN ('part', 'labour'))`).
2. `contracts.py`:
   - `DraftLine.line_kind: Literal["part", "labour"] = "part"` (default `"part"` so existing part lines and hashes stay backward-compatible). `canonical_hash()` includes `line_kind` whenever `line_kind != "part"`.
   - `apply_draft_patch` and `propose_completion` accept `line_kind="labour"` (12 tools in `TOOL_NAMES` unchanged).
3. `docs/api.md`:
   - `GET /v1/jobs/rate-cards` (authenticated) and `POST /v1/admin/rate-cards/{service_id}` (Ops only) to read and maintain the rate card table.
   - `JobContext` and `DraftView` include `rate_cards` and `line_kind` on lines.
4. `events.py`: unchanged (`draft.patched`, `erp.sync`, and existing events refresh screens).

**Rules.**
1. The model never states a price. It proposes a service code and integer hours or visits; the server resolves the rate from client override -> contract tier -> default rate card.
2. Rounding: `amount_paise = (qty * rate_paise * multiplier_bp + 5000) // 10000` (round half up once per line to whole paise; with integer base rates `qty * rate_paise` is exact integer paise).
3. Coverage: reuses `contract_coverage` (`coverage_of`) keyed by `service_id`. Covered labour lines have `amount_paise = 0` for the customer while retaining `cost_paise` for reporting.
4. Travel time is non-billable for now (no billable travel service item in the default rate card).
5. Labour lines have no warehouse, no inventory reservation, no stock issue, and no Maintenance Visit part line; they go to the Sales Invoice as service items through the outbox with `fieldsure_event_id`.
6. GST follows S5 (whole-invoice tax row on the Sales Invoice).

**Safety.** Approval hash, version bump, technician cap, client pre-approval cap, and server read-back apply identically to labour lines. Ops rate-card edits use `Role.OPS` only; managers and technicians cannot edit rate cards (403).

**Tests.** Unit: rate resolution (client override > contract tier > default), half-up paise rounding, coverage zero-charge + cost retention, patching/validation/evaluate without warehouse, canonical hash sensitivity. Real Postgres: migration `0015`, patch + validate + approve + readback + confirm + commit with mixed part and labour lines, Ops rate-card update, and completion invoice outbox payload. Worker: fake and `httpx.MockTransport` ERPNext invoice creation with service items, plus dry-run `erp/live_gate.py` group. Web: Tech labour picker, Manager approval card, Ops job detail & copy in three languages.

## 43. Playback setup timeout follows the bounded read-back failure path

**Observed.** A read-back marker that was not delivered within the voice tool's 10-second setup timeout returned an error to the model, but did not notify the reducer. The reducer therefore did not count the failed read-back, retry it once, or move to the documented tap-only fallback. The technician could hear a spoken-confirmation prompt while the server window was still unarmed. At the same time, the tap commit route accepted any open window, so a tap could commit before playback or the documented fallback.

**What.** The timeout now reports a nonce-bound playback failure to the voice reducer. The reducer closes that read-back, applies the existing one-retry limit, then creates the existing tap-only recovery window after the second failure. The existing explicit tap confirmation route remains available from the read-back card. No schema or API contract changes.

**Tests.** Focused tool, socket and reducer confirmation tests pass. A real staging voice run is still needed to verify the browser marker path and tap-only recovery together.
