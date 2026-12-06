# Document index: read on demand

Reading every document costs thousands of tokens and most of it is not needed for one task. Read the two required files, then open only the section a task needs. Find a section with `grep -n '^## ' FILE` and read that range, not the whole file.

## Always read (about 190 lines)
- `AGENTS.md`: rules, ownership, frozen files.
- `docs/HANDOVER.md`: what is in main, what is staged, what is open.

## Read when the task touches it
| Task | Read | Skip |
|---|---|---|
| Safety, data model, rules R01 to R11 | `docs/spec-v4.2.md` sections for that rule | the rest |
| Code layout, layers, stack | `docs/architecture.md` section 3a, then the section you change | the rest |
| A REST route | `docs/api.md` (112 lines) | |
| S3 labour and service lines (not started) | `docs/s3-labour-lines-handover.md` | the rest |
| A frozen file | `docs/change-requests.md`: only the request you change or add | older requests |
| Run, test, deploy, measured results | the one `docs/runbook.md` section (31 sections, `grep -n '^## '`) | other sections |
| Hackathon requirements and our score | `docs/problem-statement.md` section 2, `docs/output-requirements-audit.md` | |
| What we may claim in the pitch | `docs/strategy/claims.md` | |
| Voice agent behaviour | `services/core/voice/AGENTS.md`, `docs/voice-resilience.md`, `docs/voice-accuracy.md` | `docs/voice-accuracy-judges.md` |
| ADK state, draft persistence, local session database and Live resumption | `docs/session-continuity-lifecycle.md` (flow); `docs/session-resumption-completion.md` (current implementation/evidence); `docs/session-continuity-deployment-2026-12-06.md` (deployment) | Earlier design/registry documents are historical; read only for rationale |
| Cost per transaction | `docs/strategy/unit-economics.md` summary table, `docs/strategy/context-diet.md` if present | raw tables |
| Safety evidence | `docs/ablation-results.md` summary | |
| Screens, design | `docs/ux/design-language.md`, `docs/ux/foundation/components.md`, then only the mockup for your screen | `docs/ux/*research*`, `*retrospective*`, `*review*` unless asked |
| Manager screens | `docs/ux/manager-redesign.md` (decisions and what was built), `docs/ux/consistency.md` | the mockup unless asked |
| Technician speaking screen | `docs/ux/technician-speaking-redesign.md` (plan), mockup `docs/ux/mockups/technician-speaking-v4.html` | |
| Ops portal | `docs/ux/ops-redesign.md` (plan), `docs/ux/ops-insights-redesign.md` (charts plan, mockup `docs/ux/mockups/ops-insights-v3.html`), `docs/ux/consistency.md` | |
| Dashboards | `docs/ux/dashboards-research.md` widget table, runbook dashboard section | |
| Language and settings | `docs/ux/language-plan.md` (native script plan), `docs/ux/language-support.md`, `docs/ux/technician-consistency-implementation.md` | |
| Transaction flow, resume, confirm limit, where-am-i | `docs/transaction-flow.md` | |
| Technician journey, greeting, resume, preferences, microphone and cross-screen state | `docs/technician-flow.md` sections 1 to 6, then section 7 for audit evidence | |
| Deployed technician voice and business workflow acceptance | `docs/technician-flow-acceptance.md` and its linked execution record | |
| Recordings and replay of past conversations | `docs/recordings.md` summary and decisions | the cost tables |
| Real ERPNext integration (findings, blockers, plan, decisions) | `docs/erp-real-integration-plan.md`, then `docs/database-events-erp-flow.md` | the rest of the live gate tables |
| Plan and milestones | `docs/design.md`, `docs/milestones.md` | only when planning |
| Strategy and USP | `docs/strategy/README.md` | the rest, unless asked |

## Writing for the next reader
- Put the answer or the table first, the method after. A summary of five lines at the top of any file over 150 lines.
- Do not paste results into several files. Write them once and link.
- A long log or transcript goes in a file under its own folder, not in a runbook section.

## Briefing a sub agent or a new session
- Give the goal, the done condition, the files it owns, and the paths to read. Do not paste documents into the brief.
- Name the sections to read (for example "runbook, section 'Demo rehearsal on staging'"), not whole files.
- Ask for a report that starts with the result and the numbers, and keep it under about 400 words. Detail goes in a doc it commits.
- Fresh context for a self-contained task. A fork only while the conversation is short.

- [Session continuity lifecycle](session-continuity-lifecycle.md): plain-language layer map, end-to-end reconnect diagram, clean and uncertain handoffs, tool fences, migrations and acceptance limits.
- [Job conversation continuity implementation](session-resumption-completion.md): current reconnect behavior, intercepts, evidence and remaining live/deployment gates.

- [Session continuity staging deployment](session-continuity-deployment-2026-12-06.md): main/build source, migrations, serving revisions, smoke checks and concurrent rollout reconciliation.

- [Database connection rollout](database-connection-rollout-2026-12-06.md): pool budget, Core/Worker scopes, stock publication ordering and deployment checks.

- [Database, events and ERP flow](database-events-erp-flow.md): current Postgres notification/outbox paths, resource ownership, real ERP read probe, staging fake-mode distinction and messaging recommendation.

- [Conversation guardrails plan](conversation-guardrails-plan.md): verified injection and bystander gaps, pinned ADK live callbacks, proposed interaction authority, confirmation policy, recovery, delivery order and adversarial acceptance.

- [Conversation guardrails implementation](conversation-guardrails-implementation.md): first server protection layer, offline/database evidence and explicit remaining intent, output, speaker and live acceptance gaps.

- [Approval flow staging audit](approval-flow-audit-2026-12-06.md): WO-4511 rejection correlation, real deployed approve/reject evidence, branch messaging fixes, tests and unresolved full-cancellation ERP failure.

- [Post-deploy approval acceptance](approval-postdeploy-acceptance-2026-12-06.md): live approval/rejection, expiry, reconnect, corrections, resubmission and stale/hash checks; build/reset separation and explicit commit/ERP limits.
- [WO-4543 confirmation incident](confirmation-incident-2026-12-06.md): heard confirmation without commit, browser speech-boundary repair, local checks and live acceptance gap.
