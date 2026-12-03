# M2 to M3 handoff, 3 December 2026

## Subsequent execution checkpoint

The owner subsequently requested the merge and M3 start. M2 was merged and pushed
to main at `dcd8912`; the branch was also published. The 807 Python/101 Web tests,
lint/type checks and Web build passed again before merge. Remote GitHub CI could
not be inspected because the CLI is signed out. Cloud Build returned no global or
`asia-south1` triggers; no cloud deployment was run.

Current work is on `codex/m3-integration`. See [M3-CONTRACT.md](M3-CONTRACT.md) for
the proposed concrete cancellation boundary and requests 15/16. Frozen interface
approval and the live M2 gate remain outstanding. The recommendation and original
checkpoint below are retained as history.

## Decision and next steps

Recommendation: publish `codex/m2-integration` for backup and review, run GitHub
CI, then let the owner merge it into main as an implementation checkpoint.
Finish the live M2 acceptance gate before declaring M2 complete or treating M3 as
the next accepted milestone. M3 contract design can proceed alongside that gate.
Do not rebuild voice safeguards already delivered in M2.

This document records a recommendation, not an executed push, main merge, cloud
deployment or approval of changes to frozen interfaces.

1. Push the integration branch and open a PR against main. Review the combined
   diff and require green remote CI. Local results below do not certify remote CI.
2. Inspect the actual Cloud Build trigger configuration before merging. It has
   not been inspected, so a main push must not be assumed to deploy, or to have
   no deployment effects. Cloud changes require the owner under `AGENTS.md`.
3. Owner merges the reviewed branch. Do not push the old local main checkout or
   reset/force-push main. Fetch and base subsequent work on the merged remote main.
4. Complete and record the M2 live acceptance checks below. Fix failures before
   claiming the milestone passed. Preserve evidence in the runbook.
5. Agree the M3 cancellation contract and request approval for frozen interface
   changes in `change-requests.md` before implementation changes those files.
6. Start isolated M3 worktrees from the new main, with the ownership below. Merge
   Core, Voice, Worker, then Web, running combined checks after integration.

## Authoritative checkpoint

At this review, the clean integration branch was at `340304e`, 31 commits ahead
of remote main `3bdd1697903e4c68a35ccf767cfccc07efba2b5d`. The integration branch
was not present on the remote. This handoff is a later documentation change;
the validation results below apply to the implementation at `340304e`.

M1 is merged on remote main. M2 is implemented and verified locally, but its live
Gemini, ERPNext and staging acceptance is outstanding. The local main checkout
is older than remote main. Existing Claude worktrees were left untouched.

The combined integration branch is the source for continuing work. The completed
isolated branches `codex/m2-core`, `codex/m2-voice` and `codex/m2-worker` are useful
history, not independent starting points for M3. Their sibling worktrees are
`../fieldsure-codex-core`, `../fieldsure-codex-voice` and
`../fieldsure-codex-worker`.

Read `HANDOVER.md`, this file, `architecture.md` section 18, `spec-v4.2.md`,
`design.md`, `change-requests.md`, `runbook.md`, `milestones.md` and `api.md`.
The precedence and folder ownership in `AGENTS.md` still apply. Historical M0
starter instructions in `HANDOVER.md` do not describe the current code.

## What is already built

| Track | Carry forward into M3 |
| --- | --- |
| Core | R01 to R11, cumulative caps, material corrections, version/hash-bound approvals, server read-back, confirmation windows, atomic idempotent authorisation commit, receipts, outbox sequencing and role/job access checks. |
| Voice | Authenticated WebSocket, real Core tool ports, typed PCM, server events, stale session/turn fences, playback-bound confirmation, 30-second freshness, push-to-talk and tap recovery. No commit or approval tool. |
| Worker | Ordered, deduplicated outbox delivery, OIDC task endpoint, polling/task interfaces, retry recovery, fake ERP and ERPNext authorisation write paths. |
| Web | Technician, manager and ops screens, evidence and stale approval handling, server read-back/tap, receipt/ERP state, identity cleanup and audio overflow safeguards. |

