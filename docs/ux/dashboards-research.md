# Manager, Ops and profile screens: review and enterprise proposal

Date: 5 Dec 2026. Written against `main` at `8e5c899`. Method: read `AGENTS.md`, `HANDOVER.md`, `architecture.md`, `api.md`, `docs/ux/` and `docs/strategy/`; read the web code (`App.tsx`, `Manager.tsx`, `Ops.tsx`, `OpsTeamPanel.tsx`, `OpsDispatchPanel.tsx`, `UserMenu.tsx`, `MenuSheet.tsx`, `Tech.tsx`) and the server routes behind them; ran Core and the web app locally on a private database (`dash_research`, seeded with `services.core.db.seed`, demo login, port 8047 and 5247); took screenshots at 375x812 and 1280x800 (`dashboards-research/current/`); called the API as each role with curl. Product examples were looked up on 5 Dec 2026; each has a source link in section 6. No `apps/web` code and no frozen file was changed. Nothing was deployed or seeded on staging.

Mockups (static HTML, synthetic data, open in a browser): [manager](dashboards-research/manager.html), [ops](dashboards-research/ops.html), [profile](dashboards-research/profile.html). Previews: `dashboards-research/mock-*.png`. Seed spec: [dashboards-seed-spec.md](dashboards-seed-spec.md).

## 1. Answers in short

1. **Why profiles show no data.** The data exists and the API returns it, but no screen draws it. Manager and Ops have no profile page at all: the name menu shows the name, a role badge and Sign out. The technician menu adds one language line and a settings sheet (language, mic, sound). Fields such as employee code, territory, van, depot, limit, region, manager, phone and last sign-in are returned by `GET /v1/auth/me` and never rendered. A second, smaller cause is the seed: phone is null for every user and the manager's approval limit is null.
2. **Why the dashboards look empty.** Three causes. (a) The screens show one thing each: the manager shows a queue of requests, Ops shows a live event list. Both are empty until something happens in front of you. (b) The Ops timeline is built only from live events received since the page opened, so a refresh empties it, and Postgres already holds the history. (c) The seed has 1 client, 2 technicians, 1 manager, 3 work orders and 1 repair-history row, so every count is 0 or 1. There are no aggregate numbers anywhere, although every number a manager or an Ops lead needs can be computed from tables we already have.
3. **A defect found on the way.** The server sends the exact repeat-repair evidence ("PT-01 was replaced on WO-4301, 19 days ago") but the manager card shows a fixed sentence, "This part was replaced recently", and drops the work order and the days. The manager also sees "T-17" instead of Ravi and raw ids "DEPOT-MADHAPUR" and "V-17" instead of warehouse names. This is the most valuable fix per hour in this document (section 7, task W1).
4. **Top five proposals**, ranked in section 7: show the server's evidence on the approval card and use names; add one read-only `GET /v1/dashboard` that returns role-scoped numbers; a profile sheet for every role; an explainable risk score built from rules R06, R08 and R05; a richer demo seed that is separate from the test seed.

## 2. Profile diagnosis, with evidence

### 2.1 The path of each field

| Field | Seed (`services/core/db/seed.py`) | Table and column | Returned by `GET /v1/auth/me` | Shown in the UI today |
|---|---|---|---|---|
| Name | all four users | `users.name` | yes | yes (menu) |
| Role | all | `users.role` | yes | yes (badge) |
| Email | all four | `users.email` | yes | no |
| Phone | **never set** (no `phone` key in `USERS`) | `users.phone` | yes, `null` | no. `useSessionRefresh.ts` even resends it on refresh, but no screen shows or edits it |
| Status | `active` | `users.status` | yes | no |
| Language | per user | `technician_profiles.preferred_language`, else `users.language` | yes | technician only (menu line and sheet) |
| Employee code | T-17 `EMP-17`, T-22 `EMP-22` | `technician_profiles.employee_code` | yes (technician) | no |
| Territory | Madhapur, Gachibowli | `technician_profiles.territory` | yes (technician) | no |
| Manager | `M-03` for both | `technician_profiles.manager_id` | yes, **as an id only** | no |
| Van | T-17 `V-17`; T-22 **none** | `technician_profiles.van_warehouse_id` | yes, **id only** | no |
| Depot | `DEPOT-MADHAPUR` | `technician_profiles.depot_warehouse_id` | yes, **id only** | no |
| Limit per visit | 300000 paise | `technician_profiles.default_tech_cap_paise` | yes | no |
| Approval limit | **null** (no limit) | `manager_profiles.approval_limit_paise` | yes, `null` | no |
| Region | Hyderabad | `manager_profiles.region` | yes (manager) | no |
| Email alerts | true | `manager_profiles.notify_email` | yes | no, and **nothing sends mail to managers**, so the flag is inert |
| Created, last sign-in | set by login | `users.created_at`, `users.last_login_at` | yes | no |
| Ops profile | n/a | **no table**; Ops has only a `users` row | name, role, email only | no |

