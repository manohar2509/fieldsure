# FieldSure — Full Build: System Design and Plan

Dec 2, 2026 · @Chunduri Manohar · Team Vaani

**Update, 3 Dec 2026:** the final stack and implementation decisions (ADK voice agent, Agent Engine Sessions for agent history, Postgres for business state, reducer and gate table, ERP outbox) are in `docs/architecture.md`. Where it differs from this document on stack or implementation, `architecture.md` wins.

**Status:** For team review tonight. Everything in the v4.2 spec plus the judges' two requests is in scope; nothing is cut. Once the team approves sections 1–8 (features, architecture, components, flows, interfaces, ERP, testing, operations), we freeze them and start building Thursday morning. Deadline: this weekend (exact cut-off to confirm).

**How we fit everything into a weekend without cutting features:**

1. **Interfaces frozen first** (Thursday 9–11 am), so four people with four Claude sessions build in parallel from hour 3.
2. **Built in layers, always working:** the main branch is deployable from Thursday evening, and each layer adds features on top of a working system. Nothing waits for a big-bang integration on Sunday.
3. **Pipeline from hour one:** every merge runs tests, deploys to staging and runs a smoke test. Bugs show up within minutes, not on Saturday night.
4. **Managed services everywhere:** Cloud Run, Cloud SQL, Cloud Tasks, a managed ERPNext. We spend our time on FieldSure, not on servers.
5. **Fallbacks are features, not cuts:** push-to-talk and tap-to-confirm exist because a real plant room needs them, and they keep the demo safe.

## 1. Full feature list (all in scope)

| Area | Features |
| --- | --- |
| **Voice** | Gemini Live native audio; Hinglish and Telugu-English; interruptions that stop playback at once; spoken corrections; push-to-talk mode; 2-minute silence timeout; daily usage cap |
| **Understanding** | Indian number words (paav, sawa, dedh, dhai, paune, rendunnara…); part aliases; **embedding-based suggestions** for unknown part names; clarifying questions for ambiguous parts and out-of-range quantities |
| **Business rules** | R01–R11 as numbered in spec section 8: assignment, part resolution, quantity limits, contract coverage, coverage missing or conflicting, repeat repair inside the review window, stock with source options (van, depot, procurement), technician cap and client pre-approval cap (both **cumulative per visit**), approval match, idempotency |
| **Human in the loop** | Manager approval screen; approvals bound to draft version + SHA-256 hash; superseded approvals greyed out; manager FYI on cancellations; server events so the agent resumes after approval |
| **Transaction safety** | Server-written read-back; **voice confirmation** ("haan confirm") verified from the transcript, with push-to-talk and tap fallbacks; one-transaction commit; idempotent receipts; stale-version and stale-turn rejection; row-locked stock |
| **Lifecycle** | Repair authorisation → **completion** (actual parts used, checked against what was authorised, discrepancy flagged) → billing; **cancellation** before use; **credit note** after use |
| **Live ERP (ERPNext)** | Stock read before rules; stock reservation, quotation and maintenance visit on authorisation; stock issue and invoice on completion; reservation release on cancel; credit note on dispute; **reconciliation** job; no duplicates |
| **Content for other audiences** | English service report and one-line root cause (Gemini Flash), attached to the ERPNext maintenance visit and downloadable as PDF |
| **Visibility** | Live trace screen: every step, DB before/after, ERP panel, latency badges, stress-test buttons (stale approval, duplicate retry, last-unit race, fake approval claim) |
| **Evidence** | Noise programme (5 profiles × 4 levels, real recordings); integrity tests T01–T24; ERP tests E01–E06; direct-tool ablation; timed manual baseline; measured latency and cost per request |
| **Operations** | CI/CD with staging and production; monitoring dashboard and alerts; structured logs with correlation IDs; tracing; backups; budget alerts; runbook |

## 2. System architecture

