# Approval flow staging audit, 6 December 2026

Manager approval and rejection persisted correctly in the tested deployed flows. Technician messaging and approved-order recovery need the branch fixes below. This is not an end-to-end clean result: full cancellation failed in real ERPNext after local commit. The branch fixes have passed offline and real-Postgres checks but have not been deployed or retested live.

## Reported case: WO-4511

Read-only checks matched the reported Suresh job and ₹2,800 request. At **17:07:31 IST** (11:37:31 UTC), the manager endpoint returned HTTP 200 and persisted rejection of draft `edc076ab-225e-46d2-a50b-e9ed7720db2f`, version 1, hash `7d790f4fe1431deb802f84891c6021d8726ed67be296b5d55966862ef703b754`, note “Quantity too high”. The approval is not superseded. Current phase is DRAFTING, confirmation is absent, estimate is zero and the job remains open. Rejection preserved the one-fan-motor draft; it did not authorise a transaction.

The draft's stored status remains `awaiting_approval`, while its derived phase correctly returns DRAFTING because of the rejection. Consumers must use the derived phase and current approval decision. Its source is also currently out of stock, a separate blocker requiring a valid source before confirmation.

Saved conversation turns are synthetic demo history from 5 December, not evidence of a spoken response to the 6 December rejection. Matching Cloud Run logs show the manager decision succeeded, but do not establish browser event delivery or audible response. No mutation or new voice connection was made for this reported job. Snapshot: [WO-4511 evidence](../eval/rehearsal/results/approval-flow-2026-12-06/WO-4511.json).

## Deployed acceptance

| Case | Actual result |
| --- | --- |
| WO-4543 approval | Priya browser Approve succeeded; Vira prepared the server read-back and a confirmation window armed. Letting it expire exposed poor recovery: approved screen omitted the basket and a clear next step. |
| WO-4544 rejection | Supported manager API rejection persisted, technician browser displayed the note, but Vira jumped directly to a quantity question without announcing rejection. No commit. |
| WO-4543 reconnect | Vira leaked “Phase APPROVED”. Asking for read-back regenerated the window; actual browser CONFIRM committed once and displayed the receipt. |
| WO-4545 rejection | Actual Priya browser Reject succeeded; history showed the rejection and note. Vira explicitly announced rejection this time. No commit. |

The first utterance in WO-4545 was misrecognized; the server refused the unknown part without writing a draft. A clearer utterance in the same session resolved the part. These were synthesized audio over the deployed voice WebSocket plus real browser manager and technician actions, not a physical microphone acceptance run.

## Changes on the task branch

- Approved screen retains the order basket and gives explicit instructions to start Vira and ask for another read-back. Active voice gets matching guidance. No confirmation is offered without a server window. This is spoken recovery, not a new one-tap read-back action.
- Current rejection becomes the accessible status. Superseded or older-version decisions cannot drive the current decision cue.
- Model checkpoint includes the current version/hash-bound approval decision and labelled untrusted manager feedback.
- Rejection guidance explicitly announces the decision, preserves the draft and waits for a fresh technician instruction. A manager note cannot itself authorize a quantity edit.
- Reconnect opening uses a plain server status sentence, including explicit rejection, instead of asking the model to describe an internal phase code. Provider checkpoint policy version invalidates older opening context.

These address observed messaging and recovery gaps. They do not prove reliable speech output in every language, browser SSE delivery in the reported historical case, or physical audio playback. Post-deployment live acceptance remains required.

## Blocking ERP finding: full cancellation

Staging actually uses `ERP_MODE=erpnext`; the outbox scheduler is enabled and the in-process poller is disabled. Earlier HANDOVER fake-mode statements are historical. See [ERP integration plan](erp-real-integration-plan.md), section 10.

The test authorization `OP-b0a0efae-6d7d-41f8-8d91-4d9060448fae` synced successfully. Cancellation `OP-53202c3e-7175-41c4-a027-1b237ade4f46` committed locally, restored local availability to 5,000 g, then its outbox event FAILED on attempt 1 with **“cannot remove every remaining quotation item”**.

The worker releases reservations before checking whether quotation amendment has any remaining items. Read-only ERP verification found reservation `MAT-SRE-2026-00014` cancelled (`docstatus=2`) with the cancellation release marker, so no test stock remains reserved. However quotation `SAL-QTN-2026-00002` remains a draft for ₹6,400. Original sales order is `SAL-ORD-2026-00004`; visit is `MAT-MVS-2026-00005`. The cancellation event is not synced and its remaining ERP work is incomplete.