Evidence (curl as Ravi, Priya and Ops Desk against the local stack): `/v1/auth/me` for Priya returns `"region":"Hyderabad","notify_email":true,"approval_limit_paise":null,"phone":null`; for Ravi it returns `employee_code`, `territory`, `van_warehouse_id`, `depot_warehouse_id`, `default_tech_cap_paise`, `manager_id`. Screenshots `current/empty-M-03-d-menu.png` (manager menu: name, MANAGER badge, Sign out) and `current/busy-T-17-m-settings.png` (technician sheet: language, mic, switches, no account data).

Code evidence: `App.tsx` renders `<UserMenu name roleLabel onSignOut />` for manager and Ops, without `languageLabel` and without `onSettings`. `UserMenu.tsx` draws only name, role badge, the optional language line and the optional Settings item. `Tech.tsx` passes the language line and a `MenuSheet` that holds only language, mic mode and four switches. `grep phone apps/web/src` finds the field only in the API type and the session refresh.

### 2.2 Which fields exist, are never filled, or are not returned

- **Exist and returned, never drawn:** email, status, employee code, territory, limit per visit, approval limit, region, email alerts, created, last sign-in, manager id, warehouse ids.
- **Never filled by the seed:** phone (all users), approval limit (Priya), van for Suresh, any Ops detail. On staging the same seed is used, so the profile would be sparse there too.
- **Not returned by the API:** the manager's name and the warehouse names (a technician cannot call `GET /v1/admin/users`, which is Ops only and is where names come from today), any activity figure (jobs, authorised value), the technician list of a manager, and any Ops profile data (no table).

### 2.3 Fix decision

The bug is in the web layer, which this task must not edit, and the server returns everything the UI could show. The seed lacks a phone and a limit, but filling them would not make a screen show data, so I did **not** change `services/core` or the seed. The exact change:

1. **Web (task P1, no API change):** a profile sheet for all three roles, opened from the name menu, reading `GET /v1/auth/me`. Layout in [profile.html](dashboards-research/profile.html). Empty fields say "Not added" with an Add action for phone (the call `POST /v1/me/preferences {phone}` exists).
2. **Core, additive fields on `/v1/auth/me` (task P2):** `manager_name`, `van_warehouse_name`, `depot_warehouse_name`, and for a manager `team` (id and name of mapped technicians). The reply of `/v1/auth/me` is described only in words in `docs/api.md` (frozen), so this needs a short change request first. Suggested text for `docs/change-requests.md` (do not apply until the owner approves):

   > **CR (next free number). Profile names on `/v1/auth/me` (docs/api.md).** What: add optional `manager_name`, `van_warehouse_name`, `depot_warehouse_name` to the account reply and `team: [{id, name}]` for managers. Why: the profile page cannot show a manager or a van by id. Risk: low, additive, read only, no schema change. Tests: reply for a technician with and without a van, a manager's team contains only mapped technicians, an Ops reply has none of these fields.
3. **Seed (spec only, section 4 of the seed spec):** phones, a manager limit, a second manager, an Ops scope text.
4. **Not in scope here:** an Ops profile table. Ops needs no stored profile; show fixed role text ("Can do / Cannot do").

## 3. What each screen shows today

Screenshots are in `dashboards-research/current/`.

### 3.1 Manager (`/manager`)

| Zone | Shows | Data source | Gap |
|---|---|---|---|
| Header | Brand, "Approvals" tab, name menu | `UserMenu` | No region, limit, team |
| Queue | "Needs your OK (n)", one row per request: work order, client, amount, minutes waiting | `GET /v1/approvals` | Sorted by age only; no risk order; no age bands |
| Card, why | Fixed sentence per code | `reasons[]` mapped by `managerReason` | Evidence dropped (work order, days). Heading reads "Why you?" |
| Card, what | Lines, source, "covered" or amount, total, cap bar, two limits | `lines`, `caps` | Raw ids for source; `caps.committed_paise` is returned but not shown; no value for covered lines |
| Decision | Note, Reject, Approve, safety line, Details (version, short hash) | `POST /v1/drafts/{id}/approve` | No structured reject reason (CR needed, item M-3 in `implementation-plan.md`) |
| FYI | Cancellations fold | `cancellations[]` | Never shows decided history |
| Missing | Anything about the manager's own work today | none | No decided count, latency, spend, team, repeat watchlist |

Observed at 375 px: the sticky decision bar covers the second cap line ("Client's limit") on first view (`busy-M-03-m-home.png`). A first-time or idle manager sees a heading, one sentence and a tick: `empty-M-03-d-home.png`.

