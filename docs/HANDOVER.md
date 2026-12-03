# Handover: read this first

## Enterprise Auth & Staging Checkpoint, 4 Dec 2026

- **Completed on `codex/m3-integration`**:
  - **Enterprise Auth, Role Isolation & User Onboarding** (`9087c62`, `2f9616a`, `f96ef6d`, `b492056`):
    - Migration `0005_enterprise_auth.py`: `organizations` (`ORG-DEFAULT` / `CoolServ`), extended `users` (`org_id`, unique `lower(email)`, `phone`, `status`, `invited_by`, `created_at`, `last_login_at`), `auth_identities`, `refresh_sessions`, `technician_profiles`, `manager_profiles`.
    - Google ID token verification (`services/core/platform/gcp/google_auth.py`), portable SMTP invite notifier (`services/core/platform/email.py`, fail-open), rotating `HttpOnly` refresh cookies + 15-min in-memory access JWT, `POST /v1/auth/demo` (`DEMO_LOGIN_ENABLED=true` only), `POST /v1/me/preferences`, and Ops-only `/v1/admin/users*` + `/v1/admin/work-orders/{id}/assign`.
    - Web UI (`/login`, role-locked `/tech`, `/manager`, `/ops`, Tech voice language selector, Ops Team & Onboarding panel).
  - **Google OAuth & Local Stack**: created `FieldSure Web` OAuth Client ID (`323103140527-7s5achplherhpgbf4hpjtpftv3lved3t.apps.googleusercontent.com`), configured `BOOTSTRAP_OPS_EMAILS=chundurimanohar2509@gmail.com` and Gmail SMTP (`smtp.gmail.com:587`) in local gitignored `.env`, migrated & seeded local Postgres.
- **GCP Staging (`vaani-field-copilot-2026`, `asia-south1`)**: Cloud Build `a25fa7fb-9f19-49aa-abb6-80b6f1cb8623` passed lint, unit tests, real-Postgres integrity tests, Docker image builds/pushes, and Cloud SQL migration job `fieldsure-migrate-staging-9r7pc`. Both `fieldsure-core-staging` and `fieldsure-worker-staging` deployed (`Ready=True`, `RoutesReady=True`, Uvicorn listening on `8080`), but `*.run.app` / `*.a.run.app` requests currently return a Google Front End `404` before reaching the containers (investigate Cloud Run routing/networking in GCP console).
- **Remaining before next deploy**:
  1. Resolve the GFE `404` on `fieldsure-core-staging` in GCP Cloud Run console.
  2. Wire `GOOGLE_OAUTH_CLIENT_ID`, `BOOTSTRAP_OPS_EMAILS`, and staging-only `DEMO_LOGIN_ENABLED=true` into `infra/gcp/deploy.sh`, then re-run Cloud Build staging deploy so staging has migration `0005` and the new auth UI/API.
  3. Optionally click **Publish App** in Google Cloud Console -> Google Auth Platform -> Audience so judges can also test Google Sign-In with arbitrary Gmail accounts once invited in `/ops`.

## M3 started, 3 Dec 2026

M2 is merged and pushed to main at `dcd8912`. Local checks were rerun: 807 Python
tests, 101 Web tests, lint/type checks and Web build passed. GitHub CLI was signed
out, so remote CI was not verified. Cloud Build trigger lists returned no triggers
globally or in `asia-south1`; no cloud deployment was performed.

M3 work starts on `codex/m3-integration`. Read
[the concrete cancellation contract](M3-CONTRACT.md), requests 15/16 and
[the transition handoff](M2-M3-HANDOFF.md). The owner explicitly approved frozen
requests 15/16; cancellation implementation and numeric speech fixes are starting in new
isolated worktrees. M2 live acceptance remains open. Do not mark M3 complete or
start completion/invoicing based on this checkpoint.

## Current implementation checkpoint, 3 Dec 2026

Read [the M2 to M3 transition handoff](M2-M3-HANDOFF.md) for the merge
recommendation, verified checkpoint, outstanding live acceptance, cancellation
contract gaps and next-session instructions. It supersedes the historical starter
tasks below for deciding what to build next.

