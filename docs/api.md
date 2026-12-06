# API (frozen at M0)

Auth: JWT with role (technician, manager, ops). Base path `/v1`.

## fieldsure-core
| Method | Path | Who | Purpose |
|---|---|---|---|
| WS | `/v1/voice` | technician | Audio session (PCM 16 kHz in, 24 kHz out) plus JSON control messages (`ptt_start`, `ptt_stop`, `tap_confirm`, `interrupt`) |
| GET | `/v1/jobs` | technician | Jobs assigned to me. A completed job also carries `invoice` (same shape as on the receipt, change request 41). Each job also carries `priority`, `symptom`, `site_name`, `site_address`, `contact_name`, `contact_phone`, `scheduled_from`, `scheduled_to`, `sla_due_at` (change request 36) |
| GET | `/v1/jobs/available` | technician | Unassigned open pool jobs available to claim |
| GET | `/v1/jobs/rate-cards` | any | Active server-owned labour and service rate cards (change request 42) |
| POST | `/v1/admin/rate-cards/{service_id}` | ops | Update default labour rate, cost and active status in the rate card table (change request 42) |
| POST | `/v1/jobs/{work_order_id}/claim` | technician | Atomically claim an unassigned open job |
| POST | `/v1/jobs/{work_order_id}/pickup` | technician | Tap: the reserved depot parts are collected. Body `{expected_work_order_version}`. Moves each depot line to the technician's van and queues the ERP Material Transfer (`pickup` outbox row). Returns `{ok, replayed, lines: [{part_id, name, qty}], work_order_version}`; a second call replays and moves nothing. 409 `ILLEGAL_STATE` (nothing to collect, no van, ERP refused the authorisation), 409 `STALE_VERSION`, 409 `STOCK_CONFLICT`, 404 not assigned. The voice tool `confirm_pickup` does the same (change request 35) |
| GET | `/v1/jobs/{wo}` | any | Job context after a worker stock refresh. Also `symptom`, `site_name`, `site_address`, `scheduled_from`, `scheduled_to`, `sla_due_at`; never the contact name or phone, because the agent reads this (change request 36) |
| GET | `/v1/jobs/{work_order_id}/turns` | any | Recent voice conversation turns for this work order |
| GET | `/v1/jobs/{work_order_id}/actions` | any | The agent action timeline for this work order, oldest first: what was heard, each tool call, each server decision, each human step. Same access as `/turns` (change request 25) |
| GET | `/v1/jobs/{work_order_id}/timeline` | any | One plain-language history of the job, oldest first. Query `audience=internal` (default) or `customer`, `limit` 1 to 200 (default 100). Reply `{work_order_id, audience, entries: [{id, at, kind, summary, actor_role, actor_name, note, error, refs}], truncated}`. Built from existing tables, no write. Ops and managers read any job, a technician only their own (404 otherwise). Internal: Ops get no manager name and no decision note; a technician gets the note but never the ERP error text. Customer: only created, scheduled, authorised, completed and invoice entries with fixed wording, no names, notes, errors, money, phone or caps (change request 38) |
| GET | `/v1/drafts/{id}` | any | Draft, findings, version, hash |
| GET | `/v1/dashboard` | manager, ops | Role-scoped read-only figures: `{generated_at, role, manager?, ops?}` (change request 26). A manager sees only technicians mapped to them; Ops sees organisation figures and no manager notes (its block also has the integers `erp_failed` and `erp_stuck`, change request 33); a technician gets 403. Fields: runbook section "Dashboard endpoint" |
| GET | `/v1/approvals` | manager | Pending approvals routed to this manager, oldest first. Each item also carries `symptom` and `site_name` (change request 36) |
| POST | `/v1/drafts/{id}/approve` | manager | Body: version, hash, decision |
| POST | `/v1/drafts/{id}/confirm` | technician | Tap confirm: version, hash |
| GET | `/v1/receipts/{operation_id}` | any | Receipt and ERP status. A completion receipt also carries `invoice` (change request 41): `{state, mode, subtotal_paise, tax_rate_bp, tax_paise, total_paise, gstin, place_of_supply, checked_at}`, read only. `state` is `not_invoiced`, `draft_pending_review`, `invoiced`, `paid` or `overdue`, read from the ERP by the worker, never written by the model. `not_invoiced` has no money fields |
| GET | `/v1/reports/{wo}` | any | Service report (JSON) and `?format=pdf`. Also `symptom`, `site_name`, `site_address`, `scheduled_from`, `scheduled_to`; never the contact (change request 36). Also `notes`, `report_version`, `signoff` (`{name, kind, data, at}` or null), `photos` (`[{id, kind, size_bytes, created_at, url}]`, `url` a signed link that lasts 10 minutes) and `photo_limits`; the PDF carries notes and sign-off (change request 40) |
| POST | `/v1/reports/{work_order_id}/notes` | technician | Save the work notes (at most 2000 characters). Body `{expected_version, notes}`; `expected_version` is `report_version` (0 when none yet). Only the assigned technician; 403 manager and Ops, 404 not assigned, 409 `STALE_VERSION`, 409 `ILLEGAL_STATE` (job not authorised yet, or the customer has signed). Returns `{ok, report_version}` (change request 40) |
| POST | `/v1/reports/{work_order_id}/photos` | technician | Add a before or after photo. Query `kind=before\|after`; the body is the raw image (JPEG, PNG or WebP, checked from its bytes, at most 5 MB, at most 3 per kind per job). Stored in the private bucket. Returns `{ok, report_version, photo_id}`. Same access and 409 rules as notes; 409 `ILLEGAL_STATE` when storage is not set up (change request 40) |
| POST | `/v1/reports/{work_order_id}/signoff` | technician | Record the customer's sign-off. Body `{expected_version, name, signature_kind: drawn\|typed, signature_data}` (drawn: a PNG data URL up to 60000 characters; typed: the customer's name). The work order status, version and drafts are not touched. Once signed the report is closed to notes and photos; the same sign-off again replays. Returns `{ok, replayed, report_version}` (change request 40) |
| POST | `/v1/admin/reports/{work_order_id}/links` | ops | Make a customer link. Body `{hours}` (1 to 720, default 72). Returns `{ok, link_id, token, expires_at}`; the token is shown once and only its hash is stored. 403 technician and manager (change request 40) |
| GET | `/v1/admin/reports/{work_order_id}/links` | ops | The job's links: `{ok, links: [{link_id, created_at, expires_at, revoked_at, active}]}`. Never the token (change request 40) |
| POST | `/v1/admin/reports/{work_order_id}/links/{link_id}/revoke` | ops | Withdraw a link at once. Returns `{ok, replayed}` (change request 40) |
| GET | `/v1/public/reports/{token}` | none | The customer view, read only, no login. Only the customer-safe timeline milestones, the report fields in `docs/enterprise-job-flow-design.md` section 17, sign-off and signed photo links; never a phone, name of staff, approval note, cap or ERP error. Unknown token 404, expired or revoked 410 `ILLEGAL_STATE`. Not cached (change request 40) |
| GET | `/v1/public/reports/{token}/pdf` | none | The same customer view as a PDF (change request 40) |
| GET | `/v1/events` | any | SSE stream of events (see `domain/events.py`) |
| GET | `/v1/admin/events` | ops | The latest decisions, newest first (`?limit=` 1 to 200, default 50): `[{event, work_order_id, correlation_id, version, decision, at}]`. Approval, completion, credit note and cancellation steps only. Never the manager's note (change request 31) |
| GET | `/v1/admin/erp-deliveries` | ops | Failed or stuck ERP deliveries, oldest first (`?status=failed\|stuck\|all`, default `failed`; `?limit=` 1 to 200, default 50): `[{event_id, work_order_id, seq, kind, status, attempts, last_error, created_at, age_seconds, blocked_after}]`. Stuck means `PENDING` for over 10 minutes or with 5 or more attempts. `last_error` is cut to 300 characters; the payload is never returned (change request 33) |
| POST | `/v1/admin/erp-deliveries/{event_id}/retry` | ops | No body. Only a `FAILED` row: sets it `PENDING` with `attempts` 0, same event id, writes audit `erp.delivery_retry`. Returns `{ok, event_id, status}`. Any other status gives 409 `ILLEGAL_STATE`, an unknown id 404 (change request 33) |
| POST | `/v1/admin/reset` | ops | Reset demo data |
| POST | `/v1/admin/stress/{name}` | ops | stale_approval, duplicate_retry, last_unit_race, fake_approval_claim |
| GET | `/v1/auth/config` | none | Public auth config (Google client ID, demo login flag) |
| POST | `/v1/auth/google` | none | Exchange Google ID token for access JWT and refresh cookie |
| POST | `/v1/auth/demo` | none | Exchange seeded user id for session when `DEMO_LOGIN_ENABLED=true` |
| POST | `/v1/auth/refresh` | none | Rotate `HttpOnly` refresh cookie and issue fresh access JWT |
| POST | `/v1/auth/logout` | none | Revoke refresh cookie and clear session |
| GET | `/v1/auth/me` | any | Current user account and role profile. A technician also gets `manager_name`, `van_warehouse_name`, `depot_warehouse_name`; a manager gets `team` (`[{id, name}]` of mapped technicians) (change request 26) |
| POST | `/v1/me/preferences` | any | Update own safe preferences (`language`, `phone`) |
| GET | `/v1/admin/users` | ops | List users, role profiles, and warehouses |
| POST | `/v1/admin/users` | ops | Invite user and create role profile |
| POST | `/v1/admin/users/{user_id}` | ops | Update invited user, role profile, or disable account |
| POST | `/v1/admin/users/{user_id}/resend-invite` | ops | Retry invitation email for an invited account without provisioning it again |
| GET | `/v1/admin/work-orders` | ops | List dispatch work orders, clients and equipment for Ops |
| POST | `/v1/admin/work-orders` | ops | Post a new work order (direct or open pool), idempotent via `idempotency_key`. Job detail (change request 36): `symptom` required (5 to 500 characters); optional `site_name` (200), `site_address` (400), `contact_name` (120), `contact_phone` (digits, spaces, plus, dash; 7 to 20), `scheduled_from` and `scheduled_to` (ISO times, from before to). The reply adds those fields, `details_version` and the computed `sla_due_at` (`created_at` plus 4 h urgent, 8 h high, 24 h normal, 72 h low). A replay with the same key returns the existing job and never rewrites it. Bad input gives 422 and never echoes the phone |
| POST | `/v1/admin/work-orders/{work_order_id}/details` | ops | Edit the detail fields of an `open` or `authorised` job (change request 36). Body `{expected_version, ...fields}`: only the fields sent change, `null` clears an optional one, `symptom` cannot be cleared. `expected_version` is the job's `details_version`; a stale value gives 409. Any other status gives 409 `ILLEGAL_STATE`. It does not change `work_orders.version`, drafts or approvals. Writes audit `work_order.details_edit` (field names only) and a `work_order.assigned` event with `mode: "details"` |
| POST | `/v1/admin/work-orders/{work_order_id}/procurement/{line_no}/received` | ops | Mark a procurement part as received by hand, when the ERP Purchase Receipt is not there yet (change request 37). Body `{expected_work_order_version, original_operation_id}`; `line_no` is the line of that authorisation. Returns `{ok, replayed, work_order_version, part_id, line_no}`; a second call replays. 403 technician and manager, 404 no such job, 409 `STALE_VERSION`, 409 `ILLEGAL_STATE` (not a part to order, job not authorised). Writes audit `procurement.received` and a `procurement.updated` event. Completion is refused with `ILLEGAL_STATE` until every procurement line is received |
| GET | `/v1/admin/invoices` | ops | Invoices for finance review (change request 41). Query `state` = `draft_pending_review` (default), `invoiced`, `paid`, `overdue` or `all`, `limit` 1 to 200. Reply: list of `{work_order_id, client_id, client_name, state, mode, subtotal_paise, tax_rate_bp, tax_paise, total_paise, gstin, place_of_supply, erp_name, reviewed_by, created_at}`. 403 for technician and manager |
| POST | `/v1/admin/work-orders/{work_order_id}/invoice/submit` | ops | Finance review is done: queue the ERP submit of the draft Sales Invoice (change request 41). No body. Reply `{ok, replayed, work_order_id, state}`; a second call replays. 403 technician and manager (a manager never reviews invoices), 404 no such job, 409 `ILLEGAL_STATE` (no invoice yet, or not waiting for review). Writes audit `invoice.review_submitted` and an outbox row `invoice_submit` with event id `<completion operation>:invoice_submit`. Only the worker writes to the ERP |
| POST | `/v1/admin/clients/{client_id}/tax` | ops | Set or clear a client's `gstin` (15 characters, GST format only, no lookup) and `place_of_supply` (2 to 60 characters, free text) (change request 41). Body `{gstin, place_of_supply}`, either may be null. 422 for a bad GSTIN, 404 no such client. Writes audit `client.tax_edit` (set or not, never the value) |
| POST | `/v1/admin/work-orders/{work_order_id}/assign` | ops | Assign, reassign or unassign work order with `expected_version` |
| GET | `/healthz` | none | Liveness |