```
 Browser                     Google Cloud (asia-south1)                                  Gemini Enterprise
                                                                                         Agent Platform
┌──────────────┐  HTTPS  ┌───────────────────┐
│ /tech        │◄────────►│ fieldsure-web      │  static React app (Vite)
│ /manager     │         └───────────────────┘
│ /ops         │  WSS    ┌─────────────────────────────────────┐  WSS   ┌──────────────────┐
│              │◄────────►│ fieldsure-core                    │◄──────►│ Gemini Live    │
│              │  REST   │  voice gateway · workflow API      │        │ Gemini Flash   │
│              │  SSE    │  rules · approvals · confirmation  │  HTTPS │ Embeddings     │
└──────────────┘         │  commit · event bus · cost meter   │───────►└──────────────────┘
                         └─────┬────────────────────┬───────────┘
                           SQL │         enqueue │
                   ┌──────────┴────────┐  ┌───┴────────────────┐   push   ┌───────────────────────┐
                   │ Cloud SQL         │  │ Cloud Tasks queue  │────────►│ fieldsure-worker      │
                   │ PostgreSQL 16     │◄─┤ + Cloud Scheduler  │          │ ERP sync · reports    │
                   └───────────────────┘  └───────────────────┘          │ reconciliation        │
                                                                     └───────────┬───────────┘
                                                                          HTTPS  │
                                                                     ┌───────────┴───────────┐
                                                                     │ ERPNext (live ERP)    │
                                                                     └───────────────────────┘
 Platform: Secret Manager · IAM service accounts · Artifact Registry · Cloud Build · Logging · Monitoring · Trace
 Laptop: noise test harness, baselines → stream audio through fieldsure-core like a real technician
```

**Why three services, not one or ten:**

- **fieldsure-core** keeps the voice gateway and the workflow in one process, because every tool call from Gemini goes straight into the rules and the commit. A network hop there would add latency on every turn.
- **fieldsure-worker** is separate because ERP calls and report generation are slow, can fail, and must retry without blocking a conversation. Cloud Tasks gives retries and backoff for free; Cloud Scheduler runs the sweep and the reconciliation.
- **fieldsure-web** is static files, so it scales to zero and costs nothing.

**The rule that shapes everything:** Gemini proposes, our code decides. The model can only call our tools. It never writes to the database, never computes money, never approves.

## 3. Components

| # | Component | Lives in | Responsibility | Key design choices |
| --- | --- | --- | --- | --- |
| A | Voice gateway | core | One Gemini Live session per technician; audio relay; playback flush on interruption; turn and session fencing; server-event injection; transcript capture for confirmation; daily cap; silence timeout | Thin model adapter so the Live model can be swapped; no business logic |
| B | Workflow API | core | REST endpoints; the tool handlers; draft state machine and versions | Every tool call carries `expected_version`; stale calls get `STALE_VERSION` / `STALE_TURN` |
| C | Understanding | core | Number-word normaliser; alias lookup; embedding search for unknown part names; clarification prompts | Embeddings precomputed for the catalogue at seed time and kept in Postgres; suggestions always confirmed by the technician |
| D | Rules engine | core | R01–R11, including cumulative per-visit caps | Pure functions over a snapshot; money in paise, quantities in grams |
| E | Approvals and confirmation | core | Approvals bound to draft + version + hash; read-back text; confirmation windows; transcript matching for "haan confirm"; tap and push-to-talk fallbacks | Window arms only after read-back playback ends; any change closes it |
| F | Commit service | core | Authorise, complete, cancel and credit-note operations, each in one transaction with fixed lock order; receipts; outbox rows | Unique operation ID; retry returns the same receipt |
| G | Event bus | core | Pushes every step to the three screens over SSE | Postgres LISTEN/NOTIFY, so the trace is real data |
| H | Cost meter | core | Counts Gemini audio and text tokens per session; per-request cost; daily cap | Feeds the scorecard and the budget guard |
| I | ERP adapter | worker | Stock read, reservation, quotation, maintenance visit, stock issue, invoice, credit note; cancel; lookup-before-create | One interface, ERPNext implementation; another ERP is a new class |
| J | Outbox dispatcher | worker | Takes outbox rows (via Cloud Tasks), calls \[I\], marks SYNCED or FAILED, alerts | Ordered per work order by version |
| K | Report generator | worker | English service report and root cause from the receipt with Gemini Flash; PDF; attaches it in ERPNext | Built from the saved receipt, never from free conversation, so it can't invent prices |
| L | Reconciler | worker | Every 5 minutes, compares our reservations with ERPNext's and flags drift | Shows on the ops screen |
| M | Web app | web | `/tech`, `/manager`, `/ops` | React + Vite, served as static files |
| N | Test and evaluation suite | repo + laptop | Integrity tests, ERP tests, noise harness, ablation, manual baseline, smoke test | Runs in CI where it can; noise runs from a laptop |