A complete fix needs explicit quotation withdrawal/closure semantics, idempotent worker compensation and positive/negative real-database tests, followed by targeted real ERP acceptance. Do not mark the failed event synced, delete ERP records, or treat local stock release as complete ERP cancellation. No worker fix, forced retry or direct ERP write was performed in this audit.

Vira also prematurely said the gas was cancelled before confirmation during cleanup. Server confirmation prevented premature commit, but spoken outcome validation remains an open guardrail gap.

## Checks and evidence

- Python non-integrity suite: **1,687 passed**; real Postgres suite: **424 passed**.
- Web: **773 passed**; lint, typecheck and production build passed. Existing bundle size warning remains.
- Ruff and mypy passed (153 source files).
- Authorized live cap: 60. Ledger moved 54 to **58**, with **37.09 seconds** synthesized input audio. Four route-level voice sockets were used; provider internal reconnects are not separately metered by the deployed server.
- Core observed revision `fieldsure-core-staging-00038-dt4` (100% traffic), web `fieldsure-web-staging-00031-ndj`, worker `fieldsure-worker-staging-00037-m7v`. Build `e40a7ce7-35a7-4dba-9c71-9e88a7af5d8e`; exact source Git SHA was not established.
- [Structured acceptance evidence](../eval/rehearsal/results/approval-flow-staging-2026-12-06.json) contains cases, checkpoints, decisions, receipts and budget.
- [Approved recovery gap](../eval/rehearsal/results/approval-flow-2026-12-06/approved-no-recovery.png), [rejection UI](../eval/rehearsal/results/approval-flow-2026-12-06/rejected-technician.png), [confirmed receipt](../eval/rehearsal/results/approval-flow-2026-12-06/confirmed-technician.png), [manager history](../eval/rehearsal/results/approval-flow-2026-12-06/manager-decisions.png).

Dedicated synthetic jobs remain for audit; there are no pending test approval requests. Original user jobs were not edited. No deployment, reseed, ERP configuration change or new cloud resource was made. This audit does not constitute three clean rehearsal runs or clearance to claim the full flow is fixed.

## Follow-up manager/technician recheck

Focused rerun after the reported-job correlation: 113 web tests, 89 voice tests and 23 real-Postgres approval/continuity tests passed. Coverage includes decision delivery/resync, expired confirmation recovery, superseded decisions, duplicate manager decisions, stale versions and rejection on reconnect. No additional Gemini session or audio was used.

Staging had advanced to Core revision `fieldsure-core-staging-00039-q6p`, serving build `04f4a375-be19-4f71-bd27-d941dbf802aa` (successful build created 11:50:25 UTC). Read-only inspection of that build's source archive confirmed it does not contain this branch's checkpoint policy or approved-screen guidance. Therefore the manager/technician flow is **not yet cleared end to end on staging**, even though focused branch checks pass. Remaining gate: deploy these fixes, then verify approve → read-back → expiry/recovery → fresh confirmation and reject → explicit note/status → reconnect → corrected draft/resubmission in the deployed browser/voice flow. ERP remediation stays with the separate ERP work session.

## Deployment completed

Owner authorized merge, push and staging deployment. Main was advanced to `997481d`, combining the approval/guardrail branch with the already merged S1c depot-pickup and S2 job-detail work. One test-file merge conflict retained both independent tests. Combined checks passed: **1,725 Python**, **452 real-Postgres**, **798 web** tests; Ruff, mypy (157 files), web lint and production build passed. Local ignored API types were regenerated for the merged routes before building.

Cloud Build **`0b46e1a8-ee67-43f0-a609-730484b0548e`** completed **SUCCESS**, deploying that source through the cached build path after full local checks. The prior concurrent deployment was allowed to finish first. Migration completed. Verified all three services at **100% traffic**, with matching image tags:

| Service | Serving revision |
| --- | --- |
| Core | `fieldsure-core-staging-00041-426` |
| Worker | `fieldsure-worker-staging-00040-jn5` |
| Web | `fieldsure-web-staging-00034-wfr` |

Post-deploy authenticated reads of manager approvals, WO-4511 and its draft succeeded. WO-4511 retains its version-1 rejection and note, DRAFTING phase and no confirmation. Worker remains `ERP_MODE=erpnext`, in-process outbox poller false, pool size 2 with overflow 0; scheduled sweep remains ENABLED. No seed, direct ERP mutation or additional Gemini connection was used. New live spoken-message and physical-browser acceptance is still pending; deployment smoke does not close that gate. ERP cancellation remediation remains owned by the separate ERP session.