### 3.2 Ops (`/ops`)

| Tab | Shows | Source | Gap |
|---|---|---|---|
| Live | "What is happening" event table (time, sentence, work order, trace id), filter and search | SSE `GET /v1/events`, kept in React state only | Empty after every page load; no history; no totals |
| Live | "Job and draft": job list with one status chip each; selecting a job opens context and draft cards, receipt, report button | `GET /v1/jobs` and draft routes | No filter, no ages, no sync column |
| Live | Fold "Demo and safety checks": four stress buttons, reset demo | `POST /v1/admin/stress/*` | Results are not stored |
| Dispatch | Open pool, assigned jobs table, Post work order, Reassign | `GET /v1/admin/work-orders` | No age, no filters, no counts |
| Team | Users table with role filters, reporting teams, invite form | `GET /v1/admin/users` | No sign-in state, no activity |
| Missing | Any figure: jobs by state, waiting on a manager and for how long, ERP sync, voice health, stock, repeats, cancellations, audit trail | tables exist, no route | Whole dashboard layer |

Ops also receives the approval events on its stream and can read any draft (`READ_ALL_ROLES` in `domain/vocab.py` is `{manager, ops}`). The queue and the decision are isolated (Ops gets 403 on `GET /v1/approvals`; verified), but the event sentences and the draft card carry approval state. Section 5 asks the owner to decide how much of that Ops should see.

### 3.3 What a fresh database holds

`GET /v1/approvals` is empty until a technician finishes a draft and requests approval, so before a live call there is nothing to see. Audit rows after seed: 0. Outbox rows: 0. Live sessions: 0.

## 4. Dashboards: what people decide in ten seconds, and the widgets

### 4.1 Manager, first ten seconds

1. Is anything waiting, and for how long? 2. What is the riskiest item? 3. Am I the bottleneck (my median time)? 4. How much have I authorised against my limit? 5. Is a technician stuck?

### 4.2 Ops lead, first ten seconds

1. Is anything stuck or broken (waiting too long, ERP sync failing, voice dropping)? 2. Who is doing what? 3. Is work queueing unclaimed? 4. Can stock serve tomorrow? 5. Can I prove what happened (audit)?

### 4.3 Widget table

"Exists" means a route returns it today. "NEW" means it comes from the one proposed read-only endpoint `GET /v1/dashboard` (role scoped: a manager gets manager figures for technicians mapped to them, Ops gets organisation figures, a technician gets 403). Queries are described over existing tables; in code they are SQLAlchemy Core in `services/core/db/repo/`, as the rules require.

| ID | Screen | Widget | Decision it helps | Query or source | Status |
|---|---|---|---|---|---|
| M1 | Manager | Waiting for you, count | Do I act now | `GET /v1/approvals` item count | Exists |
| M2 | Manager | Oldest request age, and age bands (under 5, 5 to 15, over 15 min) | Am I late | `requested_at` per item | Exists |
| M3 | Manager | Decided today (approved, rejected) | Workload | `approvals` where `manager_id = me` and `decided_at >= today`, group by `decision` | NEW |
| M4 | Manager | Median time to decide, 7 days | Am I the bottleneck | `approvals.decided_at` minus `audit_log` `approval.requested` for the same draft and version (same join as the analytics view `approval_latency`) | NEW |
| M5 | Manager | Authorised this week vs my limit | Spend control | sum of `operation_lines` (billable, qty times price) for operations whose draft I approved; limit from `manager_profiles.approval_limit_paise` (null means "no limit set") | NEW |
| M6 | Manager | Risk score per queue row | Which first | computed from `reasons[]`, `lines`, `caps` (section 5.1) | Exists data, NEW field on `/v1/approvals` or computed in the web |
| M7 | Manager | My team today: technician, state, open jobs, value waiting | Is someone stuck | `technician_profiles.manager_id = me`; state from `live_sessions` (`closed_at` null); open jobs from `work_orders`; value from open drafts | NEW |
| M8 | Manager | Repeat repairs to watch, 90 days, for my technicians' clients | Pattern, not one job | `operations` join `operation_lines` join `work_orders` by serial and part, count over 1 (analytics view `repeat_repairs` with a 90 day filter) | NEW |
| M9 | Manager | Decided history, last 20, with note | Look back, defend a decision | `approvals` plus the `approval.decided` audit detail (`reason` is the note) | NEW |
| M10 | Manager | Cancellations FYI | Revised estimates | `cancellation_fyis` | Exists |
| O1 | Ops | Jobs by state (open, drafting, waiting on a manager, waiting for confirm, authorised, completion review, completed, cancelled) | Where is work | `work_orders.status` joined to the open draft's `drafts.status` | NEW |
| O2 | Ops | Waiting on a manager: count and oldest age | Chase | `drafts.status = awaiting_approval`, age from the `approval.requested` audit row. Count and age only (section 5.2) | NEW |
| O3 | Ops | ERP sync: pending, failed, oldest pending age, last synced | Is the ERP behind | `outbox.status`, `created_at`, `synced_at`, `attempts`, `last_error` | NEW |
| O4 | Ops | Voice sessions open, reconnects today, sessions per hour | Is voice healthy | `live_sessions` (`closed_at` null, `epoch` above 1; confirm epoch meaning when building) | NEW |
| O5 | Ops | Open pool: count and oldest age | Dispatch | `work_orders.assigned_to is null` and `status = open` | Exists (`/v1/admin/work-orders`) |
| O6 | Ops | Technicians now: state, jobs, last activity | Who is where | `live_sessions`, `work_orders`, latest `audit_log` or `work_order_turns` per actor | NEW |
| O7 | Ops | Stock that cannot serve a request | Reorder | `inventory.on_hand - reserved` below `parts.max_qty`, by part and warehouse. Honest label: not a reorder level, none is stored | NEW |
| O8 | Ops | Repeat repairs, 90 days | Quality | as M8 across all clients | NEW |
| O9 | Ops | Cancellations and compensations, 7 days | Customer friction | `cancellation_fyis` (count, `released_paise`), `credit_notes` | NEW |
| O10 | Ops | Authorised value by client, month | Exposure against caps | `operation_lines` billable, grouped by client; `clients.preapproval_cap_paise` is per visit, label it so | NEW |
| O11 | Ops | Team health: invited and not signed in, disabled, last sign-in | Onboarding | `users.status`, `last_login_at` | Exists (`/v1/admin/users`) |
| O12 | Ops | Audit trail with filters and CSV export | Prove it | `audit_log` (correlation id, actor, action, detail, at) | NEW route (section 5.5) |
| O13 | Ops | Safety checks, last result per check | Show the claims | store the last stress result per check | NEW (small table or keep in `audit_log` with action `stress.run`) |
| O14 | Ops | Cost per workflow | Unit economics | `usage_meter` | **Do not show.** Nothing writes it; say "not measured" (`claims.md`) |