## 4. Key flows

**4.1 Authorise a repair (hero).** Technician opens WO-4412 → \[I\] refreshes stock for the job's parts → speech becomes draft v1 ("teen kilo" → 3,000 g) → interruption flushes playback; corrections make v2 (valve removed) and v3 ("rendunnara kilo" → 2,500 g) → `validate_draft`: covered sensor, repeat repair 19 days ago, sensor only at the depot, gas ₹8,000 over the technician cap but within the client pre-approval → technician picks the depot (v4) → manager approves v4 → server injects "approved" → read-back → "haan confirm" matched from the transcript → \[F\] commits → agent speaks the receipt → \[J\] creates the ERPNext reservation, quotation and maintenance visit → ops screen shows SYNCED.

**4.2 Correction after approval.** "Ruko, gas sirf do kilo" during read-back → v5, the v4 approval is superseded, the window closes → ₹6,400 still needs the manager → new approval → any confirm aimed at v4 is rejected.

**4.3 Cancel before use.** "Client ne gas mana kar diya, cancel karo" → cancel draft on that receipt line → read-back, confirm → reservation released (on-hand unchanged), estimate revised → ERPNext reservation cancelled, quotation amended, manager notified.

**4.4 Complete the repair.** "Sensor badal diya, do kilo gas use hua, testing ho gayi" → completion draft with actual quantities → \[D\] compares with what was authorised; anything above it is recorded as a fact and sent to the manager, never billed automatically → confirm → reservations become stock issues; work order moves to completion review → ERPNext stock issue and invoice → \[K\] writes the English report and attaches it.

**4.5 Dispute after use.** Client disputes the gas after it was used → credit-note request → manager approves → credit note in our ledger and in ERPNext; consumed stock stays consumed.

**4.6 ERP trouble.** Slow or down before rules → use the stock mirror if under 60 s old and say so; otherwise ask the technician to wait. Down after commit → the receipt stands, Cloud Tasks retries, the screen shows "ERP pending". A timeout where ERPNext actually saved → lookup by event ID, no duplicate.

## 5. Interfaces frozen Thursday 11 am

1. **Database schema** (v4.2 tables + `stock_mirror`, `part_embeddings`, `completions`, `credit_notes`, `usage_meter`). Money in paise, quantities in base units.
2. **Model tools:** the nine from v4.2 plus `propose_completion` and `propose_credit_note`. No save tool.
3. **API:** `WS /v1/voice`; jobs, drafts, approvals, confirmations (tap), receipts, reports; `GET /v1/events` (SSE); admin reset and stress endpoints; worker endpoints `/tasks/sync`, `/tasks/report`, `/tasks/reconcile` (Cloud Tasks only, OIDC-checked).
4. **Event names:** `draft.patched`, `voice.interrupted`, `rules.evaluated`, `approval.requested|decided|superseded`, `confirmation.window|accepted`, `commit.done|rejected`, `erp.sync`, `report.ready`, `latency.sample`, `cost.sample`.
5. **ERP adapter interface:** `get_stock`, `reserve`, `release`, `create_quotation`, `upsert_visit`, `issue_stock`, `create_invoice`, `create_credit_note`, `find_by_event_id`.

## 6. ERPNext integration

| Our operation | ERPNext records |
| --- | --- |
| Seed (once) | Company, warehouses (van V-17, Madhapur depot), items (PT-01, EV-01, RF-410A), customer, serial no VRF-02, opening stock |
| Before rules | Read Bin (actual and reserved quantity) |
| Authorise | Stock Reservation Entry per line; Quotation for billable lines; Maintenance Visit |
| Cancel | Cancel the reservation; amend the quotation |
| Complete | Stock Entry (material issue) from the reserved warehouse; Sales Invoice for billable lines; visit completed; report attached |
| Credit note | Sales Invoice return against the original invoice |

**Hosting:** Frappe Cloud trial (managed, ready in minutes). Fallback within an hour: the official Frappe Docker stack on a Compute Engine e2-medium.

**First hour Thursday:** prove each record type above can be created and cancelled through the API on our instance. Where one can't, choose the documented alternative (for example Material Request instead of a reservation) before 11 am.