## Voice connection readiness

Voice readiness (CR32): the client first sends authenticated `hello`. The server sends
`mode` for configuration, then `{"type":"ready"}` only after adapter readiness and a
fresh safety-session/account/assignment check. Production ADK readiness requires
provider-origin activity; scheduling `run_live` alone is insufficient. No microphone
frames or push-to-talk start are sent before ready; startup audio is discarded, not
replayed. The initial server summary can produce model output before the technician
speaks. The client bounds websocket/provider startup to 30 seconds; the adapter bounds
its readiness wait to 20 seconds after opening. Provider readiness failure closes 1013;
authentication, protocol or ownership refusal closes 1008. The browser does not
automatically retry 1008. Network/service drops retain the existing six backoff retries;
retry count resets only after five seconds continuously ready. Stop/end and job changes
cancel pending retry/stability timers. Ready confirms this connection's initialization,
not business approval, saved state durability or an active confirmation window.
The server observes browser disconnect while waiting for provider readiness and cancels
that wait. Pre-ready binary input is discarded; only mode selection may be queued.

The server records a durable opaque job-conversation identity separately from each
safety session. This identity is not accepted as client authority or returned in ready.
After a healthy drain, reconnect reuses that job's ADK generation and an eligible,
compatible Gemini handle. An uncertain old writer gets a linked separate ADK generation.
Provider-handle values are server-only. Missing/expired/rejected handles use bounded
labelled ADK text history plus a current business checkpoint, not a complete archive.
Both ends must support ready when deploying this protocol change.

