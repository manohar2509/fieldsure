# Handover: read this first

## Start here for technician consistency work, 4 Dec 2026

- **Work order dispatch, open-pool claim & manager hierarchy (CR21, 4 Dec 2026)**:
  - Migration `0006_dispatch_and_hierarchy.py`: `work_orders.assigned_to` nullable (`NULL` = open dispatch pool), `idempotency_key`, `priority`, `notes`, `created_by`, `created_at`; `technician_profiles.manager_id`.
  - Core (`services/core/workflows/dispatch.py`, `routes/dispatch.py`, `routes/jobs.py`, `routes/admin.py`, `workflows/status.py`, `workflows/approvals.py`): `POST /v1/admin/work-orders` (idempotent), `GET /v1/jobs/available`, atomic `POST /v1/jobs/{wo}/claim` (single winner, idempotent retry), version-fenced `POST /v1/admin/work-orders/{wo}/assign` (`expected_version`, `supersede_draft`), `GET /v1/approvals` restricted to `Role.MANAGER` and scoped by `technician_profiles.manager_id`, and `manager_profiles.approval_limit_paise` enforcement.
  - Web UI: Ops 3-tab layout (`Live | Dispatch | Team`) with `OpsDispatchPanel` (Post Work Order sheet, Open Pool vs Assigned table, Assign/Reassign sheet), `OpsTeamPanel` (role filter pills + grouped Reporting Teams cards + `manager_id` assignment), and Tech `HomeView` ("Available to claim" pool).
  - GCP staging SMTP secrets provisioned via `infra/gcp/setup-mail.sh staging` (`fieldsure-smtp-user-staging`, `fieldsure-smtp-password-staging`).
  - Latest local verification on `main`: `ruff`, `mypy`, **1,125 Python tests**, **323 Web tests** (`42` files), Web lint/typecheck, and `vite build` all passed.
- **Voice continuity, state-aware opening & Telugu-English fix (CR22, 4 Dec 2026)**:
  - Migration `0007_work_order_turns.py` (`work_order_turns` with `seq` identity ordering), `services/core/db/repo/turns.py`, `GET /v1/jobs/{work_order_id}/turns`.
  - `services/core/voice/socket.py`: `resume_summary` reads top-level `JobContext.status` / `draft_id` (plus `draft_summary` lines from `views.draft_view`) as well as nested `work_order.status` (never asks to edit `completed`/`cancelled` jobs, guides `AWAITING_APPROVAL`/`APPROVED`/`AUTHORISED`/`DRAFTING` accurately), injects language-specific examples (fixing `te-en` Hindi drift), and injects the last 8 saved turns. `SocketPorts.transcript` persists finished turns fail-open.
  - `apps/web/src/screens/Tech.tsx`, `MicLevel.tsx`, `tech.css`: shows `completed`/`cancelled` banner, compact `.mic-level` status pill, and bottom `.conversation-fold` for `Recent conversation` turns.
- **Ops & Fast Staging Deploy (`5472133`, `bf8f074`, `2d780a3`, `04f753e`, 4 Dec 2026)**:
  - `apps/web/src/screens/Ops.tsx`: collapsed `Demo & safety checks` and `Reset demo` into `<details className="ops-fold">` for clean Ops layout while keeping demo verification accessible.
  - `infra/gcp/cloudbuild-fast.yaml` + `make deploy-staging-fast`: fast Cloud Build staging deploy (~3m40s). Latest staging deploy ran at `c4a9e98`; commits `5472133` and `04f753e` are on `origin/main` awaiting next staging deploy.

The technician consistency implementation and its docs are now integrated into
`origin/main` under the owner's explicit request to put everything in main.
This includes feature history through `c3ea5cf`: selected-language voice sessions,
persistent profile access, hands-free pause/end, invitation outcomes and resend,
and session/auth fixes. Start every new task from freshly fetched `origin/main`.
Older feature worktrees are historical, not the starting point. This publication
does not deploy the changes; staging still runs the earlier release below.

Read [the implementation checkpoint](ux/technician-consistency-implementation.md)
first for exact behavior, passing checks, live-test limits and rollout steps;
then read the architecture, applicable folder rules and your assigned task.
The planning review is historical. SMTP credentials are not in git. Native-script
catalogues/additional languages and physical-phone/noise acceptance remain open.
Do not deploy, seed staging, promote or send live email without the owner.

Example fresh task worktree (replace TASK with your task name):

```bash
git fetch origin
git worktree add -b codex/TASK ../fieldsure-TASK origin/main
```

Local validation before publication: lint/type checks, 1,034 Python tests,
323 Web tests and production build passed. These results are local verification;
remote CI is not asserted. Keep changes scoped and record new decisions in docs.


State on 4 Dec 2026, after the UX Release 1, enterprise UI, mic path and language work were merged. Main is the single source of truth. Nothing important lives only in a chat or a tool's memory.

## Current state