What is **not** available and must not be faked: cost per workflow, noise performance, first-audio latency as a dashboard number (no telemetry stored; `latency.sample` is an event name only), live ERP on staging, any load figure.

`GET /v1/dashboard` shape (proposal, read only, additive, needs one entry in `docs/api.md` through a change request): `{ generated_at, role, manager?: {decided_today, median_decide_seconds_7d, authorised_week_paise, limit_paise, team[], repeats[], history[]}, ops?: {jobs_by_state, waiting_on_manager: {count, oldest_seconds}, erp: {pending, failed, oldest_pending_seconds}, voice: {open, reconnects_today}, pool, technicians[], stock_risk[], repeats[], cancellations_7d, value_by_client[], team_health} }`. Every list is capped (20 rows). Money is integer paise. A technician gets 403. An Ops call never returns a manager's decision note or the manager's amounts per request.

## 5. Modal cards, scoring, fading, enterprise expectations

### 5.1 Explainable risk score (never a black box)

Purpose: order the queue and explain "why you". It never approves, blocks or changes a rule; the rules and the server still decide. It is computed on the server from the same findings the card already shows, so it adds no model call.

| Factor | Rule | Points | Text shown (en) |
|---|---|---|---|
| Same part on the same unit within 90 days | R06 | 30 for the first earlier repair, plus 10 for each further one (max 20), plus 10 if the last one was within 30 days | "Same part replaced {days} days ago on {work_order}" |
| Charge over the technician's limit | R08 | 15, plus up to 20 scaled by how far over (100 percent over or more is the full 20) | "{amount} is over {name}'s {limit} limit ({pct} over)" |
| Coverage unknown | R05 | 25 | "Coverage for {part} needs your review" |
| Charge close to the client limit (80 percent or more) | R09 | 10 (a charge over the limit is blocked and never reaches the manager) | "Uses {pct} of the client's {limit} limit" |
| Part comes from procurement (2 days) | R07 | 5 | "Part is not in stock nearby" |
| Order changed after it was sent | version | 5 per change (max 10) | "Changed {n} times since it was sent" |
| Covered by contract, stock fine | R04, R07 | 0, still listed | "{part} is covered by contract {id}" |

Bands: 0 to 24 Low, 25 to 59 Medium, 60 and above High. The hero job scores 40 (R06 within 30 days) plus 35 (R08, 113 percent over) = 75, High. A plain over-limit job with no repeat scores 35, Medium.

