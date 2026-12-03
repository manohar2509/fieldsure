# Milestones

Each milestone ends with a working deploy on staging and a passing smoke test. Agents: Core, Voice, Worker (worker and platform), Web (web and evidence). Times are targets for the weekend and move with the real deadline.

## Current checkpoint, 3 December 2026

Update: M2 was merged and pushed to main at `dcd8912`; M3 has started on
`codex/m3-integration`. [The M3 contract](M3-CONTRACT.md) proposes cancellation
interfaces for owner review (requests 15/16). Independent policy and speech fixes
can proceed while frozen changes await approval. Live M2 acceptance is still open.

M1 is merged on remote main. M2 is implemented and verified locally on
`codex/m2-integration`; staging, spoken Gemini and live ERPNext acceptance remain
open. See [the M2 to M3 handoff](M2-M3-HANDOFF.md) for the publication/merge
recommendation, verification limits, live gate and concrete M3 work split.

The lists below retain the original plan, not a declaration that every listed
test or deployment has passed. Several M3 voice safeguards and approval
supersession are already implemented in M2 and should be extended, not rebuilt.
T12 and T21 need the pending cancellation path. T23 was dropped under approved
single-tenant scope (change request 6); all other named cases need an explicit
test/evidence mapping. The M3 ERP contract must address partial reservation release
and quotation amendment before parallel implementation changes frozen interfaces.

## M0 Foundations (this PR)
Repo, CLAUDE.md, docs, frozen interfaces, stubs, CI. Human setup: GCP project and credits, budget alerts, APIs on, ERPNext trial, local tools.
Done when: PR merged, full spec and design docs in `docs/`, `make test` green, GCP and ERPNext accounts ready.

## M0b Spikes (human plus one agent, first hours)
- Gemini Live: speak Hinglish, one tool call, one injected server event. Pick the primary or fallback model.
- ERPNext: create and cancel each record type through the API (reservation, quotation, visit, stock entry, invoice, return invoice). Pick alternatives where one fails.
Done when: both results are written into `docs/runbook.md`.

## M1 Walking skeleton
- Core: DB migrations and seed (clients, contracts, parts, aliases, inventory, work orders), draft state machine, `get_job_context`, `resolve_part`, `apply_draft_patch`, event bus and SSE.
- Voice: Live session gateway, audio relay, tool dispatch for the above, barge-in flush.
- Worker: Cloud Build pipeline to staging, Cloud SQL, Secret Manager, IAM, ERP adapter read path (`get_stock`), stock mirror.
- Web: `/tech` screen with mic and live draft, `/ops` trace screen reading SSE.
Done when: on staging, a spoken request becomes a draft with live ERP stock and the trace screen shows each step.

## M2 Safe authorisation
- Core: rules R01 to R11 with cumulative caps, `validate_draft`, `choose_option`, approvals bound to version and hash, commit service, receipts, outbox rows. T01 to T12 on real Postgres.
- Voice: server-written read-back, tap confirm path.
- Worker: outbox dispatcher, ERP reservation, quotation, maintenance visit, retries.
- Web: `/manager` approval screen, receipt view, ERP panel.
Done when: one full authorisation runs end to end and creates the ERPNext records without duplicates.

## M3 Full voice safety and cancellation
- Voice: "haan confirm" from the input transcript, window arming after playback, push-to-talk, event injection (or `await_event` fallback), stale-turn and stale-session fencing, number-word normaliser, embedding suggestions, clarifying questions.
- Core: correction after approval (supersede), `propose_cancellation`, T13 to T24.
- Worker: reservation release and quotation amendment, ERP tests E01 to E06.
- Web: superseded approvals greyed out, stress buttons.
Done when: all of T01 to T24 and E01 to E06 pass; production deployed.

## M4 Full lifecycle and evidence
- Core: `propose_completion` with discrepancy flag, `propose_credit_note`, T25 to T28.
- Worker: stock issue and invoice on completion, credit note, English service report (Gemini Flash) and PDF, reconciler on Cloud Scheduler.
- Web: noise harness, five noise profiles at four levels, ablation run, manual baseline form, scorecard page, monitoring dashboard and alerts.
Done when: the noise matrix, ablation and baseline results are recorded and the dashboard is live.

## M5 Polish and proof
Noise tuning from the results, scorecard filled with measured numbers, README and runbook final, demo video recorded, deck updated, cost check against the $100.
Done when: README reproduces the demo from scratch and the scorecard has no empty cells.

## M6 Freeze and submit
No new code. Three clean rehearsals on prod, `min-instances` set to 1, submission deliverables checked against the hackathon page.
