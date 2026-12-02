# FieldSure: full build design and plan

Source of truth for structure and plan. Safety and data details are in `spec-v4.2.md`. Deadline: this weekend (exact cut-off to confirm). One developer (the architect and reviewer) with Claude agents building.

## 1. Scope (everything is in; nothing is cut)
- Voice: Gemini Live native audio, Hinglish and Telugu-English, barge-in that flushes playback, spoken corrections, push-to-talk, 2-minute silence timeout, daily usage cap.
- Understanding: Indian number words (dhai 2.5, dedh 1.5, paune X = X-0.25, sawa X = X+0.25, saadhe X = X+0.5, rendunnara 2.5), part aliases, embedding suggestions for unknown part names, clarifying questions for ambiguous parts and out-of-range quantities.
- Rules R01 to R11: assignment, part resolution, quantity bounds, coverage, repeat repair within 90 days, stock availability, stock sources (van, depot, procurement), technician cap (3,000 rupees cumulative per visit), client pre-approval cap (8,000 rupees), approval and confirmation match, idempotency.
- Human in the loop: manager approval screen, approvals bound to draft version and hash, superseded approvals greyed out, manager notice on cancellations.
- Safety: server-written read-back, voice confirmation ("haan confirm") with tap and push-to-talk fallbacks, one-transaction commit, idempotent receipts, stale-version and stale-turn rejection, row-locked stock.
- Lifecycle: authorise, complete (actual parts vs authorised, discrepancy flagged), cancel before use, credit note after use.
- Live ERP (ERPNext): stock read before rules, reservation, quotation, maintenance visit on authorise, stock issue and invoice on completion, release on cancel, credit note on dispute, reconciler, no duplicates.
- Reports: English service report and one-line root cause (Gemini Flash), attached to the visit, PDF.
- Visibility: live trace screen with DB before/after, ERP panel, latency badges, stress buttons.
- Evidence: noise programme, integrity tests, ERP tests, ablation, manual baseline, scorecard.
- Operations: CI/CD, staging and prod, monitoring, alerts, backups, runbook.

## 2. Architecture
Three Cloud Run services in asia-south1:
- `fieldsure-core`: voice gateway, workflow API, rules, approvals, confirmation, commit, event bus, cost meter. Voice and workflow share a process so every Gemini tool call reaches the rules with no network hop.
- `fieldsure-worker`: ERP sync, report generation, reconciler. Called by Cloud Tasks and Cloud Scheduler only (OIDC).
- `fieldsure-web`: static React app (Vite) with `/tech`, `/manager`, `/ops`.

Data: Cloud SQL Postgres 16 (`fieldsure-db`, databases `fieldsure_prod` and `fieldsure_staging`). Events: Postgres LISTEN/NOTIFY to SSE. Platform: Secret Manager, service accounts (no API keys), Artifact Registry, Cloud Build, Logging, Trace, Monitoring. AI: Gemini Live on the Gemini Enterprise Agent Platform (formerly Vertex AI), Gemini Flash for reports, text embeddings for part suggestions.

Rule that shapes everything: Gemini proposes, our code decides. The model can only call our tools.

## 3. Components
A Voice gateway (core). B Workflow API (core). C Understanding (core). D Rules engine (core). E Approvals and confirmation (core). F Commit service (core). G Event bus (core). H Cost meter (core). I ERP adapter (worker). J Outbox dispatcher (worker). K Report generator (worker). L Reconciler (worker). M Web app. N Test and evaluation suite.

## 4. Key flows
1. Authorise (hero): open WO, refresh stock from ERP, speech becomes draft v1, corrections bump the version, `validate_draft` returns findings, technician chooses a source, manager approves exact (version, hash), server injects "approved", read-back, "haan confirm", commit, receipt spoken, worker creates ERP reservation, quotation and visit.
2. Correction after approval: patch bumps version, old approval superseded, confirmation window closes, new approval if needed, confirms aimed at the old version are rejected.
3. Cancel before use: cancel the draft line, read-back, confirm, release reservation, revise estimate, notify manager.
4. Complete: actual parts, compared to authorised; excess recorded as a fact and sent to the manager, never billed automatically; confirm, reservations become stock issues, invoice, report.
5. Dispute after use: credit note request, manager approval, credit note in ledger and ERP; consumed stock stays consumed.
6. ERP trouble: slow or down before rules, use stock mirror if under 60 s old and say so, else ask to wait. Down after commit, receipt stands, Cloud Tasks retries, screen shows "ERP pending". Timeout where ERP saved, look up by event id, no duplicate.