Rules for the score:
- Every point is listed on the card with its rule id. A "How is this scored?" disclosure prints this table. Weights live in one constant in `services/core/domain/` with tests (a positive test per factor, and a negative test: no factor, score 0; a blocked finding is never scored).
- No "confidence" number. The server has no model confidence, and the model decides nothing, so a number would invent precision. If the owner wants a trust cue, show the evidence checks instead: "Price from database", "Coverage from contract", "Stock checked now".
- The score is not part of the draft hash and cannot change an approval.
- Words, not colour alone: "High" with an icon; the colour tokens already exist.

### 5.2 Modal cards

| Card | Opens from | Contains | Notes |
|---|---|---|---|
| Approval card (exists, reorganised) | Queue row | Who (name, employee code), score and "Why you" lines with evidence, repair history, money bar with `committed_paise`, source names, decision bar | Decision bar stays pinned and never covers content (fix the 375 px overlap) |
| Why flagged / How is this scored | Score badge | The table in 5.1 with this request's points | Static text plus the request's numbers |
| Repair history card | A "Why you" line or the unit | Earlier repairs on this serial: date, work order, part, covered or billed, technician, source | From `operations`, `operation_lines`, `work_orders`. Read only. Link to that work order's timeline |
| Timeline modal | "What the agent heard" | Rows from `work_order_turns` (technician speech as text) and the server's `audit_log` rows, in time order, with version numbers | Mockup in [manager.html](dashboards-research/manager.html). Needs `GET /v1/jobs/{wo}/timeline`, one more new route (section 7, task D5). A manager sees only their technicians' jobs; Ops sees state rows only (5.4) |
| Reject reason sheet | Reject | Fixed list (stock available elsewhere, over budget, need to see the job, repeat repair, other with note) | Needs change request M-3 (frozen `docs/api.md` body) |
| Audit export dialog | Ops audit tab | Range, work order, action, format | 5.5 |
| Profile sheet | Name menu | Role layout from [profile.html](dashboards-research/profile.html) | P1 |

### 5.3 Fading information

Rule: **fade by state change the user caused, never by time alone, and fade weight, not content.** Use the muted text token, not opacity, so contrast stays at 4.5:1 or better (`design-system.md`).

May fade:
- A decided queue item: after the manager decides, it moves to "Decided today" in muted text and stays for the day.
- A superseded card: muted, with "Replaced by version {n}" and a button to the new one. Never keep "Approved" wording on it (already done in M-1).
- Acknowledged cancellation FYIs: collapse into the fold.
- Widgets with a zero value: smaller and muted ("Nothing waiting"), still present so the layout does not jump.
- Resolved sync problems: move from "Needs attention" to history.

Must never fade or disappear:
- The waiting count and the oldest age.
- Anything blocking or failing: ERP sync failed, voice dropped, disconnected banner, a rejected request until acknowledged.
- The record that an approval was superseded, with who and when (it appears in the timeline).
- Who decided, when, with what note.
- Version and short hash in Details, and the audit rows.
- The reason a request is flagged, until the decision is made.

### 5.4 Roles and segregation of duties as interface

- Each role has its own navigation and its own home; a wrong URL redirects to the role home (already so in `App.tsx`). Keep it.
- Show the boundary as text in the profile sheet ("Can do / Cannot do") and as a short line under the Ops page title: "Ops posts and tracks work. Approvals are decided by managers."
- **Owner decision needed (recommended: option B):** Ops currently reads approval events and any draft. A) leave as is, state it plainly; B) Ops sees approval state and age (waiting, approved, superseded) but not the manager's name, note or the money split per request, enforced in the event filter (`workflows/event_access.py`) and the draft read for Ops, with a test; C) hide approval events from Ops entirely, which breaks the "Job and draft" status chips. B keeps the Ops screen useful without letting Ops read manager reasoning. B touches Core, so it is a separate task (S1).
- No "act as" or "view as" switch anywhere. The demo login chips on the sign-in screen stay out of production (`DEMO_LOGIN_ENABLED`).

### 5.5 Audit export, search and filters

- Audit tab for Ops: filters work order, action, actor (shown as name, stored as id), date range (last 24 hours, 7 days, custom). Export CSV and JSON with the same filters, including `correlation_id`, actor, action, time and detail. A manager gets a read-only "My decisions" history (M9), no export.
- Needs `GET /v1/audit` (Ops only; `audit_log` has no read route today). Retention is undecided; say so in the footer ("Kept until a retention rule is set"). Filtering by actor name needs a join to `users`; keep ids in the export and add names as a second column.
- Search: work order id, client name, serial number, technician. Filters are chips that show their state and a "Clear" action. Counts "12 of 48" (already used in the event table).
- Every list that can grow has a limit and a "Show more" control; no infinite pages.

### 5.6 Empty, loading and error states