**Code (all on `origin/main`)**
- M1 to M4 code is merged: deterministic rules R01 to R11, revision-bound manager approval, server-written read-back and voice or tap confirmation, one-transaction commit with receipts, ordered outbox and ERP adapters, cancellation (M3, `services/core/workflows/cancellation.py`), completion and credit notes (M4), and the three screens.
- Enterprise auth: Ops-invited users, Google Sign-In verified server side, role-isolated `/tech`, `/manager`, `/ops`, refresh cookie plus in-memory access token, migrations up to `0005`. See change request 17.
- UX Release 1 (Web and Voice): one-screen technician job view with a pinned action bar, plain copy in en, hi-en and te-en, cues (vibration, tones, wake lock), manager card on a phone, ops Live and Team tabs, speech rules for short turns, waiting for the manager keeps the session open. Details in `docs/ux/` and the runbook sections "Web UX Release 1" and "Voice UX release 1".
- Enterprise UI pass: design tokens and shared components, tables that stack below 640 px, rebuilt manager, ops and sign-in screens. `docs/ux/design-system.md` and `docs/ux/ui-retrospective.md` (measured defects before and after).
- Microphone path: the mic starts before the socket, no audio is sent before hello, each mic problem is named, and a live level bar is on the technician screen. The "beep" the owner heard was the fake voice server's 440 Hz reply tone, not a broken mic. See "Testing voice locally and on a phone" in the runbook.
- Language support study: `docs/ux/language-support.md` (coverage, measured table, recommendation).
- Profile and sign-out: technicians use the persistent top header avatar during onboarding, home and jobs. Profile includes language, settings and Sign out; the bottom onboarding sign-out button is removed. Manager and Ops retain their top name menu.
- Current implementation checks: Ruff/mypy, 1,034 Python tests (including real Postgres and fake ERP), 323 Web tests, Web lint/type checks and production build passed. Earlier dated counts below are historical.

**M3 is in main.** Commit `6b8e666` ("complete Core, Voice, and Worker cancellation with T01-T24/E01-E06 audit") is merged: the cancellation ledger (migration `0004_cancellation_ledger.py`), `propose_cancellation`, the atomic compensation commit with `LINES_CANCELLED` receipts and the manager FYI, schema 2 `cancel` outbox snapshots, and the ERP adapters `release_quantity` and `amend_quotation` (fake and ERPNext). T12, T21, T22 and E01 to E06 map to tests in `docs/M2-M3-HANDOFF.md`. On 4 Dec 2026 the full suite passed on real Postgres: 934 tests (integrity, ERP, voice, unit). What remains for M3 is live acceptance (real ERPNext with the `fieldsure_last_event_id` marker field and permissions, see `erp/` and `docs/M3-CONTRACT.md`), not code.

Spoken-quantity check: `propose_cancellation` and `apply_draft_patch` both compare the quantity the model passes with the technician's last finished utterance (`last_utterance`, `parse_quantity`) and answer CLARIFY on a clear conflict (`services/core/voice/tools.py`, `tests/voice/test_spoken_quantity.py`). It is deliberately fail open: with no captured speech, no quantity in the speech, or a unit that matches no patched part, the call goes on and the read-back plus the technician's confirmation decide. A stricter fail-closed design (per-turn evidence in the reducer) was drafted in the `fieldsure-codex-voice-m3` worktree and kept on branch `wip/codex-m3-voice`; it was not merged because it rewrites the gateway and reducer and could not be checked against live Gemini speech. Take it up only together with a live audio run.

**Staging (`vaani-field-copilot-2026`, `asia-south1`)**
- Core: https://fieldsure-core-staging-xp27dk4rhq-el.a.run.app and worker: https://fieldsure-worker-staging-xp27dk4rhq-el.a.run.app. The earlier "404" was Cloud Run reserving `/healthz`; the deploy now probes `/v1/auth/config`.
- Staging runs Cloud Build `a41c58f9` (SUCCESS, core, worker and web all on that tag), cut from main at `47ca316` on 4 Dec 2026. It was seeded with the synthetic demo data the same day (`make seed-staging`). Web: https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app (page, SPA routes, proxy to Core and demo login checked; Google Sign-In confirmed working by the owner after the origin was added to the OAuth client). Anything merged to main after `47ca316` reaches staging only with the next `make deploy-staging`.
- The web service `fieldsure-web-staging` (nginx with the built app, proxying `/v1` to Core so the refresh cookie is first party) is built by Cloud Build and deployed by `deploy.sh`; see the runbook section "Web service on Cloud Run". Demo login is on in staging only (`DEMO_LOGIN_ENABLED`); the deploy script refuses it for prod.
- Never run `make deploy-staging`, `make seed-staging` or `make promote` without the owner.

## What is still open