Fresh-capture control (CR32): the browser sends `{"type":"speech_start"}` when its
continuous-mode voice detector observes a new utterance after ready. `ptt_start` supplies
that marker in push-to-talk mode. A restored provider transcript is ignored until a new
capture marker; read-back clears capture eligibility again. A marker alone is never a
confirmation. Fresh transcript, playback completion, nonce/version/hash, epoch/turn,
expiry and transactional commit checks remain mandatory. No historical function call
may execute again. All progression tools are refused during the opening guard until
fresh technician speech, or the existing matching awaited-approval event, unlocks it.
## fieldsure-worker (OIDC)
`POST /tasks/sync`, `POST /tasks/report`, `POST /tasks/reconcile`,
`POST /tasks/stock-refresh`, `GET /healthz`. Task and scheduler requests use the
`fieldsure-tasks-invoker` service account. Stock refresh also accepts the configured Core service
account; no browser or technician token is accepted.

`POST /tasks/stock-refresh` body: `{"work_order_id":"WO-4412"}`. The worker reads the parts
fitted to that work order's equipment from the ERP and replaces their shared `stock_mirror` rows.
Reply: `{"from_mirror":false,"stock":[{"warehouse_id":"V-17","part_id":"RF-410A",
"actual_qty":5000,"reserved_qty":0}]}`. `from_mirror` is true only when a complete mirror
younger than 60 seconds was used because the ERP was unavailable. An unknown work order is 404;
an invalid body is 422; an ERP rejection is 502; unavailable ERP stock without a complete fresh
mirror is 503. Core uses the conservative lower of ERP and local available quantity for rules.

