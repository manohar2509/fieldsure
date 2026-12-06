# Handover: read this first

State on 6 Dec 2026. Main includes the prior flow/UI fixes, job-scoped ADK/Gemini continuity and Ops Insights spacing. Main is the single source of truth; deployment source and remaining acceptance gates are recorded below.

The hackathon problem statement and our scorecard against it are in [problem-statement.md](problem-statement.md). Check it before choosing what to build next.

## Current handover checkpoint, 6 December 2026

- Completed session continuity and database resilience code is on main. Final staging runtime source is `e6b87a6`, build `84317e8f`; subsequent commits document the rollout and ERP review. Exact revisions, checks and remaining limits: [database rollout](database-connection-rollout-2026-12-06.md).
- Read [database, events and ERP flow](database-events-erp-flow.md) before changing integration or messaging. Staging now runs on the real ERPNext 16 (since 6 Dec 2026, `ERP_MODE=erpnext`, delivery by the one-minute Cloud Scheduler sweep, `WORKER_OUTBOX_MODE=scheduler`). A separate read-only live ERPNext stock query succeeded; this is not enabled staging ERP integration or master-data synchronization.
- Start new agent work from freshly fetched `origin/main`, on a new task branch/worktree. Do not reuse historical task worktrees as a baseline.
- A read-only scan of 57 worktrees found uncommitted changes in three historical M3 worktrees: `../fieldsure-codex-core-m3` (`codex/m3-core`), `../fieldsure-codex-voice-m3` (`codex/m3-voice`), and `../fieldsure-codex-worker-m3` (`codex/m3-worker`). These were preserved, not staged, reset or merged. Treat them as historical WIP requiring a separate comparison against current main, not approved pending changes to import. The earlier remote voice WIP warning below still applies.
- Physical browser/Gemini, full live voice/business-flow and production-scale acceptance gates remain open. The shared Gemini test cap remains exhausted at 54; no later database or ERP read-only check used Gemini connections.

## How to start a task

1. Run `git fetch origin` and start from `origin/main`, on your own branch or worktree:
   ```bash
   git fetch origin
   git worktree add -b codex/TASK ../fieldsure-TASK origin/main
   ```
2. Read `AGENTS.md`, this file, `docs/architecture.md`, the `AGENTS.md` of the folder you work in, and then your task. For technician behaviour read [the technician consistency checkpoint](ux/technician-consistency-implementation.md) (exact behaviour, checks, live-test limits, rollout steps).
3. Keep changes scoped, record every new decision in `docs/`, and write a change request before touching a frozen file.
4. Do not deploy, seed staging, promote or send live email without the owner. SMTP credentials are not in git.

## What is in main

- **Session continuity (CR32), merged and deployed:** same-job ADK reuse after healthy drain, conditional Gemini handles, linked generations for uncertain writers, server-owned draft/approval projection and immutable tool-call fences. [Deployment record](session-continuity-deployment-2026-12-06.md): source `797efd1`, build `525c0f44`, migrations through 0010, all three services Ready at 100% traffic.

- **Equipment part selection:** voice suggestions now use the equipment fitted catalogue, generic pressure-transducer names ask for the fitted variant, and resumed draft edits retain part/source IDs. Offline evidence and targeted staging results: [part-selection investigation](../eval/rehearsal/results/part-selection-2026-12-05.md).