| State | Manager copy (en) | Ops copy (en) |
|---|---|---|
| Nothing waiting | "Nothing is waiting for you. Last decision: 6 minutes ago." | "Nothing is waiting on a manager." |
| No history | "No decisions in the last 7 days." | "No activity in the last 7 days. Pick a longer range." |
| Loading | Skeleton rows with the final layout | same |
| Figures failed to load | "We could not load your figures. Requests still arrive." with Try again | "We could not load these figures. Live events still work." with Try again |
| Live link down | Existing banner, keep | "Live updates: disconnected. Figures may be old." with the generated time |
| Not allowed | "This page is for managers." and a link to the right home | "This page is for Ops." |
| Stale data | "Updated 2 min ago" under each figure block | same |

Rule: a figure that cannot be computed shows "Not measured" or "Not available", never 0.

### 5.7 Notifications

Exists: sound, vibration and page title on a new request (manager), SSE live refresh. Add, in order: (1) a visible count badge in the nav and title for Ops "needs attention" items; (2) a banner in the page when a request has waited 10 minutes ("Ravi has waited 10 minutes"), shown to the manager and, count only, to Ops; (3) email to a manager when a request arrives, using the existing `manager_profiles.notify_email` flag and the SMTP path built for invitations (the flag is stored but nothing reads it; this is a Core and Worker task with an owner decision on email content, since it must not carry amounts or hashes). Web push stays in Release 3 of `implementation-plan.md`.

### 5.8 Showing the USP in 30 seconds on stage

USP: "a voice agent that is allowed to touch money, because the model can only propose and the server holds every key" (`usp-and-pitch.md`). The dashboards should make three things visible without a speaker explaining them.

| Seconds | Screen | What the judge sees |
|---|---|---|
| 0 to 5 | Manager, queue with one High item | Score 75 with its two lines: repeat 19 days ago on WO-4301, over Ravi's limit. "Rules found this, not the model." |
| 5 to 12 | Manager approves | Decision bar; version 1 shown small under the button |
| 12 to 20 | Technician corrects 2.5 kg to 2 kg (spoken) | On the manager card: "Replaced by version 2" (muted, with the new request button). Timeline shows the approval ended and who said what |
| 20 to 26 | Ops, same moment | "Waiting on a manager 1", audit row "Approval of version 2 ended after a change", ERP chip Pending then Synced |
| 26 to 30 | Ops safety checks | Four green results, each with its one-line meaning. Say "the server decides" once |

Claim policy applies: show only what the claims file lists as seen working. The ERP chip must say "fake adapter" or "live site" truthfully; do not show a live sync on staging until the worker decision is made.

## 6. Enterprise examples, one per pattern

Looked up 5 Dec 2026. Vendor pages describe the product; I did not use the products.