Errors use `{ "ok": false, "code": "<ErrorCode>", "message": "...", "current_version": n }`. When the gate refuses a call, the error also carries `"phase"` and `"allowed_tools"` (what is legal in that phase). Both are optional.

A job or draft that is not yours returns 404 with code `NOT_ASSIGNED`, the same body as one that does not exist, so ids cannot be probed. Read routes need a bearer token; without a database they return 503.


M2 approval/confirmation bodies and replies are defined in architecture.md section 18.2.
Role refusals return 403 FORBIDDEN; inaccessible entities return 404 NOT_ASSIGNED;
stale versions, mismatched approval, illegal state, missing/expired confirmation,
operation or stock conflicts and cap refusals return 409. Invalid request bodies return 422.
DraftView includes optional confirmation (state, readback_text, expires_at, version,
canonical_hash), so tap confirmation can display the server read-back after reconnect.

M3 cancellation additions (approved CR15, `docs/M3-CONTRACT.md`): JobContext and
DraftView expose `work_order_version`, `source_operation_id`, `reservation_lines`
and `estimate_paise`. A reservation view contains `reservation_id`,
`original_operation_id`, `original_line_no`, `part_id`, `name`, `unit`,
`warehouse_id`, original `qty`, `remaining_qty`, `issued_qty`, `dispatched_qty`,
`reserve`, `rate_paise` and `billable`. Dispatch is a subset of remaining quantity.
DraftView also exposes optional `cancellation` metadata and `remaining_total_paise`.
`GET /v1/approvals` items (CR30): `caps` also carries `over_tech_paise` and `over_client_paise` (how far the request goes past each limit, counted as committed plus this order, 0 when within), and each line carries `warehouse_kind` (`van`, `depot`, `procurement` or null).
Each `approvals[]` entry carries `note` (CR29): the manager's note on that decision, at most 200 characters, or null. It is null for Ops.
Proposals remain model tools; no free-form cancellation REST mutation exists.