The historical M0 sections below are retained for context. M1 is merged on main at
`3bdd169`; Core, Voice, Worker and Web M2 are integrated locally on
`codex/m2-integration`. Main and the existing Claude worktrees were not changed.
M2 includes deterministic rules, revision-bound manager approval, localized
read-back, bound playback acknowledgments, voice/tap confirmation, atomic commit,
receipts, ordered outbox delivery, ERP adapters and the three connected screens.
The runbook's final integration section records the combined checks and limits.

This is a local implementation checkpoint, not a passed staging milestone. No new
cloud resource or live ERP record was created. Live Gemini/ERPNext acceptance,
Telugu wording review, real speaker/noise measurements and the submission deadline
still need verification. Worker background delivery is an explicit deployment
option; real ERP reservations require the documented Sales Order bindings.
Cancellation is M3; completion, credit notes and reports remain later milestones.
Change request 8 (live stock refresh) remains open. Do not treat the earlier
"only stubs" statements or the old starter tasks below as the current code state.

## Where things stand
Hackathon: Build with Google Gemini (Hack2Skill, YourStory, Google), Track 2, Voice-Driven Agentic Workflow. Team Vaani, one developer (Chunduri Manohar, Hyderabad, IST). Idea round passed; shortlisted on 2 Dec 2026. The weekend build deadline is not confirmed yet (check the hackathon page).

Judges asked for two things, both in scope:
1. Voice testing in louder plant-room noise (see the noise programme in `design.md`).
2. The workflow connected to a live field-service ERP (ERPNext).

Product: FieldSure, a Gemini Live voice agent for commercial HVAC AMC technicians (Hinglish and Telugu-English). Spoken repair request becomes an authorised business transaction. Positioning: safe enough to let a voice agent touch money.

## What is in this repo (M0, done)
CLAUDE.md rules, `design.md` (condensed), `spec-v4.2.md` (DIGEST only), `milestones.md`, `api.md`, frozen interfaces (`schema.sql`, `contracts.py`, `events.py`, `erp/base.py`), stubs for core and worker, tests, Docker Compose, Makefile, CI.

## What is NOT in this repo yet (do these first)
1. The full spec and full design live in Claude Docs. Export both as Markdown (Export menu) and overwrite `docs/spec-v4.2.md` and `docs/design.md`:
   - FieldSure v4.2 Final Implementation Spec: https://claude.ai/artifact/Wehs8vnQwk9c9h2uhArHQu
   - FieldSure Full Build, System Design and Plan: https://claude.ai/artifact/QX2mTBdzS2QePLmeQgwz1e
   Until then, treat the digest as incomplete. Rule numbers R01 to R11 in `contracts.py` now follow spec section 8 (checked 3 Dec 2026).
2. Implementation. Only stubs exist. No rules, no commit, no voice, no web screens, no ERP code.
3. Not verified: `tests/integrity/test_schema.py` (needs Docker; run `make test-integrity`).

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

Starter tasks for M1 (see `milestones.md`):
- Core: "Implement Alembic migrations and seed data from schema.sql, the draft state machine, get_job_context, resolve_part and apply_draft_patch, and the event bus with SSE. Only touch services/core/domain, services/core/db, tests/integrity. Every rule or behaviour gets positive and negative tests."
- Voice: "Implement the number-word normaliser and part alias matching with tests, then the Gemini Live session gateway with barge-in flush, dispatching to the core tools through contracts.py. Only touch services/core/voice, services/core/understanding, tests/voice. Use fakes; no real Gemini calls in unit tests."
- Worker: "Implement the fake ERP adapter and the ERPNext read path (get_stock) and stock mirror, then the Cloud Build pipeline. Only touch services/worker, erp, infra, tests/erp. Do not create paid cloud resources without asking."
- Web: "Build /tech, /manager and /ops against a fake API using docs/api.md. Only touch apps/web and eval."
