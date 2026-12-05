# Milestones

Each milestone ends with a working deploy on staging and a passing smoke test. Agents: Core, Voice, Worker (worker and platform), Web (web and evidence). Times are targets for the weekend and move with the real deadline.

## Current checkpoint, 5 December 2026

Main also holds the new enterprise UI and dashboards, the action timeline, ablation, the live ERPNext gate, the delivery sweep, the flow audit fixes, the context diet and the agent name Vira. Staging runs the latest technician-flow build (`b0018e13`) with the existing seed preserved. Open: three clean rehearsal runs, live speech checks, M5 evidence and the M6 submission. Details are in `HANDOVER.md`.

The technician-flow follow-up is now merged and deployed to staging as build `b0018e13`.
The journey map and publication evidence are in `technician-flow.md`, sections 1 to 8.
The live speech, physical microphone and ERP checks remain open.

## Earlier checkpoint, 4 December 2026

Main (`be84240` or later) holds M1 to M4 code, enterprise auth, cancellation, dispatch and the open work pool, voice continuity, technician consistency, UX Release 1 and the enterprise UI. Staging runs Cloud Build `c5cfc26b` (seeded; core, worker and web). See `HANDOVER.md` for the open decisions and known gaps.

M3 code is merged (`6b8e666`, 934 tests green on 4 Dec 2026); its live ERPNext acceptance is open. See `HANDOVER.md`.

Also not done: the M2 live gate (real Gemini audio run, native Telugu wording review, noise measurements, live ERPNext acceptance), change request 8, T-8 and T-9 of the UX plan, M5 evidence (noise matrix, scorecard, demo video) and M6 submission. T12 and T21 depend on the cancellation path; T23 was dropped under change request 6. The lists below keep the original plan; they do not declare that every listed test or deployment has passed.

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


## Technician consistency follow-up, 4 Dec 2026

Completed code and documentation are integrated into main through feature
checkpoint `c3ea5cf`, under the owner's explicit publication instruction. This
adds selected-language Live sessions, persistent technician profile access,
separate hands-free controls, invitation outcome/resend recovery, and long-session
auth fixes. See `ux/technician-consistency-implementation.md` for measured checks
and limits. It does not complete M5/M6 or the live ERP/noise/native-speaker gates,
and has not been deployed. New agent tasks start from origin/main.
