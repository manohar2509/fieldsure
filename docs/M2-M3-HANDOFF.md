# M2 to M3 handoff, 3 December 2026

## Subsequent execution checkpoint

The owner subsequently requested the merge and M3 start. M2 was merged and pushed
to main at `dcd8912`; the branch was also published. The 807 Python/101 Web tests,
lint/type checks and Web build passed again before merge. Remote GitHub CI could
not be inspected because the CLI is signed out. Cloud Build returned no global or
`asia-south1` triggers; no cloud deployment was run.

Current work is on `codex/m3-integration`. See [M3-CONTRACT.md](M3-CONTRACT.md) for
the concrete cancellation boundary. The owner explicitly approved requests 15/16;
M3 is implemented and merged (commit `6b8e666`, see `HANDOVER.md`). The live M2 gate remains outstanding. The recommendation and original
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
payload accepted schema 1 with kind `authorise` only at the time of this checkpoint. The
cancellation proposal, commit and delivery path were added later in `6b8e666`.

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

## T01 to T24 and E01 to E06 test mapping (local checkpoint, 3 December 2026)

All local cases below pass on real PostgreSQL 16, Voice fakes/Postgres, or mocked HTTP ERP transports. Live Gemini audio and live ERPNext v15 acceptance remain separate gates.

| ID | Case | Automated test(s) |
| --- | --- | --- |
| T01 | Commit without required approval | `tests/integrity/test_m2_authorisation.py::test_commit_refusal_rolls_back` |
| T02 | Technician calls manager endpoint (403) | `tests/integrity/test_m2_api.py::test_invalid_body_and_role_have_http_codes` |
| T03 | Billable total above customer cap | `tests/unit/test_m2_rules_readback.py`, `tests/integrity/test_m2_authorisation.py::test_commit_refusal_rolls_back` |
| T04 | Stale approval after material edit | `tests/integrity/test_m2_authorisation.py::test_patch_supersedes_approval_and_window`, `tests/integrity/test_m2_http_flow.py::test_browser_stale_card_refused_without_approval_or_stock_change` |
| T05 | Reverting draft to prior values still requires approval | `tests/integrity/test_m3_audit_gaps.py::test_t05_reverting_draft_to_old_values_still_requires_fresh_approval` |
| T06 | No model commit tool | `tests/voice/test_tools_schema.py::test_there_is_no_commit_tool_anywhere`, `tests/unit/test_phase_gate.py::test_unknown_tool_is_rejected` |
| T07 | Expired or wrong-version confirmation | `tests/integrity/test_m2_authorisation.py::test_expired_window_phase_retry_and_tap_without_playback` |
| T08 | Idempotent retry returns same receipt | `tests/integrity/test_m2_authorisation.py::test_hero_commit_and_idempotent_retry` |
| T09 | Concurrent last-unit stock race | `tests/integrity/test_m2_authorisation.py::test_last_stock_unit_two_jobs_only_one_commit` |
| T10 | Late tool call after correction | `tests/voice/test_tools_pg.py::test_a_call_from_before_the_technician_spoke_again_is_stale` |
| T11 | DB failure mid-commit rolls back all writes | `tests/integrity/test_m3_audit_gaps.py::test_t11_mid_commit_failure_rolls_back_all_writes` |
| T12 | Unused gas cancellation, sensor retained | `tests/integrity/test_m3_cancellation.py::test_t12_full_gas_cancellation_retains_sensor_and_leaves_on_hand_unchanged` |
| T13 | Partial "haan confirm" then correction | `tests/voice/test_reducer_confirmation.py::test_a_partial_transcript_is_never_a_confirmation` |
| T14 | Confirmation before verified read-back | `tests/voice/test_reducer_confirmation.py::test_wrong_quantity_in_the_read_back_does_not_arm` |
| T15 | Delayed transcript from old utterance/session | `tests/voice/test_reducer_confirmation.py::test_a_late_transcript_of_an_earlier_utterance_is_ignored_and_the_window_stays_open`, `tests/voice/test_m2_ports_pg.py::test_replaced_socket_cannot_arm_new_sessions_window_or_renew` |
| T16 | Late tool call after interruption (`STALE_TURN`) | `tests/voice/test_tools_pg.py::test_the_domain_checks_the_fence_again_at_the_mutation` |
| T17 | Concurrent initial draft/authorisation | `tests/integrity/test_patch_concurrency.py::test_two_sessions_creating_a_draft_at_once_make_exactly_one` |
| T18 | Cumulative visit cap (`6,400 + 3,200 > 8,000`) | `tests/integrity/test_m3_audit_gaps.py::test_t18_cumulative_visit_cap_blocks_excess_draft` |
| T19 | Contract/rate change after approval | `tests/integrity/test_m2_authorisation.py::test_policy_change_after_readback_cannot_commit` |
| T20 | Same operation id, different payload (`OPERATION_CONFLICT`) | `tests/integrity/test_m3_audit_gaps.py::test_t20_and_t24_commit_first_then_stale_correction_and_operation_conflict` |
| T21 | Duplicate cancellation / over-release | `tests/integrity/test_m3_cancellation.py::test_t21_partial_cancellation_retry_and_over_release_blocked` |
| T22 | Ordered outbox delivery (predecessor blocks successor) | `tests/erp/test_outbox.py::test_ordering_and_failed_predecessor_block_next`, `tests/erp/test_m3_cancellation_erp.py::test_core_to_worker_cancellation_syncs_and_blocks_until_authorise_synced` |
| T23 | Cross-tenant isolation | Dropped under approved single-tenant scope (CR6); user/role isolation in `test_api_read.py`, `test_m2_api.py` |
| T24 | Correction races commit (both lock orders) | `tests/integrity/test_m2_authorisation.py::test_correction_wins_work_order_lock_against_old_confirm`, `tests/integrity/test_m3_audit_gaps.py::test_t20_and_t24_commit_first_then_stale_correction_and_operation_conflict` |
| E01 | ERP down (retryable `ErpUnavailable`, `PENDING`) | `tests/erp/test_erpnext_adapter.py::test_a_connection_error_is_unavailable`, `tests/erp/test_core_outbox_integration.py::test_transient_erp_failure_keeps_committed_receipt_pending_until_recovery` |
| E02 | ERP slow (read retries; write timeout not blindly retried) | `tests/erp/test_erpnext_adapter.py::test_a_timeout_is_retried_then_reported_as_unavailable`, `tests/erp/test_erpnext_adapter.py::test_write_refusal_is_classified_without_inline_retry` |
| E03 | Timeout after save recovered via event key | `tests/erp/test_erpnext_adapter.py::test_timeout_after_erp_saved_is_recovered_by_lookup_without_second_post`, `tests/erp/test_m3_cancellation_erp.py::test_partial_cancellation_and_erpnext_timeout_recovery` |
| E04 | Rejected request (`ErpRejected`, `FAILED`, blocks successor) | `tests/erp/test_outbox.py::test_permanent_rejection_blocks_successor_and_is_not_retried` |
| E05 | Direct ERP edit detected and refused | `tests/erp/test_m3_cancellation_erp.py::test_partial_cancellation_and_erpnext_timeout_recovery` |
| E06 | Out-of-order cancellation blocked until authorise `SYNCED` | `tests/erp/test_m3_cancellation_erp.py::test_core_to_worker_cancellation_syncs_and_blocks_until_authorise_synced` |
