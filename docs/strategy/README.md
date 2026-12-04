# Strategy documents (4 Dec 2026)

Independent strategy and architecture review of `origin/main` at `6367d4e`. No product code was changed. Nothing here has been run on staging; the only thing executed was a compile check of the draft analytics views on a scratch Postgres 17 (empty data).

| File | What it answers |
|---|---|
| [usp-and-pitch.md](usp-and-pitch.md) | The USP, ranked candidates, the 90 second demo, the three claims a judge can verify live |
| [data-and-analytics.md](data-and-analytics.md) | English text plus structured events as analytics, privacy rules, draft views, change request drafts |
| [flows-and-pain-points.md](flows-and-pain-points.md) | Nine flows with failure branches; enterprise pain points with status, cheap fix and owner |
| [scale-and-stress-plan.md](scale-and-stress-plan.md) | Bottlenecks from the code, six tests, targets (proposals), cost control, what to record |
| [enterprise-integration.md](enterprise-integration.md) | ERP adapters, SSO, webhooks, service identity, tenancy, audit: exists, small add or roadmap |

## The answer in five lines

1. The USP is **a voice agent that is allowed to touch money**: the model proposes, the server decides, approvals bind to version and hash, confirmation is a server-side gate, commit is one transaction, ERP writes go once through an outbox. Translation is Gemini's; the authority layer is ours.
2. Three claims are checkable live: a correction after approval voids the approval; the model cannot approve or commit and a retry never duplicates; the ERP record is created once. The third needs the live ERPNext gate closed.
3. Two proofs are missing and cost little: the **ablation result** (code exists in `eval/ablation.py`, no result is recorded) and the **live ERPNext run**.
4. Most analytics need no transcript. Seven views over existing tables answer repeat repairs, parts demand, approval latency, coverage and sync lag. Compile-tested only.
5. The first scale limits are probably **database connections** and the **per-event database check in the event stream**, not CPU. Unmeasured; the stress plan finds out for little money without calling Gemini or ERPNext.

## Top 10 actions, by value over effort, before the deadline

Effort is an estimate for one person with an agent. Owner area in brackets.

| # | Action | Value | Effort | Why now |
|---|---|---|---|---|
| 1 | **Run the ablation and record N and the result in `docs/runbook.md`** (Web/evidence, `eval/ablation.py`) | Very high | Hours | It turns claim 1 from "we say so" into a measured comparison. Code already exists. |
| 2 | **Close the live ERPNext acceptance gate**: authorise, duplicate retry, cancel on the real instance (Worker) | Very high | Owner plus half a day | The judges asked for it. Claim 3 depends on it. |
| 3 | **Rehearse the 90 second script on staging** with the stress buttons and a forced disconnect; fix what breaks (Voice, Web) | High | One day | The staging build lacks `04f753e` and `5472133` (`HANDOVER.md`); redeploy first with the owner. |
| 4 | **Write `usage_meter` and add a per-day session limit** (Voice, Core) | High | Half a day | Fills the empty "cost per workflow" scorecard cell and guards the $100 budget before any rehearsal spend. |
| 5 | **Add a "retry FAILED" Ops action for the outbox** (Worker) | High | Half a day | One rejected ERP write currently stalls later syncs of that work order with no recovery path. A judge who stops the ERP will find it. |
| 6 | **Run the cheap stress tests T1, T3 and T5** from `scale-and-stress-plan.md` (Core, Worker) | High | One to two days | Commit and claim contention is the safety story at scale; T3 will probably expose the event stream check. Record failures too. |
| 7 | **Analytics views and one Ops page** (repeat repairs, parts demand, approval latency) (Core, Web) | Medium to high | One to two days | The "data" answer for the pitch with real numbers from synthetic data. Needs CR draft A approved. |
| 8 | **Cache the event stream access check** for a few seconds, invalidate on assignment and role changes (Core) | Medium | Half a day | Do it after T3 shows the problem, not before. |
| 9 | **Run a small noise measurement**: 20 recorded plant-room clips at +10 and 0 dB through the eval harness, report N (Web/evidence, Voice) | Medium to high | One day plus recording | The judges asked for noise testing. Without it the honest line is "pending". |
| 10 | **Enterprise one-pager and slide**: the four contracts (outbox payload, adapter, identity, events), single tenant per deployment, SSO via OIDC, roadmap items marked as roadmap (docs only) | Medium | Half a day | It costs nothing in code and answers "scales and integrates" from section 6 of the brief. A generic webhook adapter is the one code item worth adding if time allows. |

Items I would not do before the deadline: shared multi-tenant, SAML, SAP or Oracle adapters, predictive analytics, a model fallback adapter, Tamil.

## Decisions needed from the owner

1. **Pitch headline.** Approve "a voice agent that is allowed to touch money" as the single USP, with data and integration as supporting points. (Alternative: lead with the data angle. I advise against it; it is not yet demonstrable.)
2. **Claim policy.** Agree not to claim: first audio under 1 second (measured 1.7 to 2.2 s), plant-room noise performance, cost per workflow, or live ERP sync, until each is measured or run.
3. **Change request drafts.** Approve or reject CR draft A (analytics schema, `text_en`, read-only role) and CR draft B (retention job) in `data-and-analytics.md`. Draft B needs the retention period (proposal: 30 days for raw text).
4. **Retention and technician analytics policy.** Per-technician time metrics are sensitive. Confirm the default of team level only (cohorts of 5 or more) and manager-only individual views.
5. **Stress testing scope.** Approve a voice seam: an environment switch that selects a scripted fake Live adapter for non-prod. Without it voice load cannot be tested on Cloud Run. Also approve a billing alert and a stop rule for staging runs.
6. **Staging redeploy.** `make deploy-staging-fast` is the owner's to run; staging does not yet have the Tech mic fix and the Ops fold.
7. **Tenancy statement.** Confirm the pitch line "one deployment per customer organisation" (change request 6 stands) rather than promising multi-tenant.
8. **Integration add-ons.** Choose at most one before the deadline from: generic webhook adapter, OIDC for Entra or Okta, audit export. My pick is the audit export (smallest, and an enterprise buyer asks for it first).

## What I could not verify

- Cloud Run behaviour (CPU per voice session, real latency), Cloud SQL `max_connections` on `db-f1-micro`, thread pool size inside the container, and the dollar cost of a staging run. All unmeasured.
- Whether CI is green on main (HANDOVER says remote CI is not asserted).
- Anything about ERPNext beyond the adapter tests and the earlier runbook notes.
- The hackathon deadline and judging rubric (`HANDOVER.md` says unconfirmed).

## Decisions recorded (4 Dec 2026)

Approved by the owner in chat:
1. The single USP headline is "a voice agent that is allowed to touch money", with data and integration as supporting points.
2. Claim policy: do not claim first audio under 1 second, plant-room noise performance, cost per workflow, or live ERP sync until each is measured or run.

Still open: decisions 3 to 8 above.
