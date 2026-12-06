# Post-deploy manager and technician acceptance, 6 December 2026

**Verdict: targeted approval/rejection and recovery checks passed through read-back.** This is not full transaction/ERP clearance: no new final commit, ERP synchronization or physical microphone test was performed. An external reseed interrupted the first attempt; later cases were run against a separately identified newer build.

## Results

| Check | Observed result |
| --- | --- |
| Request reaches manager | Dedicated synthetic request persisted; voice announced it and technician UI showed waiting with correct basket/amount. |
| Approval reaches technician | Approved decision changed the technician UI without refresh and generated exact server read-back. |
| Playback and expiry | Window opened, playback acknowledgement armed it, then expiry returned to APPROVED with no window. Basket and explicit restart/read-back instructions remained visible. |
| Approved reconnect | Opening said “Manager ne version 1 approve kiya. Read-back ke liye ready.” No internal phase code, tool action or confirmation window was produced until fresh speech. |
| Fresh read-back | Fresh request generated a new read-back and armed window after playback. |
| Material correction | Gas changed from 2,000 g to 1,000 g; draft v1 became v2, old approval superseded, old window removed; corrected request reached manager. |
| Rejection | Technician UI displayed rejection and note; Vira explicitly announced rejection and asked what to change. Draft quantity stayed unchanged by the note. |
| Rejected reconnect | Opening said “Manager ne is request ko mana kiya. Draft hai. Batayein kya badalna hai.” It waited for fresh instructions. |
| Correction and resubmission | Fresh instruction changed gas back to 2,000 g, created v3 and requested a new decision. Old rejection no longer drove current UI after exact approval. |
| Old approval input | Manager decision for v1 while current v3 returned HTTP 409 `STALE_VERSION`. |
| Wrong hash | Current-version approval with wrong hash returned HTTP 409 `APPROVAL_MISMATCH`. Exact v3/hash approval succeeded and generated read-back. |

A correction containing both “one kilogram” and “not two kilograms” triggered a clarification instead of a mutation. Repeating the intended single quantity succeeded. This is a conservative extra turn, not evidence of arbitrary correction-language acceptance.

## Builds and interruptions

- Connections **59–61** tested build `0b46e1a8-ee67-43f0-a609-730484b0548e`, Core `00041-426`. Connection 59's initial cached synthetic clip did not match the intended gas phrase; a fresh correction produced the correct gas request. Manager browser approval saved at 12:46:10 UTC (18:16:10 IST), then the job disappeared during read-back.
- Execution `fieldsure-migrate-staging-hzvcc` ran **`python -m services.core.db.seed`** from 12:46:18 to 12:46:33 UTC. New fixture timestamps were 12:46:25 UTC. This was a separate execution, not initiated by this test. Connection 59 is **interrupted/invalid for full acceptance**, not a clean pass.
- Connections 60–61 used fresh dedicated jobs after that reset and verified approval UI/read-back and explicit rejection UI/speech. Those jobs were cleared by another reset before the later continuation. Their evidence is retained separately; numeric job IDs were subsequently reused.
- Connections **62–64** ran against build **`9ff0ad08-aa21-4386-9c83-6c3462ecac59`**, Cloud Build SUCCESS. Source archive root files were inspected and contain the checkpoint policy and approved-screen guidance. Exact Git source SHA for this external build was not established.
- Final verified serving revisions, each **100% traffic**, same build tag: Core `fieldsure-core-staging-00043-x67`, Worker `fieldsure-worker-staging-00042-lrk`, Web `fieldsure-web-staging-00036-hwt`.

## Final dedicated job

After the later reset, the new dedicated job was **WO-4543**, draft **`ffe8acd9-f92f-4c94-b39e-2209a207538f`**. Do not confuse it with the older pre-reset WO-4543.

| Version | Quantity/amount | Decision |
| --- | --- | --- |
| 1 | 2,000 g / 640,000 paise | Approved, then superseded by correction |
| 2 | 1,000 g / 320,000 paise | Rejected, then superseded by correction |
| 3 | 2,000 g / 640,000 paise | Approved |

Final status is open, phase APPROVED, version 3, no confirmation window, no reservation lines, no pending manager request for this test job. No commit or cancellation was attempted. All voice sockets were explicitly closed or ended, and the browser test login was signed out. Original user jobs were not edited. The separate ERP workstream may have advanced during this run; this test makes no claim about its fix or deployment.

## Budget and evidence

Owner approved this run with total cap **64**, at most **6 connection attempts** and **120 seconds** synthesized input audio. Shared ledger was not reset or replaced:

- Path: `/Users/manohar/Library/Application Support/Claude/side-session-notes/local_c1d4f799-dca0-4891-b535-9edb1be00ee3/rehearsal/budget.json`.
- Before: 58 connections / 128.55975 audio seconds.
- After: **64 connections / 185.6095 audio seconds**.
- Used: **6 route openings and 57.04975 seconds** synthesized input, no harness reconnects. Provider internal reconnects are not separately metered by the deployed server, so this is not proof of an exact provider-attempt count.

[Structured evidence](../eval/rehearsal/results/approval-postdeploy-2026-12-06/run.json) includes per-build cases, timestamps, draft versions/hashes, transcript, playback acknowledgements and phase transitions. [Final server snapshot](../eval/rehearsal/results/approval-postdeploy-2026-12-06/final.json) and [stale/hash refusal evidence](../eval/rehearsal/results/approval-postdeploy-2026-12-06/resubmitted-approved.json) are saved alongside it.

[Expiry recovery UI](../eval/rehearsal/results/approval-postdeploy-2026-12-06/expired-recovery.png), [rejection after correction](../eval/rehearsal/results/approval-postdeploy-2026-12-06/rejected-correction.png), [final approved basket and next step](../eval/rehearsal/results/approval-postdeploy-2026-12-06/final-approved.png).

## Remaining acceptance

A fresh final confirmation/one-commit check on the latest build, actual ERP acknowledgement/compensation under its own acceptance plan, physical browser microphone/playback and wider multilingual/noisy-environment tests remain open. The earlier audit contains a successful deployed tap commit on an older build; that is not a new-build commit pass. These targeted cases are not three clean full rehearsal runs.