- **Core product (M1 to M4):** deterministic rules R01 to R11, revision-bound manager approval, server-written read-back with voice or tap confirmation, one-transaction commit with receipts, ordered outbox and ERP adapters, cancellation with compensation (M3, commit `6b8e666`), completion and credit notes (M4), and the three screens.
- **Enterprise auth (change request 17):** Ops-invited users, Google Sign-In verified server side, role-isolated `/tech`, `/manager` and `/ops`, in-memory access token plus `HttpOnly` refresh cookie. Refresh-token use is serialised, long sessions renew without losing voice state or sign-out, and language saves are serialised.
- **Invitations (change request 19):** invite outcome and resend are exposed to Ops. SMTP secrets for staging come from `infra/gcp/setup-mail.sh staging`; they are not in git.
- **Technician consistency (change requests 18b and 20):** every Live session uses the technician's saved language and the first greeting is no longer always Hinglish. Pause and end by voice are handled on the server. Details in `docs/ux/technician-consistency-implementation.md` and `docs/ux/language-preference-fencing.md`.
- **Dispatch (change request 21, migration `0006_dispatch_and_hierarchy.py`):** `work_orders.assigned_to` may be null (the open pool). Ops post work orders (`POST /v1/admin/work-orders`, idempotent) and assign them (version-fenced), technicians claim from the pool (`GET /v1/jobs/available`, atomic `POST /v1/jobs/{wo}/claim`), managers are mapped to technicians (`technician_profiles.manager_id`) and `GET /v1/approvals` is scoped by that mapping, with `manager_profiles.approval_limit_paise` enforced. Ops screen has Live, Dispatch and Team tabs; the technician home shows "Available to claim".
- **Voice continuity (change request 22, migration `0007_work_order_turns.py`):** finished turns are saved (`GET /v1/jobs/{id}/turns`). `resume_summary` in `services/core/voice/socket.py` reads the job status and draft, guides the model by state (never edits completed or cancelled jobs), adds language-specific examples (this fixed Telugu-English drifting into Hindi) and the last 8 saved turns.
- **UX Release 1 and the enterprise UI:** one-screen technician job view with a pinned action bar, plain copy in en, hi-en and te-en, cues, manager card on a phone, design tokens and shared components, tables that stack below 640 px. See `docs/ux/` (design system, retrospective, implementation plan).
- **S3 labour and service lines (CR42, migration `0015_labour_lines.py`, branch `s3-labour-lines`):** `DraftLine.line_kind` (`part` | `labour`), `rate_cards` & `rate_card_rates` (client+tier -> client -> tier -> default), half-up paise rounding, coverage zero-charge with retained cost, `en`/`hi-en`/`te-en` read-back, `apply_draft_patch` (`line_kind="labour"`), ERP Sales Invoice service items + `live_gate.py --only labour-invoice`, `GET /v1/jobs/rate-cards`, `POST /v1/admin/rate-cards/{service_id}`, and `DetailsSheet` / `units.ts`. Full details: `docs/s3-labour-lines-handover.md` and `docs/enterprise-job-flow-design.md` section 19.
- **Job detail fields (S2, CR36, migration `0011_job_detail.py`, branch `claude/s2-job-detail-532ef4`, merged):** a work order carries symptom, site, contact, visit window and a computed SLA due time; Ops creates and edits them (`POST /v1/admin/work-orders/{id}/details`, fenced on `details_version`, voids nothing); technician card and job screen, manager approval card, the agent's job context and the service report show them (never the phone to the agent or the report). See `docs/enterprise-job-flow-design.md` section 12.
- **Job timeline (S6, CR38, branch `claude/s6-job-timeline-6d4282`, merged):** `GET /v1/jobs/{wo}/timeline` merges existing tables into one plain-language history (Ops, manager, technician; `audience=customer` is an allow-list of five milestones). No schema change. Assignment time is not stored, so it is not shown. See design doc section 14.
- **Procurement parts (S1b, CR37, migration `0012_procurement.py`, branch `claude/s1b-procurement-0b5974`, merged):** a procurement line has a fulfilment state (`requested`, `ordered`, `received`), an ERP Material Request, a "Waiting for part" state on all three screens and a completion gate; the ERP Purchase Receipt or an Ops tap marks it received, never the technician. The manager cost limit is a provisional setting (`PROCUREMENT_COST_LIMIT_PAISE`, default Rs 5,000) that the owner must set. See `docs/enterprise-job-flow-design.md` section 15.
- **Split sources (S1d, CR39, branch `claude/s1d-split-sources-5f60d9`, not merged, no migration):** one needed quantity of a part is split by the server van first, then depot, then procurement, one draft line per portion, with a per-source read-back and screens. The collected-portion path on a real ERPNext is not verified. See `docs/enterprise-job-flow-design.md` section 16.
- **Invoice mode, GST and payment status (S5, CR41, migration `0013_invoice_mode.py`, branch `claude/s5-invoice-mode-c0469e`, merged):** completion makes the Sales Invoice a draft (`INVOICE_MODE=finance_review`, the default) that Ops submits, or submits it at once (`auto`); 18 percent GST (`GST_RATE_BP`) is its own server-computed line; client GSTIN is optional and format-checked only; the job and receipt show the invoice state read from the ERP. The owner must decide the GST treatment and whether a separate finance role replaces `ops`. Needs `ERP_GST_ACCOUNT` on the ERP site. Live gate group `invoice-review` is written, opt-in and not run. See `docs/enterprise-job-flow-design.md` section 18.
- **Service report (S4, CR40, migration `0014_service_report.py` (number final at merge), branch `claude/s4-service-report-c09c9c`, merged):** notes, up to 3 before and 3 after photos in a private bucket (bucket not created: `infra/gcp/setup-photos.sh` is for the owner), customer sign-off stored as data, print view, a customer link with an unguessable expiring token that Ops can withdraw. The customer view is an allow-list. Retention 12 months is a setting with a documented manual purge. Design section 17, runbook section "Service report".
- **Technician screen and sign-out:** a persistent top header with the profile avatar covers onboarding, home and jobs. The profile holds language, settings and Sign out (the earlier bottom sign-out button on the first-run steps was removed). Manager and Ops use the name menu at the top right. Status banners show for completed and cancelled jobs, the microphone shows a compact level pill, and recent conversation turns sit in a fold at the bottom.
- **Microphone path:** the mic starts before the socket, no audio is sent before hello, each mic problem is named. The "beep" the owner once heard was the fake voice server's 440 Hz reply tone, not a broken mic (runbook: "Testing voice locally and on a phone").
- **Spoken-quantity check:** `propose_cancellation` and `apply_draft_patch` compare model quantities with the last finished utterance and answer CLARIFY on a clear conflict (`services/core/voice/tools.py`, `tests/voice/test_spoken_quantity.py`). Captured speech for a gas patch must now include a clear weight; a gas-type yes cannot supply one. With no captured speech, or piece counts without a number, the read-back and technician confirmation still decide. Cancellation of the whole unused part still permits omitted quantities. A broader fail-closed design (per-turn evidence in the reducer) is on branch `wip/codex-m3-voice`; it rewrites the gateway and reducer and was not checked against live Gemini speech, so take it up only together with a live audio run.
- **Language study:** `docs/ux/language-support.md`.
- **Web service:** `apps/web/Dockerfile` (Core's OpenAPI, Node build, nginx) and `apps/web/nginx.conf.template` serve the app and forward `/v1` (REST, SSE, voice websocket) to Core so the refresh cookie is first party. Runbook: "Web service on Cloud Run".
- **Merged on 5 Dec 2026 (all on main, staging runs them):**
  - **Evidence and caveat closures:** ablation (offline and live arm, `docs/ablation-results.md`), live ERPNext v16 gate (`docs/runbook.md` "Live ERP acceptance gate"), demo rehearsal harness `eval/rehearsal/` (28 of 30 live runs used), ERP marker field, repeat-reason narration, outbox delivery sweep on Cloud Scheduler (staging only), approval and sync race fixes, voice resilience (`docs/voice-resilience.md`), unit economics (`docs/strategy/unit-economics.md`, USD 0.24 to 0.33 per transaction measured).
  - **New UI (benchmark in `docs/ux/benchmark*.md`, design language in `docs/ux/design-language.md`):** shared shell and components, technician screens, manager and Ops dashboards fed by `GET /v1/dashboard` (change request 26), action timeline from `GET /v1/jobs/{wo}/actions` and the `agent.action` event (change request 25), reply latency badge, exception states.
  - **Flow audit (`docs/transaction-flow.md`):** the draft view now carries `findings`, so the screen says "No approval needed" or the exact reasons. A resumed session states the phase in one sentence and waits (no "haan confirm" asked again on resume). At most two read-back prompts per draft version, then tap only. `where_am_i` on the server and in the web status line.
  - **Context diet (`docs/strategy/context-diet.md`, `eval/context_diet.py`):** shorter tool replies. Measured on one complete live run: 51.8 percent fewer prompt tokens and 32.6 percent lower cost against a same-day baseline. One earlier live run failed beat 1, so treat the saving as unconfirmed until more runs.
  - **Recordings design (`docs/recordings.md`):** design and price only, no code. Owner decisions are listed in that file (retention, who may listen, consent wording).
  - **Agent name Vira:** in app copy, the voice prompt and the new-job greeting. The product stays FieldSure.
- **Checks on main (5 Dec 2026, trial merge before the Vira commit):** ruff and mypy clean, 1,439 Python tests on real Postgres, 577 web tests, web type check, lint and build pass. The main checkout counts more Python tests because `tests/unit/test_agent_files.py` also scans nested worktrees. Remote CI is not asserted.
- **Four independent sessions merged (4 Dec 2026):**
  - **Resume fix:** `get_job_context` and the first turn of a new Live session now carry the draft lines (`draft_for_model` in `services/core/voice/tools.py`), and old turns are marked as possibly out of date. The owner's "nothing in draft" report could not be reproduced (40 live runs, real-Postgres tests in `tests/voice/test_resume_pg.py`); if it still happens, send the work order id and time. See the runbook section on the investigation.
  - **UI polish:** branded sign-in, one mic and state badge on the technician screen, chat-bubble conversation, tidier first run and profile menu, Ops Team tabs fixed at 375 px, script line heights for Devanagari and Telugu (`docs/ux/ui-retrospective.md`). Open: scroll to the newest turn (needs a logic change in `Tech.tsx`). Inter is already self-hosted; see `docs/ux/foundation/README.md`.
  - **Voice accuracy:** harness in `eval/voice_accuracy/`, results and judge page in `docs/voice-accuracy.md` and `docs/voice-accuracy-judges.md` (229 live runs, noise from clean to 0 dB). New understanding rules in `services/core/understanding/` (decimal and number-word fixes, magnitude check, echo, non-speech text), and the magnitude check is wired into `apply_draft_patch` (change request 23, item 1). Items 2 to 4 of change request 23 (strip non-speech markers in the reducer and gateway, digit-by-digit read-back echo, Live settings such as `language_codes`) are proposed, not built.
  - **Strategy:** `docs/strategy/` (USP, flows and pain points, scale and stress plan, enterprise integration, analytics). The owner approved the headline "a voice agent that is allowed to touch money" and a claim policy: do not claim first audio under 1 second, noise performance, cost per workflow or live ERP sync until measured or run. Decisions 3 to 8 in `docs/strategy/README.md` are open.

## UI redesign (merged to main, 5 Dec 2026)

- First page: example plays on every load, three flows, pause and picker, example above sign-in on phones.
- Technician screens (mockup `docs/ux/mockups/technician-v3.html`): ink header, four-step progress, order card with status marks from server findings, change marks (new, changed with old value struck, removed), attention card for blocks and approval reasons, indigo as the one action colour.
- Change request 29 built (main's own change request 28 is the stock refresh work): `approvals.note` (migration 0008), shown to technician and manager, never Ops.
- Manager screens (plan `docs/ux/manager-redesign.md`, mockup `docs/ux/mockups/manager-v3.html`): Approvals, Team and History tabs (`/manager/*`), compact queue, request page with a pinned decision bar, reject dialog with reasons, an "order changed" and a "closed" state, J and K keys, a bottom tab bar on phones. Change request 30 built (server over-limit figures and `warehouse_kind`). Same type, colour and shape on every role (`docs/ux/consistency.md`).
- Checked in a browser at 1280, 1024, 768, 390 and 320 px with no sideways scroll; approve, reject with a note, and an order changed while open were run against a local Core. Hindi and Telugu wording is not natively reviewed. No real phone and no live Gemini run yet.
- Ops portal (plan `docs/ux/ops-redesign.md`): four header tabs (Overview, Jobs, People, Activity) at `/ops/*` with a bottom bar on phones; clickable tiles and a ranked "Needs attention" list; Jobs with the open pool, filters, paging and a side panel (a screen of its own on a phone); People with one table, an invite sheet and a by-manager view; Activity with recent decisions on load. Change request 31 built (`GET /v1/admin/events`, no manager note). Login now shows Google sign-in always (disabled with a reason when not set up) and a radio picker by role for demo people.
- Ops charts (plan `docs/ux/ops-insights-redesign.md`, phase 1, built 6 Dec 2026): a fifth tab, Insights, with eight chart cards (manager wait, office system, voice, stock, authorised value, repeat repairs, cancellations, team), each with its window and one sentence, plain SVG and CSS, and the same numbers in a hidden table. Overview now has micro bars in the health strip, jobs by stage as bars and technician chips; the "More figures" fold is gone. Web only. Not built: the Trends card (needs a new read-only endpoint and a change request, after the demo). Checked in a browser at 1280, 1024, 390 and 320 px with no sideways scroll.
- Checks: Python 1,551 and web 673 pass; Ops checked in a browser at 1280, 1024, 768, 390 and 320 px with no sideways scroll. Not checked: a real phone, Google sign-in on `http://localhost:5312` (the origin is not on the OAuth client).
- Not done: tap-to-pick a stock source (a draft change must go through the agent's tool), live Gemini check of "say it again" after a removal.

## Staging (`vaani-field-copilot-2026`, `asia-south1`)

- Core `https://fieldsure-core-staging-xp27dk4rhq-el.a.run.app`, worker `https://fieldsure-worker-staging-xp27dk4rhq-el.a.run.app`, web `https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app`.
- **Current (6 Dec 2026):** Cloud Build `04f4a375-be19-4f71-bd27-d941dbf802aa` (SUCCESS), core `fieldsure-core-staging-00039-q6p`, worker `fieldsure-worker-staging-00038-mn6`, main at `7c540bb`. It carries the real-ERP switch, S1 (invoice billed on the work order's Sales Order, completed visit), S1e (refused reservation recovery) and CR34 option B. A no-voice end-to-end smoke (authorise and complete, both SYNCED on the real ERP) passed on 6 Dec 2026 before S1e: see `docs/runbook.md` "Staging end-to-end smoke". Not yet done: a voice run on this build. Plan and owner decisions: `docs/enterprise-job-flow-design.md`.
- Earlier deployment: Cloud Build `23a650a3-ea04-47fa-aa6c-b4bce260d42e` (`make deploy-staging-fast`, SUCCESS, 5 Dec 2026), built from main at `a9037e0`. It adds the calmer Ops overview, native script for Hindi and Telugu on the technician screens, the rebuilt profile and the sign-in language buttons. Revisions: core `fieldsure-core-staging-00024-4c2`, worker `fieldsure-worker-staging-00023-2h7`, web `fieldsure-web-staging-00018-lxc`. Staging reseeded after the deploy. Checked on staging: role access on `/v1/admin/events` and approvals, Hindi and Telugu technician flows at 390 px with no overflow or errors. Native wording is an unreviewed draft. Not checked: live voice, live ERP, a real phone.
- Previous deployment: Cloud Build `b7ca68b9-3a20-4854-87a7-2df9b0f5d55b` (SUCCESS, 5 Dec 2026), source `9d8959e`. It fixes false approval narration after refusal and missing spoken gas weight. Core `fieldsure-core-staging-00022-sws`, Worker `fieldsure-worker-staging-00021-rwm`, Web `fieldsure-web-staging-00016-pkf`, all Ready at 100% traffic. No reseed. Targeted live refusal, blocked resume and valid corrected request to Priya were verified; speech accuracy and full acceptance remain open. [Evidence and limits](../eval/rehearsal/results/ravi-approval-2026-12-05.md).
- UI deployment: Cloud Build `1308d0a8-8f6e-42df-a063-b77ec266637d` (`make deploy-staging-fast`, SUCCESS, 5 Dec 2026), built from main at `22be5c2`. It carries the whole UI merge (opening page, technician, manager and Ops screens), migration 0008 (`approvals.note`) and `GET /v1/admin/events`. Revisions: core `fieldsure-core-staging-00020-78n`, worker `fieldsure-worker-staging-00019-n2f`, web `fieldsure-web-staging-00014-bbz`, all at 100% traffic then. Staging was reseeded after that deploy. Checked on staging: role access (Ops 200 and managers and technicians 403 on `/v1/admin/events`), all screens for Ops, manager and technician with no sideways scroll and no errors, a manager rejection with a note that the manager sees and Ops does not. Not checked in that run: live voice, live ERP, a real phone.
- Previous deployment: Cloud Build `cd987467-9d7a-4180-944f-4c72ea6f281d` (`make deploy-staging`, 5 Dec 2026), built from main at `3f716e1`.
- Deploys: `make deploy-staging` runs the full Cloud Build (lint, unit, integrity tests, images, deploy, about 10 minutes). `make deploy-staging-fast` (`infra/gcp/cloudbuild-fast.yaml`) skips the tests Cloud Build repeats and takes about 4 minutes. Both read `GOOGLE_OAUTH_CLIENT_ID` and `BOOTSTRAP_OPS_EMAILS` from the environment or from `.env` in the directory they run from; a git worktree has no `.env`, and without them Google Sign-In is off (`/v1/auth/config` shows `google_client_id: null`). Copy or export them first and remove the copy afterwards.
- Seeded with the synthetic demo data on 5 Dec 2026 after build `33ac6987` (`make seed-staging`, which empties the demo tables). The technician-flow deployment ran migrations without reseeding; existing data and preferences were preserved. Demo login is on in staging only; `deploy.sh` refuses it for prod. Current worker uses fake ERP, its outbox poller is off, and the delivery sweep is paused; the deployment preserved that observed configuration.
- Google Sign-In works on staging: the web URL is an authorised JavaScript origin of the OAuth client. A new web URL (prod, a custom domain) needs the same console step, and `http://localhost:5300` and `http://localhost:5173` for local sign-in.
- Cloud Run reserves `/healthz`; the deploy probes `/v1/auth/config` instead.

## What is still open

- **Session continuity acceptance:** implementation is merged and deployed ([record](session-continuity-deployment-2026-12-06.md)). Local real-Vertex lifecycle and separate managed storage checks passed. Physical browser/microphone with Gemini, combined managed runtime and full staging business-flow acceptance remain open. The shared live-test cap is exhausted at 54; deployment smoke used zero Gemini connections.
- **Agent name: Vira (decided by the owner, 5 Dec 2026).** Applied in app copy, the voice prompt and the new-job greeting; the product stays FieldSure. Not yet done: a check that the name does not clash with an existing product or trademark, and a live Gemini run of the greeting.
- **Live checks still owed on build `cd987467`:** the greetings, resume wording, microphone controls, cancel nudge, manager-timeout speech, stock behavior with a real ERP, a PENDING to SYNCED ERP receipt, and three clean rehearsal runs. The 5 Dec acceptance record ended at 38/50; its cap approval applied only to that run and does not authorize another one.
- **Approved-resume read-back follow-up:** staging acceptance recorded a resume guard failure in [the technician flow result](../eval/rehearsal/results/technician-flow-acceptance-staging-2026-12-05.md). Commit `664e2ec` fixes the guard for finished input transcripts that arrive without a separate voice-activity event, with a regression test that preserves stale-transcript fencing. It is deployed in build `cd987467` but approved-resume read-back remains unaccepted until it is live-verified. The prior acceptance run's 50-session cap was used through socket 38; that approval applied only to that run.
- **Targeted voice-check cap:** the owner approved a new total cap of 50 sessions for the 5 Dec targeted checks. The original shared ledger was found in Claude's side-session notes and verified at 38 before testing; this run ended at 45/50. All attempts and limits are in the Ravi approval investigation. This run's approval does not authorize another run.

Owner decisions:
1. **T-8** (default the only in-stock source for a line; changes R07). Plan in `docs/ux/implementation-plan.md`.
2. **T-9** (shorter single-language read-back): needs native review of the wording (`docs/ux/native-review-list.md`) and an audio replay first. Risk high.
3. **Change request 18, part (a):** the reducer "near-confirm hint" event is still proposed. The language part is done (18b), and the unsupported model hint instruction was removed from the prompt.
4. UI choices: Approve and Reject stacked on a phone and side by side from 640 px; nav labels "Approvals" and "Operations"; dark theme is not built.
5. Language claim for the submission: Hindi, Telugu and English; Tamil experimental or left out.
6. Recordings (`docs/recordings.md`): retention, who may listen, consent wording, and whether to build option (a+) for the demo.
7. Clash check for the name Vira against existing products and trademarks.

Known issues and gaps:
- Ravi approval incident (`WO-4412`, 5 Dec): the server refused the request because the charge
  exceeded the client's cap, but Vira said it was sent. This is distinct from manager routing.
  The fix adds block-first speech, explicit request outcome, refusal correction, blocked resume
  context and a captured-speech gas-weight guard. Evidence, deployment and verification status:
  [Ravi approval investigation](../eval/rehearsal/results/ravi-approval-2026-12-05.md).
- Live speech/intent accuracy remains open: a short synthetic stock-source utterance was mis-transcribed and the model removed a gas draft line. No commit followed. Preserve the read-back requirement and do not claim full voice acceptance from the targeted approval fix. Details are in the Ravi approval investigation.
- M2 live gate is open: a real Gemini audio run of the full flow, native Telugu wording review, speaker and plant-room noise measurements, live ERPNext acceptance. Measured on 4 Dec 2026: the adapter script (`python -m erp.live_gate`) passed authorise, duplicate, lost reply, partial cancel, direct-edit refusal and cleanup on a local v15 site and on the Frappe Cloud site (ERPNext 16.60, now the declared target). Through FieldSure itself (real worker, direct outbox): on the local v15 site authorise PENDING, outage, SYNCED once; on the live site authorise and a partial cancel went SYNCED in order after the worker could not reach the ERP (outage simulated by an unreachable URL), and all test records were removed. Not run: a real outage of the live ERP, staging on a real ERP. The M3 doc now says v16 for the live site; `fieldsure_last_event_id` is deliberately not unique (runbook, Preflight). Details and open points: runbook section "Live ERP acceptance gate". Physical-phone acceptance and native-script catalogues or more languages are also open.
- Change request 8 (live stock refresh) is implemented and deployed on staging. The job-context
  smoke exercised the protected Core-to-Worker refresh with fake ERP data; live ERPNext behavior
  and voice acceptance remain open (see the deployment record below).
- Gemini transcripts sometimes contain `<no speech>{pause}` text and once a leaked sentence; neither is filtered.
- Release 2 UX items (T-13 to T-15, T-18, M-3) need one protocol change request first.
- Not built yet: M5 polish and proof (noise matrix, scorecard, demo video) and the M6 submission.

Housekeeping (owner):
- Most old task branches have their commits represented on main by patch. After the 5 Dec 2026 merge of `codex/opening-page` the only branch with a patch not on main is `origin/wip/codex-m3-voice` (one unreviewed WIP snapshot of voice safety code from 3 and 4 Dec). A trial merge conflicts in seven files (`numbers.py`, `prompt.py`, `reducer.py`, `tools.py` and three voice tests), because main changed those files since. Review it by hand, do not merge it as it is, and do not delete it until then. `codex/opening-page` can be deleted. Start new work from `origin/main`. The repository folder `.claude/worktrees/` holds many session worktrees; remove them with `git worktree remove` once you no longer need them.
- The owner's personal email is in older commits. Docs and tests use `ops.owner@example.com`; the real value lives only in the git-ignored `.env`. Check history before making the repository public.

## How to run it locally

```
make db-up && make migrate && make reset-demo
.venv/bin/uvicorn services.core.app.main:app --port 8000      # DEMO_LOGIN_ENABLED=true for demo logins
make web-install && cd apps/web && npm run dev                # CORE_URL=http://localhost:8000 by default
```
Log in as Ravi (technician), Suresh or Priya (manager) or Ops Desk. Use `localhost`, not a LAN address, for the microphone. The runbook has the full recipe, the fake voice server and the phone test.

## Documents, in reading order
`AGENTS.md`, this file, `docs/architecture.md`, `docs/design.md`, `docs/spec-v4.2.md`, `docs/milestones.md`, `docs/api.md`, `docs/change-requests.md`, `docs/runbook.md`, `docs/M2-M3-HANDOFF.md` and `docs/M3-CONTRACT.md` (cancellation), and `docs/ux/` (technician, manager and ops UX reviews, implementation plan, design system, retrospective, language support, native review list, static prototype, and the technician consistency, invitation email, language fencing and refresh concurrency notes).

## Background
Hackathon: Build with Google Gemini (Hack2Skill, YourStory, Google), Track 2, Voice-Driven Agentic Workflow. Team Vaani, one developer (Chunduri Manohar, Hyderabad, IST). Idea round passed; shortlisted on 2 Dec 2026. The weekend build deadline is not confirmed yet (check the hackathon page).

Judges asked for two things, both in scope:
1. Voice testing in louder plant-room noise (see the noise programme in `design.md`).
2. The workflow connected to a live field-service ERP (ERPNext).

Product: FieldSure, a Gemini Live voice agent for commercial HVAC AMC technicians (Hinglish and Telugu-English). Spoken repair request becomes an authorised business transaction. Positioning: safe enough to let a voice agent touch money.

## Decisions already made (do not reopen without asking)
- Browser web app, not a mobile app: `/tech`, `/manager`, `/ops`.
- Stack: Python 3.12 FastAPI, Pydantic v2, SQLAlchemy and Alembic, Postgres 16 (Cloud SQL), React and Vite, Cloud Run in asia-south1, Cloud Tasks and Scheduler, Secret Manager, Cloud Build. Service accounts only, no API keys.
- Models: Gemini 3.8 Live (fallback gemini-live-2.5-flash-native-audio) for voice, Gemini 3.8 Flash for English service reports, text embeddings for part suggestions. Platform name: Gemini Enterprise Agent Platform (formerly Vertex AI).
- ERP: ERPNext on Frappe Cloud trial; fallback Frappe Docker on an e2-medium VM. Custom field `fieldsure_event_id` on every record we create.
- Budget: $100 Google Cloud credits; plan is about $45.
- Safety model: the model proposes, the server decides; no commit tool. See `CLAUDE.md`.
- Voice confirmation is decided server side from the input transcript; Web Speech API is not a local fallback.
- Names: GCP project `vaani-field-copilot-2026` (number 323103140527); Cloud Run `fieldsure-core`, `fieldsure-worker`, `fieldsure-web` (+ `-staging`); Cloud SQL `fieldsure-db` (`fieldsure_prod`, `fieldsure_staging`); Artifact Registry `fieldsure-images`; Cloud Tasks queue `fieldsure-outbox`; ERPNext site `fieldsure-demo`.
- Voice framework and session store (3 Dec 2026): Google ADK 2.15.1 with one agent in `run_live`; agent history in Agent Engine Sessions (instance `fieldsure-sessions`, buffered, fail-open); business and safety state only in Postgres. Full details in `docs/architecture.md`. Read it after this file.
- Writing style for docs and UI text: plain, human, no marketing tone, no long dashes.

## Human tasks (only the owner can do these)
Create GCP project and link credits, budget alerts at $25, $50, $75; enable APIs (Cloud Run, Cloud SQL Admin, Cloud Build, Artifact Registry, Cloud Tasks, Cloud Scheduler, Secret Manager, Agent Platform); start the Frappe Cloud ERPNext trial; install Git, Docker, Python 3.12, Node 20, gcloud, Claude Code; record 1 to 3 people speaking Hindi and Telugu clips; confirm deadline and deliverables; record the demo video; submit.

## Open risks
Live API tool calling and event injection (fallback: `await_event` tool). Model availability in asia-south1. ERPNext trial API limits. Telugu-English quality. 0 dB noise performance. One reviewer for four agents. Credit budget.

## How to run the agents
Run at most three at once, each on its own branch or worktree. Merge order: core, voice, worker, web. Always start a session with: "Read AGENTS.md, docs/HANDOVER.md, docs/architecture.md, docs/design.md, docs/spec-v4.2.md and docs/milestones.md fully, then do only the task below." Claude Code reads `CLAUDE.md`, which imports `AGENTS.md`; Codex reads `AGENTS.md` directly. Nested `AGENTS.md` files (web, voice, worker) hold the rules for that folder.


## Technician consistency: where the details are

The plan ([ux/technician-consistency-plan.md](ux/technician-consistency-plan.md)) is historical: it found the hardcoded Hinglish greeting, no profile language in Live session context, an unreported onboarding language save, no technician profile in the shared header, and missing invitation mail (the SMTP keys were in local `.env` but not bound on the Core staging service, so Core used the no-op notifier). The implementation checkpoint ([ux/technician-consistency-implementation.md](ux/technician-consistency-implementation.md)) has the behaviour, passing checks, rollout steps and measured limits, including real Gemini greetings and session controls tried with synthetic English, Hindi and Telugu audio (one Telugu command was misrecognised) and SMTP authentication tested without sending mail. This work is merged and, as of build `c5cfc26b`, running on staging. Native-script catalogues and extra languages still need native review and an end-to-end safety and audio check before any picker entry is added.

## Technician flow follow-up, 5 Dec 2026 (merged and deployed)

The owner's follow-up audit from `codex/technician-flow-audit` was merged into main at
`70f1dd8`, pushed and deployed to staging as build `b0018e13`. [technician-flow.md](technician-flow.md) is the reference for
first-use greeting, resume, transaction phases, preferences, microphone lifecycle and agreement
between technician, manager and Ops screens. Section 7 records the fixes and evidence.

The follow-up adds an explanatory Vira introduction in the saved language, status-only draft
resume with an opening read-back guard, natural whole-utterance stop commands, mic-mode and
PTT gesture fixes, cancelled-start cleanup, resource-response fencing, accurate Ops waiting
counts and consistent GET snapshots. Live approval events during renewal are preserved.
The existing live checks remain open; no rehearsal runs were used. Section 8 of the flow doc
records post-merge checks and the deployed API smoke checks. Remote CI is not asserted.

## End-to-end gap fixes (merged to main, 5 Dec 2026)

The follow-up adds the cancel read-back nudge, a visible `waiting_timeout` next step that preserves
the pending approval, and a protected Core-to-Worker stock refresh used by job context and
validation. CR8 is implemented, including the `STOCK_UNAVAILABLE` fail-closed response. The user-
approved manager timeout decision is to keep the approval pending and ask the technician to check
with the manager or office and resume later. There is no automatic reassignment or decision.

Offline checks on 5 Dec 2026: 1,505 Python unit tests, 350 Postgres integrity tests, 595 web tests,
web lint, typecheck and production build passed; ruff and mypy passed. Main was deployed to staging
as Cloud Build `cd987467-9d7a-4180-944f-4c72ea6f281d`; all three services are Ready at 100% traffic.
Read-only web/auth/job-context checks passed, including Core's OIDC call to Worker for stock
refresh. Worker remains on fake ERP with delivery off. No live voice socket was opened. The live
rehearsal results still lack targeted post-fix verification of D1-D4, O2 and O4. Three clean
rehearsal runs, remaining acceptance matrix rows and ERP sync acceptance remain open. The previous
run's cap approval does not carry forward. The later Ravi approval investigation located the
ledger and records the current build's targeted checks and remaining gaps.

## Session continuity guide

For the end-to-end lifecycle diagram, the difference between Postgres, ADK and Gemini Live, reconnect paths, stale-call fences and acceptance limits, read [Session continuity: the full lifecycle](session-continuity-lifecycle.md). The implementation and deployment evidence remain in [the completion checkpoint](session-resumption-completion.md) and [the staging deployment record](session-continuity-deployment-2026-12-06.md).

## Database connection resilience

The owner-approved connection fixes, SQL capacity measurement, concurrency tests and staging rollout are tracked in [the database rollout record](database-connection-rollout-2026-12-06.md). The database allows 25 connections; deployment limits must follow that shared budget.

Database rollout complete: source `e6b87a6`, staging build `84317e8f` succeeded. Final checks passed 1,553 local unit tests, 396 real-Postgres tests and the existing 749 web-test/lint/build gate. Staging passed 12 concurrent-batch job reads, three SSE streams, a 70-second idle-expiry check and successful recovery. App connections peaked at eight; final revisions and exact limits are in [the rollout record](database-connection-rollout-2026-12-06.md). This does not close the separate live Gemini or production-scale acceptance gates.

## Approval audit checkpoint, 6 December 2026

[Approval flow audit](approval-flow-audit-2026-12-06.md) supersedes the earlier fake-ERP and exhausted-at-54 statements for this later observation: staging is using real ERPNext with the scheduler enabled; the approved test run ended at 58 of cap 60. Manager decisions persisted in live tests and WO-4511's reported rejection was verified. Branch messaging/recovery fixes passed checks but are not deployed. Full cancellation failed after ERP reservation release because all quotation lines would be removed; this remains an open end-to-end blocker. Read the audit before retrying or claiming clean ERP compensation.

### Approval fixes deployed

Owner-authorized main merge `997481d` is deployed by successful build `0b46e1a8`. Core `00041-426`, Worker `00040-jn5`, Web `00034-wfr` each serve 100%. Combined checks and authenticated approval/job smoke passed; fresh live voice acceptance remains pending. Exact evidence and remaining gates: [approval audit](approval-flow-audit-2026-12-06.md#deployment-completed).

### Post-deploy approval acceptance

[Live targeted acceptance](approval-postdeploy-acceptance-2026-12-06.md) passed approval/rejection messaging, expiry recovery, approved/rejected reconnect, correction/resubmission and old-version/hash refusals through read-back. Staging resets interrupted earlier cases; final cases identify build `9ff0ad08` separately. Shared budget is now 64/64, with 57.05 seconds synthesized input used in this run. New-build final commit, ERP and physical microphone acceptance remain open. No test reservation was created.

[WO-4543 confirmation incident](confirmation-incident-2026-12-06.md): later live use recorded two finished `Haan confirm` transcripts but no commit. The browser speech-start event was not reaching the confirmation reducer. Core fix `6484bd9` is deployed to staging in build `8078d6fd`; no new live voice confirmation or ERP check has been run.