## 5. Frozen interfaces (M0)
Database schema (`services/core/db/schema.sql`), model tools and Pydantic models (`services/core/domain/contracts.py`), events (`services/core/domain/events.py`), ERP adapter (`services/worker/erp/base.py`), HTTP and WebSocket API (`docs/api.md`).

## 6. ERPNext mapping
Seed once: company "CoolServ Hyderabad (demo)", warehouses (van V-17, Madhapur depot), items PT-01, EV-01, RF-410A, customer, serial no VRF-02, opening stock. Before rules: read Bin. Authorise: Stock Reservation Entry per line, Quotation for billable lines, Maintenance Visit. Cancel: cancel reservation, amend quotation. Complete: Stock Entry (material issue), Sales Invoice, visit completed, report attached. Credit note: Sales Invoice return. Custom field `fieldsure_event_id` on each record; adapter searches before creating. First hour: prove each record type can be created and cancelled through the API; if not, use the documented alternative (for example Material Request).
Hosting: Frappe Cloud trial; fallback official Frappe Docker on an e2-medium VM.

## 7. Testing
Unit (normaliser, every rule with negatives, hash, read-back text, ERP adapter on a fake). Integrity T01 to T28 on real Postgres. ERP E01 to E06 on real ERPNext (down, slow, timeout-but-saved, rejected, changed directly, out-of-order cancel). Noise: 5 profiles (chiller, cooling tower, DG set, pump room with alarms, busy site) x 4 levels (+20, +10, +5, 0 dB) x 36 scenarios x 2 to 4 speakers, plus 20 live speaker-played DG-noise runs. Ablation (same model, tools write directly, no version binding). Manual baseline (5 to 10 timed tasks). Smoke test after every deploy. Scorecard: saved exactly as spoken per noise cell, clarification rate, wrong saves (0 of N), median and p95 time to first reply, barge-in stop time, backend decision time, ERP sync time, cost per request, total spend.

## 8. Operations
Staging and prod as separate Cloud Run services on one Cloud SQL instance. Cloud Build on `main`: lint, unit, integrity (Postgres container), build, deploy staging, smoke, promote with traffic switch; rollback by shifting traffic. Secrets in Secret Manager. One service account per service. Cloud SQL private connection; worker not public. Structured JSON logs with `correlation_id`; OpenTelemetry to Cloud Trace; dashboard (first-reply latency, errors, live sessions, Gemini minutes, outbox backlog, ERP failures, cost today). Alerts: error spike, outbox backlog over 20, ERP sync failure, Gemini daily cap at 80 percent, budget at $25, $50, $75. Daily backups. Runbook in `docs/runbook.md`. Scaling: core min 0 during the week, min 1 from Saturday evening through judging, max 5.

## 9. Cost (about $45 of $100)
Gemini Live dev and rehearsals about $22; noise matrix about $6; Flash and embeddings about $1; Cloud SQL about $5; Cloud Run about $6; build, registry, tasks, scheduler, logging about $3; ERPNext $0 on trial. Guards: budget alerts, daily Gemini cap in code, silence timeout, no Gemini or ERP calls in unit tests.

## 10. One developer, several agents
Four agents (Core, Voice, Worker and platform, Web and evidence), each in its own git worktree, at most three at a time. Interfaces in section 5 are the contract. Tests are the reviewer; the architect reads the save path (rules and commit) line by line. Merge order: core, voice, worker, web. Redeploy staging and run smoke after each merge.

## 11. Milestones
M0 foundations (repo, CLAUDE.md, frozen interfaces, GCP project, ERPNext seeded, Gemini Live spike). M1 walking skeleton on staging. M2 safe authorisation with manager approval, commit, ERP reservation. M3 full voice safety and cancellation. M4 completion, credit note, report, reconciler, noise matrix and ablation. M5 polish and proof. M6 freeze, three clean rehearsals, submit. Every milestone ends with a working deploy.

## 12. Risks
Live API tool calling and event injection (fallback: `await_event` tool). ERPNext trial limits (fallback VM, alternative record types). Heavy-noise confirmation (push-to-talk and tap exist). Telugu-English quality (custom vocabulary, fallback model, honest reporting). Late integration (frozen interfaces, merge every few hours). Credits (caps and alerts). Fatigue (nobody codes past 2 am; Sunday is rehearsal only).