**No duplicates:** each record carries a custom field `fieldsure_event_id`; the adapter searches before it creates.

## 7. Testing and evidence

| Layer | What | Pass bar | Runs where |
| --- | --- | --- | --- |
| Unit | Normaliser (every rule + negatives), rules R01–R11, hash, read-back text, ERP adapter with a fake ERP | All green | CI on every push |
| Integrity | T01–T24 from v4.2 on real Postgres, plus completion and credit-note cases (T25–T28) | All green; no mocked locks | CI (Postgres container) |
| ERP | E01–E06 against the real ERPNext: down, slow, timeout-but-saved, rejected, changed directly, out-of-order cancel | All green | Nightly + before demo |
| Voice and noise | 5 profiles (chiller, cooling tower, DG set, pump room with alarms, busy site) × 4 levels (+20, +10, +5, 0 dB) × 36 scenarios × 2–4 speakers; plus 20 live runs with a speaker playing DG noise | 0 wrong saves; results reported per cell with N | Laptop harness |
| Ablation | Same model and audio, tools writing directly, no version binding: run the stale-approval and duplicate-retry cases | Report the difference honestly | Laptop harness |
| Manual baseline | 5–10 tasks done with a form + simulated coordinator call, timed | Report time and errors side by side | Team, Saturday |
| Smoke | Scripted hero flow against staging (fake audio, tap confirm), must end with ERPNext records | Must pass to promote to production | CI after deploy |

**Scorecard we'll publish:** saved exactly as spoken (per noise cell), clarification rate, wrong saves (0 / N), median and p95 time to first reply, barge-in stop time, backend decision time, ERP sync time, cost per request, total spend.

## 8. Operations: how it runs like a real product

| Area | Setup |
| --- | --- |
| **Environments** | `staging` and `prod` as separate Cloud Run services sharing one Cloud SQL instance with separate databases; separate ERPNext companies or sites if the trial allows |
| **CI/CD** | GitHub → Cloud Build trigger on `main`: lint → unit → integrity tests (Postgres container) → build images → deploy to staging → smoke test → promote to prod with a traffic switch. Rollback = shift traffic to the previous revision |
| **Config and secrets** | Secret Manager for DB password, JWT key, ERPNext API key; everything else in env vars; no secrets in the repo |
| **Identity** | One service account per service: core (Agent Platform user, Cloud SQL client, Cloud Tasks enqueuer, secret accessor), worker (Cloud SQL client, Agent Platform user, secret accessor), Cloud Tasks invoker for the worker. Gemini via service identity, no API keys |
| **Network** | Cloud SQL private connection; worker not public (Cloud Tasks OIDC only); JWT roles on every API; rate limit on voice sessions |
| **Observability** | Structured JSON logs with `correlation_id` per request; OpenTelemetry traces to Cloud Trace; Monitoring dashboard: first-reply latency, errors, live sessions, Gemini minutes, outbox backlog, ERP failures, cost today |
| **Alerts** | Email on: error rate spike, outbox backlog > 20, ERP sync failure, Gemini daily cap at 80%, budget at $25 / $50 / $75 |
| **Data** | Cloud SQL automatic daily backups; seed and reset scripts; synthetic data only |
| **Runbook** | One page in the repo: how to deploy, roll back, reset the demo, rotate keys, what each alert means |
| **Scaling** | core: min 0 during the week, min 1 from Saturday evening through judging; max 5; worker and web scale to zero |

## 9. Cost: $100 credits

| Item | Estimate for the weekend + judging week |
| --- | --- |
| Gemini Live (development, rehearsals, \~200 full sessions) | $22 |
| Gemini Live (noise matrix, \~1,500 single-utterance runs) | $6 |
| Gemini Flash + embeddings | $1 |
| Cloud SQL (smallest tier, two databases) | $5 |
| Cloud Run (3 services × 2 environments, mostly scaled to zero) | $6 |
| Cloud Build, Artifact Registry, Tasks, Scheduler, Logging, Monitoring | $3 |
| ERPNext | $0 on the Frappe Cloud trial; about $5 if we fall back to our own VM |
| **Total** | **about $45** (rough, list prices); **$55 left** for reruns during judging |

Guards: budget alerts, a daily Gemini cap in code, silence timeout, no Gemini or ERP calls in unit tests.

## 10. One developer, several Claude agents