| Pattern | Product and what it does | Source |
|---|---|---|
| Explainable score | Stripe Radar gives each payment a risk score (0 to 99) and a risk level (normal, elevated, highest). A "risk insights" section on the payment page explains why that score was given and lists the signals. | [Stripe risk evaluation](https://docs.stripe.com/radar/risk-evaluation), [risk insights](https://docs.stripe.com/radar/reviews/risk-insights) |
| Approval card that says why it was flagged | SAP Concur audit rules flag an expense report for the approver. The admin picks who sees each exception message (traveller, approver, processor), so the approver sees the reason with the report. | [SAP Learning, creating audit rules](https://learning.sap.com/courses/working-with-expense-professional-edition-for-administrators-complete-by-sap-concur-and-amex-gbt/configuring-a-custom-audit-rule_a4691eaf-f03c-4e90-b7ad-47a71d5fb4a7) |
| Repair history card | ServiceTitan Field mobile app shows an equipment history of every completed service job on that unit, with the linked invoice, from the job, from a previous job or by scanning the equipment code. Replaced units are marked replaced so history stays. | [ServiceTitan, view equipment history](https://help.servicetitan.com/docs/view-equipment-history-in-fma) |
| Timeline of what the agent heard and the system decided | Salesforce Agentforce Observability (formerly Command Center) records each conversation turn: user input, agent response, reasoning steps and guardrail checks, and shows a session trace with errors in the flow. | [Salesforce Agentforce Observability](https://www.salesforce.com/agentforce/observability/) |
| Stale approval handling (supersede) | GitHub branch protection can dismiss an approval when the pull request diff changes, so an old approval does not cover new code. Same idea as our approval bound to version and hash. | [GitHub, about protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) |
| Audit export | GitHub Enterprise audit log exports as CSV or JSON with filters on actor, action and date, and keeps entries for a limited period. | [GitHub, exporting audit log activity](https://docs.github.com/en/enterprise-cloud@latest/admin/monitoring-activity-in-your-enterprise/reviewing-audit-logs-for-your-enterprise/exporting-audit-log-activity-for-your-enterprise) |
| Approval ageing | ServiceNow practitioners report on approvals by age band (for example 0 to 3, 4 to 7, over 7 days) and escalate old ones. This is community practice, not a built-in approvals dashboard, so cite it as "a common pattern". | [ServiceNow community, ageing records](https://www.servicenow.com/community/developer-forum/please-suggest-some-best-practices-to-manage-ageing-tickets-and/m-p/3115056) |

## 7. Ranked proposals, effort and risk

Effort: S under half a day, M about a day, L several days. Risk is to safety rules, tests and other sessions' files.

| Rank | Proposal | Value | Effort | Risk | Frozen file? | Owner folder |
|---|---|---|---|---|---|---|
| 1 | **W1. Truthful approval card:** show the finding message (work order, days), technician name, warehouse names, `committed_paise`, fix the 375 px overlap, rename heading "Why you?" to "Why this needs you" | Fixes a real defect, makes the card explain itself | S to M (names need a technician name and warehouse names; see D1) | Low | No if names come from D1; D1 adds fields to `ApprovalItem` (`results.py`, not frozen, but `docs/api.md` is) | Web, Core |
| 2 | **D1 and D2. `GET /v1/dashboard`** (role scoped) and the Manager and Ops dashboard widgets (M3 to M9, O1 to O13) | Fixes "looks empty" | L (Core M, Web L) | Medium: one new route, needs `docs/api.md` and change request; read only | Yes (`docs/api.md`) | Core, Web |
| 3 | **P1 and P2. Profile sheet** for all roles; additive names on `/v1/auth/me` | Fixes the reported profile bug | S for P1, S for P2 | Low | P2 touches `docs/api.md` wording: change request | Web, Core |
| 4 | **R1. Explainable risk score** (section 5.1) in Core, shown on queue and card | Strongest "enterprise rules, not a black box" story | M | Low to medium: must not affect rules or hash | Additive field on `ApprovalItem` (`docs/api.md` mention) | Core, Web |
| 5 | **S2. Rich demo seed** (separate module, section below and seed spec) | Every widget has data on stage | M | Medium: must not disturb `seed.reset` that 1,100 tests use | No | Core (seed) |
| 6 | **D5. Timeline modal** with `GET /v1/jobs/{wo}/timeline` | The "what the agent heard" proof | M | Medium: speech text is personal data; role scoping needed | Yes (`docs/api.md`) | Core, Web |
| 7 | **A1. Audit tab and export** with `GET /v1/audit` | Enterprise table stake | M | Medium: retention undecided | Yes | Core, Web |
| 8 | **S1. Ops sees approval state, not reasoning** (option B in 5.4) | Makes SoD true on the wire | S to M | Medium: changes who can see events; tests for each role | No (Core) | Core |
| 9 | **N1. Notifications:** 10 minute banner, Ops attention badge, manager email | Fewer silent waits | M | Medium: email content decision | No | Web, Worker |
| 10 | **M-3. Structured reject reasons** | Better decided history | M | Medium | Yes (`api.md` approve body) | Core, Web |

### 7.1 Task list, small enough for other agents

Each task is one branch and one concern. Order within a column follows the dependency. Do not weaken tests. Web tasks need `make web-lint web-test web-build`; Core tasks need `make lint test test-integrity`.

| ID | Task | Files | Depends on | Done when |
|---|---|---|---|---|
| W1 | Approval card shows finding message, names, `committed_paise`; fix overlap at 375 px; heading text | `Manager.tsx`, `reasons.ts`, `copy.ts`, `manager.css`, `Manager.test.tsx` | D1a for names; can ship message and overlap first | Card shows "Same part replaced 19 days ago on WO-4301"; no content under the sticky bar at 375x812; tests for unknown code fallback and message pass-through |
| D1a | Add `technician_name`, `warehouse_name` per line to `ApprovalItem` | `domain/results.py`, `workflows/status.py`, `views.py`, unit and integrity tests, `docs/api.md` note via CR | none | Reply has names; old clients unaffected |
| D1 | `GET /v1/dashboard` manager part (M3, M4, M5, M7, M8, M9) | new `app/routes/dashboard.py`, `workflows/dashboard.py`, `db/repo/dashboard.py`, `docs/api.md` (CR first), `test_routes_match_api_doc` | CR approved | Real-Postgres tests: manager sees only mapped technicians; Ops and technician get 403 for manager part; empty database returns zeros and empty lists |
| D1b | `GET /v1/dashboard` Ops part (O1 to O4, O6 to O10, O13) | same files | D1 | Ops-only; counts match seeded data in a test; no manager note in reply |
| D2a | Manager dashboard strip and sections | `Manager.tsx` split into components, new `components/manager/*`, tests | D1 | Mockup parity at 375 and 1280; loading, error and empty states |
| D2b | Ops "Overview" tab (default) with KPI strip, jobs by state, needs attention, technicians, stock, repeats, value | `Ops.tsx`, new `components/ops/*`, tests | D1b | Same |
| P1 | Profile sheet for all roles | `UserMenu.tsx`, new `components/ProfileSheet.tsx`, `App.tsx`, `Tech.tsx`, tests | none (names optional) | Every field in the 2.1 table that the role has is drawn or says "Not added"; phone Add works |
| P2 | Names on `/v1/auth/me` and manager `team` | `db/repo/auth.py`, `app/routes/auth.py`, `docs/api.md` via CR, tests | CR | As the CR text |
| R1 | Risk score module and tests | new `domain/risk.py`, `workflows/status.py`, tests | none | Table in 5.1 implemented; every factor has a positive and negative test; hash unchanged |
| R2 | Score badge, "How is this scored?" disclosure, queue order | `Manager.tsx`, components, tests | R1 | Queue sorted by score then age; copy in en, hi-en, te-en |
| D5a | `GET /v1/jobs/{wo}/timeline` | routes, workflow, repo, `docs/api.md` via CR, tests | CR | Manager sees own technicians' jobs only; Ops gets state rows only; technician 403 |
| D5b | Timeline modal | components, tests | D5a | As mockup |
| A1a | `GET /v1/audit` with filters and `?format=csv` | routes, repo, `docs/api.md` via CR, tests | CR | Ops only; CSV matches JSON; limit and date filter enforced |
| A1b | Audit tab and export dialog | `Ops.tsx`, components | A1a | Filters and export work; empty and error states |
| S1 | Ops event and draft read filtered to state and age | `workflows/event_access.py`, `views.py`, tests | owner picks option | Test per role; Ops event sentence has no manager name or note |
| S2 | Rich demo seed (spec) | new `services/core/db/seed_dashboard.py`, `Makefile` target, tests | none | Spec acceptance list in the seed spec |
| N1 | Waiting banner and Ops attention badge | `Manager.tsx`, `Ops.tsx`, `hooks.ts` | D1b for the badge | Banner at 10 minutes; badge count matches overview |
| N2 | Manager email on new request | `services/worker`, `platform`, `notify_email` | owner content decision | Mail has no amounts or hashes; honours the flag |
| M3 | Structured reject reasons | CR first | owner | Per `implementation-plan.md` |
| X1 | Copy for new strings in en, hi-en, te-en; native review list entry | `core/copy.ts`, `docs/ux/native-review-list.md` | after each web task | en only until reviewed, as for other copy |

### 7.2 New copy (en)

Manager: "Why this needs you", "How is this scored?", "Risk {score}, {band}", "Score only orders the queue. The rules decide what needs you.", "Same part replaced {days} days ago on {work_order}", "{amount} is over {name}'s {limit} limit ({pct} over)", "Waiting for you", "Oldest request", "Decided today", "Median time to decide", "Authorised this week", "My team today", "Repeat repairs to watch", "Replaced by version {n}", "What the agent heard", "Not measured".

Ops: "Operations", "Needs attention", "Jobs by state", "Waiting on a manager", "ERP sync failed", "Voice sessions open", "Open pool", "Technicians now", "Stock that cannot serve a request", "Authorised value by client", "Safety checks, last run", "Audit trail", "Export CSV", "Approvals are decided by managers. Ops posts and tracks work."

Profile: "Employee code", "Territory", "Manager", "Van", "Depot", "Limit per visit", "Approval limit", "Region", "Email alerts", "Last sign-in", "Not added", "Can do", "Cannot do".

## 8. Demo seed

See [dashboards-seed-spec.md](dashboards-seed-spec.md). The decision: keep `seed.reset` as it is (tests and the hero script depend on its ids and stock) and add a separate opt-in module.

## 9. Risks and open questions for the owner

1. Ops visibility of approval events (section 5.4, options A, B, C). Recommended B.
2. Is a "risk score" acceptable in the pitch given the claim policy? It is rule points only; say "rule score", not "AI score".
3. Retention of `audit_log` and `work_order_turns` before an export and a timeline exist (`data-and-analytics.md` section 2 proposes 30 days for raw speech).
4. Technician-level figures for managers are workplace monitoring; `data-and-analytics.md` suggests a cohort rule. The manager team table shows only the manager's own mapped technicians, which matches the existing approval scope.
5. Email to managers: content and whether to send at all in the demo.
6. Seeded numbers are synthetic; every screen that uses the rich seed must keep the "synthetic data" label already used in client names.

## 10. What was not done

No live Gemini run, no staging check, no phone test. Screens were measured on a local stack with demo login. The mockups are static pages, not built components. The risk weights are a proposal and have not been tested against real approvals. The `epoch` meaning of `live_sessions` and the join for approval latency were read from code and the analytics draft, not run against live data.