The current commit accepts only `AUTHORISE` drafts on open work orders. The worker
payload accepts schema 1 with kind `authorise`. `propose_cancellation` and the
cancellation commit/delivery path are not implemented.

## Verification and its limits

The final local checkpoint passed:

- 807 Python tests excluding live ERP tests: 200 real-Postgres integrity cases
  and 607 other cases.
- 101 Web tests across 20 files.
- Ruff, mypy over 97 Python files, Web lint/format/type checks and production build.
- Shell syntax checks for the deployment and IAM setup scripts.
- A synthetic browser rehearsal on a temporary database: manager approval,
  server read-back card, tap commit, receipt pending, then FakeERP delivery synced
  with two reservations, one quotation and one maintenance visit.

The browser rehearsal used tap and FakeERP. It did not demonstrate spoken Gemini
confirmation, live ERPNext writes, staging deployment, Telugu wording quality or
plant-room noise performance. Temporary test services and databases were cleaned
up; the normal development database was preserved. Detailed results and setup are
in the runbook's “Final M2 local integration checkpoint” section.

Test counts are not a completed audit of the spec's named acceptance cases.
Create a test-ID-to-test/evidence mapping before claiming T01 to T24 or E01 to E06.

## M2 live acceptance gate

- Confirm the owner-approved GCP/ERP environment, authentication, model availability
  and synthetic fixtures. Record actual configuration without secrets.
- Provide a staging Web deployment and an end-to-end smoke step. The checked-in
  Cloud Build pipeline builds/deploys Core and Worker; it currently does not build
  or deploy Web or run this full smoke test. Its defaults use fake ERP and disable
  background outbox delivery. A pipeline success alone cannot close M2.
- Configure real ERPNext reservation Sales Order item bindings and verify stock
  reads. Do not invent reservation vouchers or claim procurement was fulfilled.
  Change request 8, live stock refresh, remains open and needs an explicit decision.
- Run the hero job with real Gemini audio: correction, exact-revision manager
  approval, server read-back, verified playback, fresh spoken confirmation, one
  receipt and ERPNext reservation/quotation/visit records.
- Exercise correction after approval, premature/stale confirmation, tap recovery,
  reconnect/replaced session and retry. Check that stale authority cannot commit
  and that retry does not duplicate either local or ERP records.
- Choose and authorize the worker delivery mode. Verify pending-to-synced and
  retry behavior with actual delivery; background polling/task modes have explicit
  deployment and cost implications documented in the runbook.
- Record timestamp, commit, environment, language, operation/receipt IDs, ERP IDs,
  observed failures and measured timings. Keep real noise/language measurements
  separate from synthetic/local test results. Confirm the submission deadline.

## Product and fixture boundaries

FieldSure turns a technician's commercial HVAC AMC repair request into safe repair
authorisation. The model proposes; the server decides. Authorisation reserves
stock and quotes charges. It does not consume stock, complete the repair or invoice.
All money remains integer paise and quantities integer base units.

Keep the hero fixture: job `WO-4412`, technician Ravi `T-17`, manager Priya `M-03`,
asset `VRF-02`. Covered sensor `PT-01` has a repeat repair after 19 days, requiring
manager approval, with one depot unit. Excluded gas `RF-410A` costs 320 paise per
gram: correct 3 kg to 2.5 kg (Rs 8,000), then after approval to 2 kg (Rs 6,400).
That material correction invalidates approval even though the client cap passes.
The technician cap is Rs 3,000, client cap Rs 8,000, and van stock is 5,000 g.

The M3 continuation cancels unused gas while retaining the sensor reservation:
reserved gas falls, on-hand stock stays unchanged, the estimate becomes zero,
a compensation receipt is created and the manager receives an FYI.
Single-tenant scope is approved by change request 6; T23 is dropped. Role and job
assignment checks remain mandatory. Procurement with `reserve: false` creates no
stock reservation or purchase request; its billable amount remains in quotation
totals, with unsupported procurement recorded rather than claimed as fulfilled.