You are the only person on the team, so the plan treats you as **architect, reviewer and integrator**, and Claude agents as the developers.

**How the agents work in parallel:**

- One repo, several **git worktrees** (one folder per branch), each with its own Claude Code session. Each agent owns one track and only touches its own folders.
- The frozen interfaces (section 5) are the contract between agents. An agent that needs an interface change stops and asks you.
- **Tests are your reviewer.** You don't read every line; you check that the tests describe the right behaviour, CI is green, and the demo flow works on staging. You read the save path (rules, commit) line by line, because that's what judges praised.
- Merge order each round: core → voice → worker → web. After each merge, staging redeploys and the smoke test runs.

| Agent | Owns (folders) | Delivers |
| --- | --- | --- |
| **Agent 1: Core** | `services/core/domain`, `services/core/db`, `services/core/workflows`, `tests/integrity` | Schema, workflow, rules, approvals, commit (all four operations), T01–T28 |
| **Agent 2: Voice** | `services/core/voice`, `tests/voice` | Live gateway, interruptions, fencing, event injection, voice confirmation, push-to-talk, cost meter, understanding (normaliser, aliases, embeddings) |
| **Agent 3: Worker and platform** | `services/worker`, `erp/`, `infra/`, `tests/erp` | ERP adapter, outbox, reports, reconciler, E01–E06, Cloud Build, IAM, monitoring, runbook |
| **Agent 4: Web and evidence** | `apps/web`, `eval/` | Three screens, noise harness, ablation, scorecard, README |

Run at most **three agents at a time** so you can keep up with reviews: Core and Voice and Worker in the day, Web and Evidence alongside whichever is waiting on review.

**Your own jobs (only you can do these):** create the accounts and the repo; give the agents the spec; record your own voice clips and ask 1–3 friends or family for Hindi and Telugu clips; review the save path; run the rehearsals; record the video; submit.

**Repo rules (CLAUDE.md):** read `docs/` before touching domain code; the model never writes money or approvals; tests on real Postgres for the save path; Gemini and ERPNext faked in unit tests; stay inside your own folders; small commits; `make test` before saying done; no new paid resources.

## 10b. Portability

We deploy on Google Cloud now and may move later. The rules (also in `CLAUDE.md`):

| Concern | Today on GCP | Neutral seam |
| --- | --- | --- |
| Outbox dispatch | Cloud Tasks (OIDC) | `JobQueue` interface; the outbox table in Postgres is the source of truth, so a poller also works |
| Schedules | Cloud Scheduler | Any scheduler can call the `/tasks/*` endpoints |
| Secrets | Secret Manager | Environment variables only |
| Database | Cloud SQL | Plain `DATABASE_URL` |
| Identity | Service accounts, ADC | One auth module under `platform/gcp/` |
| Logs and traces | Cloud Logging, Trace | JSON logs to stdout, OpenTelemetry |
| Model | Gemini Live and Flash | Thin model adapter; the one part that stays on Google |

Cloud-specific code sits in `services/*/platform/gcp/` and `infra/gcp/`. Domain and rules code imports no cloud SDK.

## 10a. Repo and names to create

**One repository (monorepo)** — best for a single developer with agents, one pipeline and one README for the judges.

| Thing | Name | Notes |
| --- | --- | --- |
| GitHub repo | `fieldsure` | Private while building; make public (or share with judges) at submission. Add a short description: "Voice agent for commercial HVAC repair jobs on Gemini Live, with a live ERP" |
| GCP project | `vaani-field-copilot-2026` (project number 323103140527) | Link the $100 credits billing account |
| Cloud Run services | `fieldsure-core`, `fieldsure-worker`, `fieldsure-web`, each with `-staging` | Region asia-south1 |
| Cloud SQL instance | `fieldsure-db` with databases `fieldsure_prod`, `fieldsure_staging` | Smallest shared-core tier |
| Artifact Registry | `fieldsure-images` | Docker, asia-south1 |
| Cloud Tasks queue | `fieldsure-outbox` |  |
| ERPNext site | `fieldsure-demo` on Frappe Cloud | Company "CoolServ Hyderabad (demo)" |

**Folder layout:**