Owner decisions:
1. **T-8** (default the only in-stock source for a line; changes R07): approve or reject. Plan in `docs/ux/implementation-plan.md`.
2. **T-9** (shorter single-language read-back): needs native review of the wording (`docs/ux/native-review-list.md`) and an audio replay first. Risk high; do not ship before that.
3. CR18b preferred-language context is implemented in main. CR18's optional reducer near-confirm hint event remains proposed; the unsupported model hint instruction was removed. See change requests 18 and 18b.
4. UI choices: Approve and Reject stacked on a phone and side by side from 640 px; nav labels "Approvals" and "Operations"; dark theme is not built.
5. Language claim for the submission: Hindi, Telugu and English; Tamil experimental or left out (`docs/ux/language-support.md`).
6. Done on 4 Dec 2026: the staging web URL is an authorised JavaScript origin of the OAuth client and Google Sign-In works. A new web URL (for example prod) needs the same console step; also `http://localhost:5300` and `http://localhost:5173` for local sign-in.
7. `make deploy-staging` reads `GOOGLE_OAUTH_CLIENT_ID` and `BOOTSTRAP_OPS_EMAILS` from the environment or from `.env` in the directory it runs from, and a git worktree has no `.env`. Without them Google Sign-In is off on staging (`/v1/auth/config` shows `google_client_id: null`). Copy or export them first, and remove the copy afterwards.

Known issues and gaps:
- The agent once said "Manager ko bhej diya" while the draft stayed open, so `request_approval` did not move it. Not reproduced or fixed. Investigate in Voice and Core (`services/core/voice/tools.py`, `services/core/workflows/tools.py`).
- M2 live gate is open: a real Gemini audio run of the full flow, Telugu wording review by a native speaker, speaker and plant-room noise measurements, live ERPNext acceptance.
- Change request 8 (live stock refresh) is open.
- Gemini transcripts sometimes contain `<no speech>{pause}` text and once a leaked sentence; neither is filtered yet.
- Release 2 UX items (T-13 to T-15, T-18, M-3) need one protocol change request first.
- Not built yet: M5 polish and proof (noise matrix, scorecard, demo video) and M6 submission.

Housekeeping:
- Merged work that can be removed by the owner: Claude worktrees and branches `claude/core-m2-860686`, `claude/voice-m2`, `claude/web-m2`, `claude/worker-m2`, `claude/ux-web-r1-a16c00`, `claude/ux-voice-r1-941aeb`, `claude/ui-enterprise-c23800`, `claude/mic-path-181f27`, `claude/languages-f36acb`, `impl/core-m1`, `ux/release-1`, `ux/integration-2`, `fix/staging-deploy`. Older `codex/*` worktrees include superseded drafts. The technician consistency work through `c3ea5cf` is integrated into main; preserve unrelated unmerged work and use origin/main for new tasks.
- The owner's personal email was in older commits. Docs and tests now use `ops.owner@example.com`; the real value lives only in the git-ignored `.env` (`BOOTSTRAP_OPS_EMAILS`). Git history still has it, so check before making the repository public.

## How to run it locally

```
make db-up && make migrate && make reset-demo
.venv/bin/uvicorn services.core.app.main:app --port 8000      # DEMO_LOGIN_ENABLED=true for demo logins
make web-install && cd apps/web && npm run dev                # CORE_URL=http://localhost:8000 by default
```
Log in as Ravi (technician), Suresh or Priya (manager) or Ops Desk. Use `localhost`, not a LAN address, for the microphone. The runbook has the full recipe, the fake voice server and the phone test.

## Documents, in reading order
`AGENTS.md`, this file, `docs/architecture.md`, `docs/design.md`, `docs/spec-v4.2.md`, `docs/milestones.md`, `docs/api.md`, `docs/change-requests.md`, `docs/runbook.md`, `docs/M2-M3-HANDOFF.md` and `docs/M3-CONTRACT.md` (cancellation), and `docs/ux/` (technician, manager and ops UX reviews, implementation plan, design system, retrospective, language support, native review list, static prototype).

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


## Technician consistency planning review, 4 Dec 2026

The owner requested a plan before implementation for selected-language voice,
visible technician profile/sign-out, native language support and occupied-hands
use. See [the findings and build plan](ux/technician-consistency-plan.md).
Source tracing found a hardcoded Hinglish first greeting, no profile language in
Live session context, asynchronous onboarding preference save without a visible
failure state, and the technician excluded from the shared profile header.
The plan proposes one language policy, a persistent profile header and separate
noise/hands-free choices. Product code and frozen interfaces are unchanged;
CR18 remains proposed. This review did not run live audio or deploy.


Invitation-email follow-up: the same planning review now includes missing invite
mail (section 10). Read-only verification found all six SMTP/public-URL keys in
local `.env` but none configured on the Core staging service template. Core
therefore chooses the no-op notifier; the Ops UI also ignores the email-send
result. The plan covers deployment secret bindings, correct public links,
truthful send status and reviewed resend behavior. No messages or deployments
were performed.


## Technician consistency implementation, 4 Dec 2026 (not deployed)

Read [the implementation checkpoint](ux/technician-consistency-implementation.md)
for the implementation now integrated into main, behavior, checks and rollout.
It implements the reviewed language/profile/hands-free/invitation plan, atomic
language-change fencing, and long-session auth/event-stream recovery. Lint,
1,034 Python tests and 323 Web tests/build passed. Real Gemini greetings and
session controls were exercised with synthetic audio in English/Hindi/Telugu;
see the measured limits, including a misrecognized Telugu command. Supplied SMTP
credentials passed TLS authentication, but no email was sent. No cloud deployment,
seed or promotion was run. Native-script catalogues/additional languages still
need review and end-to-end safety/audio readiness before adding picker entries.