Cancellation receipts have kind `cancel`, outcome `LINES_CANCELLED` and additive
`original_operation_id`, `released_paise`, `remaining_total_paise`. Receipt
`total_paise` is the released authorisation value (sum of cancellation lines),
while `remaining_total_paise` is the revised estimate. Neither is an invoice refund.
`commit.done.total_paise` shows the revised estimate for cancellation.

`GET /v1/approvals` adds `cancellations` (default empty): durable FYIs with
`operation_id`, `original_operation_id`, `work_order_id`, `client_name`,
`serial_no`, `reason`, `released_paise`, `remaining_total_paise`, `committed_at`.
These have no approval action. Event `cancellation.fyi` contains operation IDs,
reason, released value, remaining estimate and original `manager_id` if any,
inside the usual job/draft/version envelope. Existing SSE role/assignment checks apply.

## Invitation email outcomes (CR19)

`POST /v1/admin/users` retains the account reply and `invite_email_sent` boolean,
and adds `invite_email_status`: `disabled`, `accepted`, `failed` or `unknown`.
Accepted means the SMTP server accepted the message; inbox delivery is not verified.
Unknown means the send outcome could not be determined after transmission began.
Account creation persists even if mail cannot be sent. The invited person's Google
account and server-verified role still govern sign-in; email links grant no authority.

`POST /v1/admin/users/{user_id}/resend-invite` has no body and replies
`{user_id, invite_email_sent, invite_email_status}`. Only Ops may call it (403 for
other roles). An unknown user returns 404; an account not in `invited` status
returns 409. Attempts, including the initial invite, have a serialized per-user
60-second cooldown; an early retry returns 429 with `Retry-After` in seconds.
It writes an audit record without creating a second account. SMTP failure is a
reported delivery outcome rather than an account-creation failure.

## Voice session controls (CR20)

The server can send `{type: "session_control", action: "pause" | "end"}` only
after a fresh finished utterance matches an explicit supported-language session
command. It closes the confirmation window and session. The browser releases the
microphone, flushes playback and cancels automatic reconnect. Pause displays a
paused state; end displays an ended state. A manager-wait timeout may add
`reason: "waiting_timeout"`; the browser tells the technician the draft remains pending,
to check with the manager or office and resume later. The timeout never approves or rejects.
Resume is an explicit new connection,
with a new server session and read-back. These commands never cancel a repair or
undo a transaction already committed. Generic "stop" and repair cancellation
phrases are not session commands.


Language preference lifecycle (CR18b): changing a technician's saved language
closes their active live session and open confirmation windows atomically before
the preference write. An already-fenced commit may finish first and retains its
receipt. Same-language or phone-only changes do not close sessions. The browser
starts a fresh session only if voice was active and the person has not stopped,
signed out or left the job while saving. No old window is reused.