```
fieldsure/
  CLAUDE.md                  rules for every agent
  README.md                  for judges: what, why, architecture, how to run, results
  docs/
    spec-v4.2.md             safety model, data model, tools, tests
    design.md                this document
    runbook.md               deploy, rollback, reset, alerts
  services/
    core/                    fieldsure-core (FastAPI)
      app/                   API routes, SSE, WebSocket entry
      voice/                 Gemini Live adapter, fencing, injection, confirmation matcher
      understanding/         normaliser, aliases, embeddings
      domain/                state machine, rules, approvals, commit, hashing
      db/                    models, Alembic migrations, seed, reset
    worker/                  fieldsure-worker (FastAPI): tasks/sync, tasks/report, tasks/reconcile
      erp/                   adapter interface + ERPNext implementation
      reports/               Gemini Flash report + PDF
  apps/web/                  React + Vite: /tech, /manager, /ops
  erp/                       ERPNext seed script, custom fields, API checks
  eval/                      noise files, mixer, corpus manifest, harness, ablation, results
  infra/gcp/                 cloudbuild.yaml, service YAMLs, IAM and budget scripts (all GCP-specific files)
  tests/                     unit, integrity (T01-T28), erp (E01-E06), smoke
  docker-compose.yml         local Postgres + all services
  Makefile                   make dev / test / deploy-staging / promote / reset
```

## 11. Schedule: built in layers, always working

| Milestone | When | Working end to end at this point |
| --- | --- | --- |
| **M0 Foundations** | Thu 11 am | Repo, CLAUDE.md, frozen interfaces, GCP project, budget alerts, ERPNext trial seeded, record types proven via API, Gemini Live spike speaking Hinglish with one tool call |
| **M1 Walking skeleton** | Thu 9 pm | Deployed to staging through the pipeline: voice → draft → rules (with ERP stock) → screens showing live events. Recordings done |
| **M2 Safe authorisation** | Fri 2 pm | Manager approval, read-back, tap confirm, commit, receipts, outbox → ERPNext reservation, quotation, visit; T01–T12 green |
| **M3 Full voice safety** | Fri 11 pm | Voice confirmation, push-to-talk, event injection, correction-after-approval, cancellation (with ERP), clarifications, embeddings; T13–T24, E01–E06 green; prod deployed |
| **M4 Full lifecycle + evidence** | Sat 6 pm | Completion, credit note, service report, reconciliation; T25–T28; noise matrix, ablation, manual baseline run; dashboard and alerts live |
| **M5 Polish and proof** | Sat 11 pm | Noise tuning applied, scorecard filled with measured numbers, demo video recorded, deck and README updated |
| **M6 Freeze** | Sun 10 am | Three clean live rehearsals on prod; submit |

**Discipline that protects the scope:** every milestone ends with a working deploy. If a milestone slips, the next layer starts on top of what works, and the owner of the slipped item gets help from whoever is ahead. Saturday night is the last time new code goes in.

## 12. Risks

| Risk | Mitigation |
| --- | --- |
| Live API tool calling or event injection behaves differently than expected | Proven in the Thursday spike; fallback is a non-blocking `await_event` tool |
| ERPNext trial limits API or a record type | Proven in the first hour; documented alternative record or our own ERPNext VM |
| Voice confirmation unreliable in heavy noise | Push-to-talk capture; tap stays available; all three are features |
| Telugu-English weaker than Hindi | Custom vocabulary; try the fallback Live model; report results honestly |
| Integration problems late | Frozen interfaces, merges every 3 hours, staging smoke test on every merge |
| Credits | About $45 planned; caps and alerts in place |
| People get tired | Shifts: nobody codes past 2 am; Sunday is rehearsal only |

## 13. Before we start: what you need to set up

- [ ] Create the GitHub repo `fieldsure` (empty, private)
- [ ] Create the GCP project, link the credits, set budget alerts at $25/$50/$75
- [ ] Enable APIs: Cloud Run, Cloud SQL Admin, Cloud Build, Artifact Registry, Cloud Tasks, Cloud Scheduler, Secret Manager, Agent Platform (Vertex AI) API
- [ ] Start the Frappe Cloud ERPNext trial (`fieldsure-demo`)
- [ ] Install locally: Git, Docker, Python 3.12, Node 20, gcloud CLI, Claude Code
- [ ] Confirm the exact submission deadline and deliverables
- [ ] Line up 1–3 people to record Hindi or Telugu clips (10 minutes each)