## M3 contract work before parallel implementation

Write the cancellation design and change requests first. Reuse the spec section
9.5 safety requirements and the implemented authorisation fences and lock order.

1. Define a separate `CANCEL_LINES` draft referencing the original receipt, original
   line, active reservation, cancellation quantity, reason and expected work-order
   version. Define remaining cancellable quantity after earlier cancellations.
2. Define canonical hashing, revisions, server-written cancellation read-back and
   fresh technician confirmation. Unused, undispatched quantity reductions require
   technician confirmation; consumed stock and financial adjustments remain M4.
3. Under the existing transaction locks, enforce authority, active/unissued stock,
   remaining quantity and stable operation identity. Release only reserved stock,
   leave on-hand unchanged, recompute estimates and produce an immutable
   compensation receipt plus manager FYI/work-order reason note.
4. Define the immutable cancellation outbox snapshot, original record references,
   operation/event IDs, per-job sequence and compatibility with schema 1 authorise
   events. Duplicate/retried cancellation must not over-release. Ordered delivery
   must prevent cancellation overtaking its original authorisation.
5. Resolve the frozen ERP adapter gap: `release(event_id, reservation)` has no
   quantity argument, and the interface has no quotation amendment operation.
   Specify partial release, quotation adjustment, duplicate lookup and recovery
   after ERP saved a request but the response was lost. Do not implement incompatible
   shapes independently in Core and Worker.
6. Obtain owner approval for needed changes to frozen contracts, events, ERP base
   and API documentation. Use additive migrations; do not rewrite baseline schema.

## M3 ownership and acceptance

| Track | Next implementation after contract approval |
| --- | --- |
| Core | Cancellation proposal, validation, remaining-quantity checks, atomic compensation commit, receipt, FYI and outbox snapshot. Audit named safety cases and add missing cancellation/concurrency coverage. |
| Voice | Expose cancellation proposal through the agreed tools and server events; extend read-back/confirmation tests. Reuse existing playback, push-to-talk, correction and session fences. Audit remaining normalisation, suggestions and clarification scope against the plan. |
| Worker | Quantity-aware ERP release and quotation amendment, original ERP references, ordered compensation delivery and recovery. Verify the named ERP failure cases against live ERPNext. |
| Web | Cancellation proposal and reason/quantity flow, revised server read-back and confirmation, compensation receipt, updated estimates/reservations and manager FYI. Connect stress controls to actual guarded workflows. |

T12 (unused gas cancellation) and T21 (duplicate cancellation/over-release) are
pending; T12 appears in the original M2 range but depends on M3 cancellation.
T23 is intentionally dropped under approved single-tenant scope, not a failed or
passed test. Map T22's older mock-FSM ordering wording to the current ERPNext
ordered-outbox architecture explicitly. Audit all other named T01 to T24 cases
against real tests/evidence, including both correction-versus-commit lock orders.

For E01 to E06, freeze the mapping to named failure cases before claiming coverage:
ERP down, slow, timeout after save, rejected request, direct ERP changes and
out-of-order cancellation. Local transport/fake coverage does not prove live ERP
acceptance. M3's planned production deployment still requires owner authorization
and successful acceptance; writing this handoff does not approve deployment.

Completion, stock issue, invoice, credit notes, generated service reports,
reconciliation and the full noise/evidence programme remain M4 or later. Avoid
expanding cancellation into those workflows.

## Resume instruction for a new session

Read `AGENTS.md` and the documents listed above, then inspect current git status
and remote refs. Preserve existing worktrees. Start from the integrated or merged
checkpoint, never the historical M0 tasks. Report what changed since this handoff.
Close the live M2 gate and design the M3 contract before implementing cancellation.
Use isolated worktrees for parallel implementation after shared contracts are
approved. Update this handoff and the runbook with decisions and actual evidence;
do not rely on the previous chat's memory or claim unrun checks passed.
